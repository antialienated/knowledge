"""Deterministic deduplication across canonical flat and legacy repo layouts.

Automatically scans:
  - Canonical flat layout: `case-law/`, `case-studies/`, `statutes/`, `quarantine/`, `review-queue/`
  - Legacy fallback layout: `knowledge/case-studies/`, `research/statute/`, `research/case/`
  - Persistent staging index: `review-queue/seen-index.json`

Deduplicates on normalized citation, docket/application number, canonical official URL,
CourtListener cluster ID, and content SHA-256 hash.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import urllib.parse
from typing import Any

from farmers.models import LegalCandidate

# Canonical flat directories + fallback legacy directories
DEFAULT_SCAN_DIRS = (
    "case-law",
    "case-studies",
    "statutes",
    "quarantine",
    "review-queue/candidates",
    "knowledge/case-studies",
    "research/statute",
    "research/case",
)

# Regex extractors for existing Markdown / YAML frontmatter entries
URL_RE = re.compile(r"https?://[^\s<>)\"']+", re.IGNORECASE)
ECLI_RE = re.compile(r"\bECLI:[A-Z]{2}:[A-Z0-9]+:\d{4}:[A-Z0-9._:-]+\b", re.IGNORECASE)
CELEX_RE = re.compile(r"\b(?:CELEX:)?([1-9]\d{3}[A-Z]{1,2}\d{3,4}(?:\(\d+\))?)\b")
UK_NCN_RE = re.compile(
    r"\[\d{4}\]\s+(?:UKSC|UKPC|EWCA\s+(?:Civ|Crim)|EWHC|EWFC|CSOH|CSIH|NIFam)\s+[A-Z]?\d+(?:\s*\([A-Za-z]+\))?",
    re.IGNORECASE,
)
AU_NCN_RE = re.compile(
    r"\[\d{4}\]\s+(?:FedCFamC[12][AF]|FamCA(?:FC)?|FCA(?:FC)?|HCA)\s+\d+",
    re.IGNORECASE,
)
CA_NCN_RE = re.compile(
    r"\b\d{4}\s+(?:SCC|ONCA|BCCA|ABCA|QCCA|MBCA|NSCA|SKCA|NBCA|NLCA|PECA|ONSC|BCSC)\s+\d+\b",
    re.IGNORECASE,
)
ECHR_APPNO_RE = re.compile(r"\b\d{3,6}/\d{2}\b")
CL_OPINION_URL_RE = re.compile(r"https?://(?:www\.)?courtlistener\.com/opinion/(\d+)(?:/|\b)", re.IGNORECASE)
CL_CLUSTER_CITATION_RE = re.compile(r"\bCourtListener\s+Cluster\s+(\d+)\b", re.IGNORECASE)
CL_CANDIDATE_ID_RE = re.compile(r"(?:^|[-_:\s])cl-(\d+)(?:$|[-_:\s])", re.IGNORECASE)
FRONTMATTER_KV_RE = re.compile(
    r"^(official_citation|citation|neutral_citation|docket_or_app_no|application_no|docket|primary_url|source_url|url|content_sha256|courtlistener_cluster_id|candidate_id)\s*:\s*(.+)$",
    re.IGNORECASE | re.MULTILINE,
)

TRACKING_QUERY_PARAMS = frozenset(
    {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref", "fbclid", "gclid"}
)


def normalize_citation(citation: str) -> str:
    """Normalize a legal citation for deterministic comparison."""
    text = (citation or "").strip().lower()
    text = re.sub(r"[\[\]().,;:\"'`]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_docket(docket: str) -> str:
    """Normalize a docket, application number, CELEX, or bill identifier."""
    text = (docket or "").strip().lower()
    text = re.sub(r"^(?:app\.?\s*no\.?|application\s*no\.?|case\s*no\.?|docket\s*no\.?|no\.?)\s*", "", text)
    text = re.sub(r"[\s,;]+", "", text)
    return text


def normalize_url(url: str) -> str:
    """Normalize an official URL (strip fragment, trailing slash, tracking params)."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urllib.parse.urlparse(raw)
    if not parsed.netloc:
        return ""
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/") or "/"
    query_pairs = [
        (k.lower(), v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    query_pairs.sort()
    query = urllib.parse.urlencode(query_pairs)
    return urllib.parse.urlunparse(("https", host, path, "", query, ""))


def normalize_cluster_id(cluster_id: Any) -> str:
    """Normalize a CourtListener cluster ID to a positive integer string."""
    raw = str(cluster_id or "").strip()
    if raw.lower().startswith("cl-"):
        raw = raw[3:].strip()
    return raw if raw.isdigit() and int(raw) > 0 else ""


def extract_courtlistener_cluster_ids(
    *,
    cluster_id: Any = None,
    candidate_id: Any = None,
    citation: Any = None,
    url: Any = None,
    docket: Any = None,
    text: str | None = None,
) -> set[str]:
    """Extract normalized CourtListener cluster IDs from URLs, citations, IDs, or text."""
    found: set[str] = set()

    norm_direct = normalize_cluster_id(cluster_id)
    if norm_direct:
        found.add(norm_direct)

    for raw_id in (candidate_id, docket):
        if raw_id:
            for match in CL_CANDIDATE_ID_RE.findall(str(raw_id)):
                norm = normalize_cluster_id(match)
                if norm:
                    found.add(norm)

    if citation:
        for match in CL_CLUSTER_CITATION_RE.findall(str(citation)):
            norm = normalize_cluster_id(match)
            if norm:
                found.add(norm)

    if url:
        for match in CL_OPINION_URL_RE.findall(str(url)):
            norm = normalize_cluster_id(match)
            if norm:
                found.add(norm)

    if text:
        for pat in (CL_OPINION_URL_RE, CL_CLUSTER_CITATION_RE):
            for match in pat.findall(text):
                norm = normalize_cluster_id(match)
                if norm:
                    found.add(norm)

    return found


@dataclass(frozen=True)
class DuplicateMatch:
    is_duplicate: bool
    reason: str = ""
    matched_value: str = ""


class RepoDeduplicator:
    """In-memory deterministic deduplication index over the repository + seen-index."""

    def __init__(self, repo_root: Path, seen_index_path: Path | None = None) -> None:
        self.repo_root = Path(repo_root)
        self.seen_index_path = (
            Path(seen_index_path)
            if seen_index_path is not None
            else self.repo_root / "review-queue" / "seen-index.json"
        )
        self.citations: set[str] = set()
        self.dockets: set[str] = set()
        self.urls: set[str] = set()
        self.hashes: set[str] = set()
        self.courtlistener_cluster_ids: set[str] = set()
        self.scanned_dirs: list[str] = []
        self.indexed_files: int = 0
        self._load_all()

    def _load_all(self) -> None:
        self._load_seen_index()
        for rel_dir in DEFAULT_SCAN_DIRS:
            abs_dir = self.repo_root / rel_dir
            if not abs_dir.exists() or not abs_dir.is_dir():
                continue
            self.scanned_dirs.append(rel_dir)
            for path in sorted(abs_dir.rglob("*")):
                if not path.is_file():
                    continue
                if path.suffix.lower() == ".json":
                    self._index_json_file(path)
                elif path.suffix.lower() in (".md", ".markdown"):
                    self._index_markdown_file(path)

    def _load_seen_index(self) -> None:
        if not self.seen_index_path.exists():
            return
        try:
            data = json.loads(self.seen_index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for c in data.get("citations", []):
            norm = normalize_citation(str(c))
            if norm:
                self.citations.add(norm)
            self.courtlistener_cluster_ids.update(extract_courtlistener_cluster_ids(citation=c))
        for d in data.get("dockets", []):
            norm = normalize_docket(str(d))
            if norm:
                self.dockets.add(norm)
        for u in data.get("urls", []):
            norm = normalize_url(str(u))
            if norm:
                self.urls.add(norm)
            self.courtlistener_cluster_ids.update(extract_courtlistener_cluster_ids(url=u))
        for h in data.get("hashes", []):
            cleaned = str(h).strip().lower()
            if len(cleaned) == 64:
                self.hashes.add(cleaned)
        for cid in data.get("courtlistener_cluster_ids", []):
            norm = normalize_cluster_id(cid)
            if norm:
                self.courtlistener_cluster_ids.add(norm)

    def _index_json_file(self, path: Path) -> None:
        if path.name == "seen-index.json":
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return
        self.indexed_files += 1
        self._add_record_fields(
            citation=data.get("official_citation") or data.get("citation"),
            docket=data.get("docket_or_app_no") or data.get("application_no") or data.get("docket"),
            url=data.get("primary_url") or data.get("source_url") or data.get("url"),
            content_hash=data.get("content_sha256"),
            candidate_id=data.get("candidate_id"),
            cluster_id=data.get("courtlistener_cluster_id") or data.get("cluster_id"),
        )

    def _index_markdown_file(self, path: Path) -> None:
        if path.name.lower() in ("readme.md", "index.md", "pr_summary.md"):
            return
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return
        self.indexed_files += 1

        # 1. Extract YAML frontmatter key-value pairs if present
        frontmatter = ""
        if text.startswith("---"):
            parts = text.split("---", 2)
            if len(parts) >= 3:
                frontmatter = parts[1]
        for match in FRONTMATTER_KV_RE.finditer(frontmatter):
            key = match.group(1).lower()
            val = match.group(2).strip().strip("\"'")
            if not val:
                continue
            if key in ("official_citation", "citation", "neutral_citation"):
                norm = normalize_citation(val)
                if len(norm) >= 4:
                    self.citations.add(norm)
                self.courtlistener_cluster_ids.update(
                    extract_courtlistener_cluster_ids(citation=val)
                )
            elif key in ("docket_or_app_no", "application_no", "docket"):
                norm = normalize_docket(val)
                if len(norm) >= 3:
                    self.dockets.add(norm)
            elif key in ("primary_url", "source_url", "url"):
                norm = normalize_url(val)
                if norm:
                    self.urls.add(norm)
                self.courtlistener_cluster_ids.update(extract_courtlistener_cluster_ids(url=val))
            elif key == "content_sha256" and len(val) == 64:
                self.hashes.add(val.lower())
            elif key == "courtlistener_cluster_id":
                norm_cid = normalize_cluster_id(val)
                if norm_cid:
                    self.courtlistener_cluster_ids.add(norm_cid)
            elif key == "candidate_id":
                self.courtlistener_cluster_ids.update(
                    extract_courtlistener_cluster_ids(candidate_id=val)
                )

        # 2. Extract canonical identifiers from header + first 4000 chars of body
        head = text[:4000]
        for pat in (ECLI_RE, UK_NCN_RE, AU_NCN_RE, CA_NCN_RE):
            for found in pat.findall(head):
                norm = normalize_citation(found)
                if len(norm) >= 5:
                    self.citations.add(norm)

        for found in ECHR_APPNO_RE.findall(head):
            # Only treat nn/yy as an ECHR app number if file mentions ECHR/HUDOC/Strasbourg/App
            if re.search(r"\b(echr|hudoc|strasbourg|app\.?\s*no|application\s+no)\b", head, re.IGNORECASE):
                self.dockets.add(normalize_docket(found))

        self.courtlistener_cluster_ids.update(extract_courtlistener_cluster_ids(text=head))

        for raw_url in URL_RE.findall(head):
            cleaned_url = raw_url.rstrip(".,;:)]}")
            # Skip internal site URLs so they never collide with primary court URLs
            if "antialienate.com" in cleaned_url.lower():
                continue
            norm_u = normalize_url(cleaned_url)
            # Only index specific document URLs (non-root)
            parsed = urllib.parse.urlparse(norm_u)
            if norm_u and (parsed.path not in ("", "/") or parsed.query):
                self.urls.add(norm_u)

    def _add_record_fields(
        self,
        *,
        citation: Any = None,
        docket: Any = None,
        url: Any = None,
        content_hash: Any = None,
        candidate_id: Any = None,
        cluster_id: Any = None,
    ) -> None:
        if citation:
            norm_c = normalize_citation(str(citation))
            if len(norm_c) >= 4:
                self.citations.add(norm_c)
        if docket:
            norm_d = normalize_docket(str(docket))
            if len(norm_d) >= 3:
                self.dockets.add(norm_d)
        if url:
            norm_u = normalize_url(str(url))
            if norm_u:
                self.urls.add(norm_u)
        if content_hash and len(str(content_hash).strip()) == 64:
            self.hashes.add(str(content_hash).strip().lower())
        self.courtlistener_cluster_ids.update(
            extract_courtlistener_cluster_ids(
                cluster_id=cluster_id,
                candidate_id=candidate_id,
                citation=citation,
                url=url,
                docket=docket,
            )
        )

    def check(self, candidate: LegalCandidate) -> DuplicateMatch:
        """Check whether a candidate already exists in the repo or seen-index."""
        norm_hash = candidate.content_sha256.strip().lower()
        if norm_hash and norm_hash in self.hashes:
            return DuplicateMatch(True, "content_sha256", norm_hash)

        cluster_ids = extract_courtlistener_cluster_ids(
            candidate_id=candidate.candidate_id,
            citation=candidate.official_citation,
            url=candidate.primary_url,
            docket=candidate.docket_or_app_no,
        )
        for cid in sorted(cluster_ids):
            if cid in self.courtlistener_cluster_ids:
                return DuplicateMatch(True, "courtlistener_cluster_id", cid)

        norm_url = normalize_url(candidate.primary_url)
        if norm_url and norm_url in self.urls:
            return DuplicateMatch(True, "primary_url", norm_url)

        norm_cit = normalize_citation(candidate.official_citation)
        if len(norm_cit) >= 4 and norm_cit in self.citations:
            return DuplicateMatch(True, "official_citation", norm_cit)

        norm_docket = normalize_docket(candidate.docket_or_app_no)
        if len(norm_docket) >= 4 and norm_docket in self.dockets:
            return DuplicateMatch(True, "docket_or_app_no", norm_docket)

        return DuplicateMatch(False)

    def record(self, candidate: LegalCandidate) -> None:
        """Add a candidate to the in-memory deduplication sets (for within-run dedup)."""
        self._add_record_fields(
            citation=candidate.official_citation,
            docket=candidate.docket_or_app_no,
            url=candidate.primary_url,
            content_hash=candidate.content_sha256,
            candidate_id=candidate.candidate_id,
        )

    def save_seen_index(self) -> None:
        """Persist the seen-index.json file deterministically."""
        self.seen_index_path.parent.mkdir(parents=True, exist_ok=True)
        existing: dict[str, list[str]] = {
            "citations": [],
            "courtlistener_cluster_ids": [],
            "dockets": [],
            "urls": [],
            "hashes": [],
        }
        if self.seen_index_path.exists():
            try:
                loaded = json.loads(self.seen_index_path.read_text(encoding="utf-8"))
                for key in existing:
                    existing[key] = list(loaded.get(key, []))
            except (OSError, json.JSONDecodeError):
                pass

        payload = {
            "citations": sorted(set(existing["citations"]) | self.citations),
            "courtlistener_cluster_ids": sorted(
                set(existing["courtlistener_cluster_ids"]) | self.courtlistener_cluster_ids
            ),
            "dockets": sorted(set(existing["dockets"]) | self.dockets),
            "urls": sorted(set(existing["urls"]) | self.urls),
            "hashes": sorted(set(existing["hashes"]) | self.hashes),
        }
        self.seen_index_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
