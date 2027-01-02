"""Helm CourtListener bundle connector with 3-tier verbatim primary-text hydration.

Loads a curated legal case bundle (`manifest.json` + `cases.csv`) from either:
  - A local/synced directory (`HELM_BUNDLE_DIR`), or
  - An HTTP(S) base URL (`HELM_BUNDLE_URL`) fetched via `PoliteHttpClient`.

Hard legal guardrails (enforced in code):
  1. ZERO JUDGE DATA INGESTION / EXPORT:
     Hard-refuses `judges.csv` and any judge/magistrate analytics files or columns
     to enforce France's criminal ban on judge-level analytics (Art. 33 of
     Loi n° 2019-222 du 23 mars 2019; COJ Art. L. 111-13; CJA Art. L. 10-1;
     Code pénal Arts. 226-18, 226-24, 226-31) AND keep all US judge records/graphs
     strictly internal on Helm pending legal review.
  2. ZERO METADATA-ONLY FALLBACK / ZERO LLM SYNTHESIS:
     Never synthesizes `primary_excerpt` from metadata (`case_name`, `citation`,
     `date_filed`). If all three hydration tiers fail to produce verbatim primary
     opinion text (>= 10 chars), the row is skipped cleanly and logged as
     `missing_primary_text:<cluster_id>` in `SourceRunResult.warnings`.
  3. ZERO ANTI-BOT BYPASS:
     All HTTP fetches route through `farmers/http_client.py` respecting
     `robots.txt`, rate limits, and `AntiBotChallengeError`/`RobotsDisallowedError`.
  4. ZERO SECRET LEAKAGE:
     `COURTLISTENER_API_TOKEN` is sent only to `courtlistener.com` endpoints in
     the `Authorization` header and is scrubbed from all warnings and messages.
"""

from __future__ import annotations

import bz2
import csv
import gzip
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Iterable
import urllib.error
import urllib.parse

from farmers.http_client import (
    AntiBotChallengeError,
    PoliteHttpClient,
    RobotsDisallowedError,
    UpstreamUnavailableError,
)
from farmers.models import LegalCandidate, SourceRunResult
from farmers.sources.base import (
    DEFAULT_FAMILY_TERMS,
    BaseSource,
    build_candidate,
    clean_whitespace,
    is_within_window,
    parse_iso_date,
)
from farmers.validator import validate_primary_url

COURTLISTENER_BASE_URL = "https://www.courtlistener.com"
COURTLISTENER_CLUSTER_V4_URL = "https://www.courtlistener.com/api/rest/v4/clusters/{cluster_id}/"
COURTLISTENER_OPINION_V4_URL = "https://www.courtlistener.com/api/rest/v4/opinions/{opinion_id}/"
COURTLISTENER_ALLOWED_HOSTS = frozenset({"courtlistener.com", "www.courtlistener.com"})

# Official Texas judicial domains allowlisted for Tier 3 fallback
TX_OFFICIAL_COURT_ROOT_DOMAIN = "txcourts.gov"

# Compliance citation embedded in all judge-data refusals
JUDGE_ANALYTICS_LEGAL_BASIS = (
    "Art. 33 of Loi n° 2019-222 du 23 mars 2019; COJ Art. L. 111-13; "
    "CJA Art. L. 10-1; Code pénal Arts. 226-18, 226-24, 226-31; "
    "and Helm US judge non-export policy"
)

# Forbidden judge/magistrate analytics filename and column patterns
FORBIDDEN_JUDGE_FILENAME_RE = re.compile(
    r"(?:^|[/\\._-])(?:judges?|magistrates?|bench[_-]?analytics|judicial[_-]?analytics|judge[_-]?(?:graph|stats|scores?|profiles?))(?:$|[/\\._-])",
    re.IGNORECASE,
)
FORBIDDEN_JUDGE_COLUMN_RE = re.compile(
    r"(?:^|[_-])(?:judges?|judge_id|judge_name|magistrates?|magistrate_id|magistrate_name|"
    r"author_judge|panel_judges?|presiding_judge|assigned_judge|judge_score|judge_bias|"
    r"judge_analytics|bench_analytics|judicial_analytics|judge_profile|reversal_rate|grant_rate)(?:$|[_-])",
    re.IGNORECASE,
)

# Manifest keys that represent explicitly excluded/blocked artifacts (permitted to name judges.csv)
EXCLUSION_MANIFEST_KEYS = frozenset(
    {
        "excluded",
        "excluded_files",
        "excluded_from_export",
        "omitted_files",
        "blocked_files",
        "redacted_files",
        "non_exported_files",
    }
)

# Texas-specific parental alienation / custody / gatekeeping / conservatorship terms
TEXAS_CUSTODY_TERMS: tuple[str, ...] = (
    "parental alienation",
    "alienating behavior",
    "alienating behaviour",
    "gatekeeping",
    "reunification therapy",
    "uccjea",
    "hague convention",
    "interference with possessory right",
    "interfering with possession",
    "encourage and accept a positive relationship",
    "153.134",
    "156.101",
    "holley",
    "denial of possession",
    "visitation interference",
    "coaching",
)

# Combined ordered high-signal domain terms (highest priority first for excerpt centering)
HELM_DOMAIN_TERMS: tuple[str, ...] = tuple(
    dict.fromkeys((*TEXAS_CUSTODY_TERMS, *DEFAULT_FAMILY_TERMS))
)

# Precompiled boundary-aware term patterns to prevent substring false positives
_TERM_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = tuple(
    (
        term,
        term.lower(),
        re.compile(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", re.IGNORECASE),
    )
    for term in HELM_DOMAIN_TERMS
)

# CourtListener Texas court slug -> human-readable name
TX_COURT_NAMES: dict[str, str] = {
    "tex": "Supreme Court of Texas",
    "texapp": "Court of Appeals of Texas",
    "texcrimapp": "Court of Criminal Appeals of Texas",
    "texjud": "Texas Judicial Panel",
    "txctapp1": "Texas Court of Appeals, 1st District (Houston)",
    "txctapp2": "Texas Court of Appeals, 2nd District (Fort Worth)",
    "txctapp3": "Texas Court of Appeals, 3rd District (Austin)",
    "txctapp4": "Texas Court of Appeals, 4th District (San Antonio)",
    "txctapp5": "Texas Court of Appeals, 5th District (Dallas)",
    "txctapp6": "Texas Court of Appeals, 6th District (Texarkana)",
    "txctapp7": "Texas Court of Appeals, 7th District (Amarillo)",
    "txctapp8": "Texas Court of Appeals, 8th District (El Paso)",
    "txctapp9": "Texas Court of Appeals, 9th District (Beaumont)",
    "txctapp10": "Texas Court of Appeals, 10th District (Waco)",
    "txctapp11": "Texas Court of Appeals, 11th District (Eastland)",
    "txctapp12": "Texas Court of Appeals, 12th District (Tyler)",
    "txctapp13": "Texas Court of Appeals, 13th District (Corpus Christi-Edinburg)",
    "txctapp14": "Texas Court of Appeals, 14th District (Houston)",
    "txctapp15": "Texas Court of Appeals, 15th District",
}

_US_FEDERAL_COURT_ID_RE = re.compile(
    r"^(?:scotus|ca\d{1,2}|cadc|cafc|bap\w*|jpml|cit|uscfc|tax|afcca|acca|nmcca|cgcca|armfor|"
    r"[a-z]{2}[nsewmc]?[db]|dcd|dcb|prd|prb|vid|gud|nmid)$",
    re.IGNORECASE,
)

_US_STATE_NAME_TO_SLUG: tuple[tuple[str, str], ...] = (
    ("alabama", "us-alabama"),
    ("alaska", "us-alaska"),
    ("arizona", "us-arizona"),
    ("arkansas", "us-arkansas"),
    ("california", "us-california"),
    ("colorado", "us-colorado"),
    ("connecticut", "us-connecticut"),
    ("delaware", "us-delaware"),
    ("district of columbia", "us-district-of-columbia"),
    ("florida", "us-florida"),
    ("georgia", "us-georgia"),
    ("hawaii", "us-hawaii"),
    ("idaho", "us-idaho"),
    ("illinois", "us-illinois"),
    ("indiana", "us-indiana"),
    ("iowa", "us-iowa"),
    ("kansas", "us-kansas"),
    ("kentucky", "us-kentucky"),
    ("louisiana", "us-louisiana"),
    ("maine", "us-maine"),
    ("maryland", "us-maryland"),
    ("massachusetts", "us-massachusetts"),
    ("michigan", "us-michigan"),
    ("minnesota", "us-minnesota"),
    ("mississippi", "us-mississippi"),
    ("missouri", "us-missouri"),
    ("montana", "us-montana"),
    ("nebraska", "us-nebraska"),
    ("nevada", "us-nevada"),
    ("new hampshire", "us-new-hampshire"),
    ("new jersey", "us-new-jersey"),
    ("new mexico", "us-new-mexico"),
    ("new york", "us-new-york"),
    ("north carolina", "us-north-carolina"),
    ("north dakota", "us-north-dakota"),
    ("ohio", "us-ohio"),
    ("oklahoma", "us-oklahoma"),
    ("oregon", "us-oregon"),
    ("pennsylvania", "us-pennsylvania"),
    ("rhode island", "us-rhode-island"),
    ("south carolina", "us-south-carolina"),
    ("south dakota", "us-south-dakota"),
    ("tennessee", "us-tennessee"),
    ("texas", "us-texas"),
    ("utah", "us-utah"),
    ("vermont", "us-vermont"),
    ("virginia", "us-virginia"),
    ("washington", "us-washington"),
    ("west virginia", "us-west-virginia"),
    ("wisconsin", "us-wisconsin"),
    ("wyoming", "us-wyoming"),
)

_NON_TX_COURT_PREFIX_TO_SLUG: tuple[tuple[str, str], ...] = (
    ("coloctapp", "us-colorado"),
    ("colo", "us-colorado"),
    ("orctapp", "us-oregon"),
    ("illappct", "us-illinois"),
    ("ill", "us-illinois"),
    ("indctapp", "us-indiana"),
    ("lactapp", "us-louisiana"),
    ("moctapp", "us-missouri"),
    ("minnctapp", "us-minnesota"),
    ("minn", "us-minnesota"),
    ("ncctapp", "us-north-carolina"),
    ("ohioctapp", "us-ohio"),
    ("ohio", "us-ohio"),
    ("iowactapp", "us-iowa"),
    ("iowa", "us-iowa"),
    ("fladistctapp", "us-florida"),
    ("fla", "us-florida"),
    ("washctapp", "us-washington"),
    ("wash", "us-washington"),
    ("kanctapp", "us-kansas"),
    ("kan", "us-kansas"),
    ("gactapp", "us-georgia"),
    ("arizctapp", "us-arizona"),
    ("ariz", "us-arizona"),
    ("idaho", "us-idaho"),
    ("alactapp", "us-alabama"),
    ("ala", "us-alabama"),
    ("calctapp", "us-california"),
    ("cal", "us-california"),
    ("nyappdiv", "us-new-york"),
)

_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_BLOCK_TAG_RE = re.compile(r"</?(?:p|div|br|li|tr|h[1-6]|blockquote|section|article)\b[^>]*>", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)
_OPINION_ID_FROM_URL_RE = re.compile(r"/opinions/(\d+)/?(?:\?|$)", re.IGNORECASE)

# Bulk opinions CSV text columns in preference order
OPINION_TEXT_COLUMNS: tuple[str, ...] = (
    "plain_text",
    "html_with_citations",
    "html_lawbox",
    "html_columbia",
    "html_anon_2020",
    "html",
    "xml_harvard",
)

# Preferred opinion types when a cluster has multiple rows in bulk CSV
_OPINION_TYPE_PRIORITY: dict[str, int] = {
    "010combined": 0,
    "020lead": 1,
    "015unanimous": 1,
    "025plurality": 2,
    "030concurrence": 3,
    "035concurrenceinpart": 4,
    "040dissent": 5,
    "050addendum": 6,
}


class JudgeAnalyticsForbiddenError(ValueError):
    """Raised when any judge/magistrate data or analytics file/column is encountered."""


class ChecksumMismatchError(ValueError):
    """Raised when a bundle file fails SHA-256 verification against manifest.json."""


def _raise_csv_field_size_limit() -> None:
    """Safely raise Python's csv.field_size_limit to handle multi-MB opinion columns."""
    limit = sys.maxsize
    while limit > 131072:
        try:
            csv.field_size_limit(limit)
            return
        except OverflowError:
            limit //= 10


def _redact_secret(text: str, secret: str) -> str:
    """Scrub a secret token from any warning or error string."""
    if not text or not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def strip_markup_to_text(raw: str) -> str:
    """Deterministically strip HTML/XML tags and decode entities into clean verbatim text."""
    if not raw:
        return ""
    cleaned = _SCRIPT_STYLE_RE.sub(" ", raw)
    cleaned = _BLOCK_TAG_RE.sub(" ", cleaned)
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    return clean_whitespace(cleaned)


def normalize_cluster_id(raw: Any) -> str:
    """Normalize a CourtListener cluster ID to a digits-only string (or '' if invalid)."""
    s = str(raw or "").strip()
    if s.lower().startswith("cl-"):
        s = s[3:].strip()
    return s if s.isdigit() and int(s) > 0 else ""


def assert_not_judge_path(path_or_name: str) -> None:
    """Hard-refuse any filename or path referencing judges.csv or judge analytics."""
    candidate = (path_or_name or "").strip()
    if not candidate:
        return
    if FORBIDDEN_JUDGE_FILENAME_RE.search(candidate):
        raise JudgeAnalyticsForbiddenError(
            f"Refused judge/magistrate data file {candidate!r} ({JUDGE_ANALYTICS_LEGAL_BASIS})."
        )


def validate_cases_csv_headers(fieldnames: Iterable[str] | None) -> None:
    """Hard-refuse any CSV containing judge/magistrate analytics or identity columns."""
    if not fieldnames:
        return
    forbidden = [
        col for col in fieldnames if col and FORBIDDEN_JUDGE_COLUMN_RE.search(col.strip())
    ]
    if forbidden:
        raise JudgeAnalyticsForbiddenError(
            f"Refused cases.csv containing forbidden judge/magistrate column(s) "
            f"{', '.join(sorted(forbidden))} ({JUDGE_ANALYTICS_LEGAL_BASIS})."
        )


def _iter_manifest_included_paths(manifest: dict[str, Any]) -> list[str]:
    """Collect all file/table paths declared as included/exported in manifest.json."""
    paths: list[str] = []

    for top_key in ("cases_file", "cases_path", "file", "table"):
        val = manifest.get(top_key)
        if isinstance(val, str) and val.strip():
            paths.append(val.strip())

    for container_key in ("files", "exports", "tables", "included_files", "checksums", "artifacts"):
        container = manifest.get(container_key)
        if isinstance(container, dict):
            for k, v in container.items():
                key_s = str(k).strip()
                paths.append(key_s)
                if isinstance(v, str):
                    val_s = v.strip()
                    is_prose_desc = (
                        ("." in key_s or "/" in key_s)
                        and any(ch.isspace() for ch in val_s)
                    )
                    if val_s and not _SHA256_RE.match(val_s) and not is_prose_desc:
                        paths.append(val_s)
                elif isinstance(v, dict):
                    for sub_k in ("path", "file", "filename", "name"):
                        sub_v = v.get(sub_k)
                        if isinstance(sub_v, str) and sub_v.strip():
                            paths.append(sub_v.strip())
        elif isinstance(container, list):
            for item in container:
                if isinstance(item, str) and item.strip():
                    paths.append(item.strip())
                elif isinstance(item, dict):
                    for sub_k in ("path", "file", "filename", "name"):
                        sub_v = item.get(sub_k)
                        if isinstance(sub_v, str) and sub_v.strip():
                            paths.append(sub_v.strip())
    return paths


def _manifest_declares_judges_excluded(manifest: dict[str, Any]) -> bool:
    """Return True if manifest explicitly records judges.csv exclusion."""
    for key in EXCLUSION_MANIFEST_KEYS:
        val = manifest.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str) and FORBIDDEN_JUDGE_FILENAME_RE.search(item):
                    return True
        elif isinstance(val, dict):
            for k in val:
                if FORBIDDEN_JUDGE_FILENAME_RE.search(str(k)):
                    return True
    policy = manifest.get("policy")
    if isinstance(policy, dict) and (
        policy.get("exclude_judges") is True or policy.get("judges_excluded") is True
    ):
        return True
    if manifest.get("exclude_judges") is True or manifest.get("judges_excluded") is True:
        return True
    return False


def validate_manifest_compliance(manifest: dict[str, Any]) -> list[str]:
    """Validate manifest.json against the hard judge-data non-ingestion guardrail.

    Raises `JudgeAnalyticsForbiddenError` if any included/exported file references
    `judges.csv` or judge analytics. Returns non-fatal compliance warnings (e.g. if
    the manifest omits an explicit `excluded_files` declaration for `judges.csv`).
    """
    if not isinstance(manifest, dict):
        raise ValueError("manifest.json must be a JSON object")

    for path_ref in _iter_manifest_included_paths(manifest):
        assert_not_judge_path(path_ref)

    warnings: list[str] = []
    if not _manifest_declares_judges_excluded(manifest):
        warnings.append(
            "compliance_warning:manifest_missing_judges_exclusion_declaration "
            "(judges.csv ingestion remains hard-blocked in connector)"
        )
    return warnings


def extract_cases_spec_from_manifest(manifest: dict[str, Any]) -> tuple[str, str | None]:
    """Return `(cases_rel_path, expected_sha256)` from manifest.json."""
    cases_path = "cases.csv"
    expected_sha: str | None = None

    if isinstance(manifest.get("cases_file"), str) and manifest["cases_file"].strip():
        cases_path = manifest["cases_file"].strip()
    if isinstance(manifest.get("cases_sha256"), str) and _SHA256_RE.match(
        manifest["cases_sha256"].strip()
    ):
        expected_sha = manifest["cases_sha256"].strip().lower()

    files = manifest.get("files")
    if isinstance(files, dict):
        for key, val in files.items():
            key_l = str(key).lower()
            if key_l in ("cases", "cases.csv") or key_l.endswith("/cases.csv"):
                if isinstance(val, dict):
                    p = val.get("path") or val.get("filename") or val.get("file")
                    if isinstance(p, str) and p.strip():
                        cases_path = p.strip()
                    elif key_l.endswith(".csv"):
                        cases_path = str(key)
                    sha = val.get("sha256")
                    if isinstance(sha, str) and _SHA256_RE.match(sha.strip()):
                        expected_sha = sha.strip().lower()
                elif isinstance(val, str):
                    val_s = val.strip()
                    if _SHA256_RE.match(val_s):
                        if key_l.endswith(".csv"):
                            cases_path = str(key)
                        expected_sha = val_s.lower()
                    elif key_l.endswith(".csv"):
                        # Helm 20270102 maps filename keys (e.g. "cases.csv") to prose descriptions
                        cases_path = str(key)
                    elif val_s and not any(ch.isspace() for ch in val_s):
                        cases_path = val_s
    elif isinstance(files, list):
        for item in files:
            if not isinstance(item, dict):
                continue
            p = str(item.get("path") or item.get("filename") or item.get("name") or "").strip()
            if p.lower().endswith("cases.csv") or str(item.get("name") or "").lower() == "cases":
                if p:
                    cases_path = p
                sha = item.get("sha256")
                if isinstance(sha, str) and _SHA256_RE.match(sha.strip()):
                    expected_sha = sha.strip().lower()

    checksums = manifest.get("checksums")
    if expected_sha is None and isinstance(checksums, dict):
        for candidate_key in (cases_path, Path(cases_path).name, "cases.csv"):
            val = checksums.get(candidate_key)
            if isinstance(val, str) and _SHA256_RE.match(val.strip()):
                expected_sha = val.strip().lower()
                break

    assert_not_judge_path(cases_path)
    return cases_path, expected_sha


def verify_sha256(raw_bytes: bytes, expected_sha256: str | None, *, label: str) -> None:
    """Verify SHA-256 digest of `raw_bytes` when `expected_sha256` is provided."""
    if not expected_sha256:
        return
    expected = expected_sha256.strip().lower()
    if not _SHA256_RE.match(expected):
        raise ChecksumMismatchError(f"Invalid expected SHA-256 digest for {label}: {expected_sha256!r}")
    actual = hashlib.sha256(raw_bytes).hexdigest()
    if actual != expected:
        raise ChecksumMismatchError(
            f"SHA-256 checksum mismatch for {label}: expected {expected}, got {actual}"
        )


def is_allowed_tx_court_url(url: str) -> bool:
    """Return True iff `url` points to an allowlisted official Texas judicial domain."""
    raw = (url or "").strip()
    if not raw:
        return False
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("https", "http"):
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    return host == TX_OFFICIAL_COURT_ROOT_DOMAIN or host.endswith(
        f".{TX_OFFICIAL_COURT_ROOT_DOMAIN}"
    )


def match_domain_terms(opinion_text: str) -> list[str]:
    """Return high-signal domain terms matched in verbatim opinion text (priority order)."""
    if not opinion_text:
        return []
    lowered = opinion_text.lower()
    matched: list[str] = []
    for term, term_lower, pattern in _TERM_PATTERNS:
        if term_lower in lowered and pattern.search(opinion_text):
            matched.append(term)
    return matched


def extract_verbatim_excerpt(
    opinion_text: str,
    matched_terms: list[str],
    *,
    window_radius: int = 400,
    max_chars: int = 2000,
) -> str:
    """Extract a clean verbatim excerpt window (+/- `window_radius` chars) around the highest-signal match."""
    normalized = clean_whitespace(opinion_text)
    if len(normalized) < 10:
        return ""
    if not matched_terms:
        return ""

    # Locate the first match of the highest-signal term
    hit_start = -1
    hit_end = -1
    pattern_map = {term: pat for term, _, pat in _TERM_PATTERNS}
    for term in matched_terms:
        pat = pattern_map.get(term)
        if pat is None:
            pat = re.compile(re.escape(term), re.IGNORECASE)
        m = pat.search(normalized)
        if m is not None:
            hit_start, hit_end = m.start(), m.end()
            break

    if hit_start < 0:
        return ""

    raw_start = max(0, hit_start - window_radius)
    raw_end = min(len(normalized), hit_end + window_radius)

    # Expand cleanly up to max_chars if the window fits
    if raw_end - raw_start > max_chars:
        half = max_chars // 2
        center = (hit_start + hit_end) // 2
        raw_start = max(0, center - half)
        raw_end = min(len(normalized), raw_start + max_chars)

    # Snap start and end to word boundaries to avoid slicing words in half
    if raw_start > 0:
        next_space = normalized.find(" ", raw_start)
        if 0 <= next_space < hit_start:
            raw_start = next_space + 1
    if raw_end < len(normalized):
        prev_space = normalized.rfind(" ", hit_end, raw_end)
        if prev_space > hit_end:
            raw_end = prev_space

    excerpt = normalized[raw_start:raw_end].strip()
    if len(excerpt) > max_chars:
        excerpt = excerpt[:max_chars].rsplit(" ", 1)[0].strip()
    return excerpt


def _extract_opinion_text_from_record(record: dict[str, Any]) -> str:
    """Extract verbatim primary text from a CourtListener opinion CSV row or API JSON dict."""
    for col in OPINION_TEXT_COLUMNS:
        raw = record.get(col)
        if not raw or not isinstance(raw, str):
            continue
        cleaned = clean_whitespace(raw) if col == "plain_text" else strip_markup_to_text(raw)
        if len(cleaned) >= 10:
            return cleaned
    return ""


def _open_text_stream(path: Path) -> io.TextIOBase:
    """Open plain `.csv`, `.csv.bz2`, or `.csv.gz` as a streaming UTF-8 text file."""
    lower = path.name.lower()
    if lower.endswith(".bz2"):
        return bz2.open(path, mode="rt", encoding="utf-8", errors="replace", newline="")
    if lower.endswith(".gz"):
        return gzip.open(path, mode="rt", encoding="utf-8", errors="replace", newline="")
    return path.open(mode="r", encoding="utf-8", errors="replace", newline="")


def hydrate_from_local_opinion_files(
    bundle_dir: Path,
    rows: list[dict[str, str]],
    warnings: list[str],
) -> dict[str, str]:
    """Tier 1a: Load pre-hydrated sibling opinion text files from `<bundle_dir>/opinions/`."""
    hydrated: dict[str, str] = {}
    opinions_dir = bundle_dir / "opinions"
    needed_cids = {normalize_cluster_id(r.get("cluster_id")) for r in rows}
    needed_cids.discard("")

    # Build optional sha256 map from cases.csv
    expected_hashes: dict[str, str] = {}
    for r in rows:
        cid = normalize_cluster_id(r.get("cluster_id"))
        sha = (r.get("opinion_text_sha256") or "").strip().lower()
        if cid and sha:
            expected_hashes[cid] = sha

    # Check `<bundle_dir>/opinions/<cluster_id>.txt` and `.jsonl`
    if opinions_dir.is_dir():
        for cid in sorted(needed_cids):
            txt_path = opinions_dir / f"{cid}.txt"
            if txt_path.is_file():
                raw_bytes = txt_path.read_bytes()
                try:
                    verify_sha256(
                        raw_bytes,
                        expected_hashes.get(cid),
                        label=f"opinions/{cid}.txt",
                    )
                except ChecksumMismatchError as exc:
                    warnings.append(f"opinion_checksum_mismatch:{cid}: {exc}")
                    continue
                text = clean_whitespace(raw_bytes.decode("utf-8", errors="replace"))
                if len(text) >= 10:
                    hydrated[cid] = text
                    continue

            jsonl_path = opinions_dir / f"{cid}.jsonl"
            if jsonl_path.is_file():
                raw_bytes = jsonl_path.read_bytes()
                try:
                    verify_sha256(
                        raw_bytes,
                        expected_hashes.get(cid),
                        label=f"opinions/{cid}.jsonl",
                    )
                except ChecksumMismatchError as exc:
                    warnings.append(f"opinion_checksum_mismatch:{cid}: {exc}")
                    continue
                parts: list[str] = []
                for line in raw_bytes.decode("utf-8", errors="replace").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(obj, dict):
                        t = _extract_opinion_text_from_record(obj)
                        if t:
                            parts.append(t)
                combined = clean_whitespace(" ".join(parts))
                if len(combined) >= 10:
                    hydrated[cid] = combined

    # Also support a single bundle-level `<bundle_dir>/opinions.jsonl`
    bundle_jsonl = bundle_dir / "opinions.jsonl"
    remaining = needed_cids - set(hydrated)
    if remaining and bundle_jsonl.is_file():
        with bundle_jsonl.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                cid = normalize_cluster_id(obj.get("cluster_id"))
                if cid in remaining:
                    t = _extract_opinion_text_from_record(obj)
                    if t:
                        hydrated[cid] = t
                        remaining.discard(cid)
                        if not remaining:
                            break

    return hydrated


def hydrate_from_bulk_opinions_csv(
    bulk_path: Path,
    needed_cluster_ids: set[str],
    *,
    opinion_id_to_cluster: dict[str, str] | None = None,
) -> dict[str, str]:
    """Tier 1b: Single-pass streaming lookup over CourtListener bulk opinions CSV (.csv/.bz2/.gz).

    Maintains O(len(needed_cluster_ids)) memory regardless of multi-GB bulk CSV size.
    """
    if not needed_cluster_ids or not bulk_path.is_file():
        return {}
    assert_not_judge_path(bulk_path.name)
    _raise_csv_field_size_limit()

    op_map = opinion_id_to_cluster or {}
    # Map cluster_id -> (priority, text) so combined/lead opinions win cleanly
    best_by_cluster: dict[str, tuple[int, str]] = {}

    with _open_text_stream(bulk_path) as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            cid = normalize_cluster_id(row.get("cluster_id"))
            if not cid or cid not in needed_cluster_ids:
                op_id = str(row.get("id") or "").strip()
                if op_id and op_id in op_map:
                    cid = op_map[op_id]
                else:
                    continue

            text = _extract_opinion_text_from_record(row)
            if len(text) < 10:
                continue

            op_type = str(row.get("type") or "").strip().lower()
            prio = _OPINION_TYPE_PRIORITY.get(op_type, 10)
            prev = best_by_cluster.get(cid)
            if prev is None or prio < prev[0] or (prio == prev[0] and len(text) > len(prev[1])):
                best_by_cluster[cid] = (prio, text)

    return {cid: val[1] for cid, val in best_by_cluster.items()}


def _hydrate_via_courtlistener_v4(
    *,
    cluster_id: str,
    opinion_id: str,
    token: str,
    client: PoliteHttpClient,
    warnings: list[str],
) -> str:
    """Tier 2: Hydrate verbatim opinion text from CourtListener REST API v4."""
    headers = {
        "Authorization": f"Token {token}",
        "Accept": "application/json",
    }

    def _fetch_opinion(op_url: str) -> str:
        parsed = urllib.parse.urlparse(op_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or host not in COURTLISTENER_ALLOWED_HOSTS:
            warnings.append(f"cl_v4_refused_untrusted_host:{cluster_id}:{host}")
            return ""
        resp = client.get(op_url, headers=headers, enforce_robots=True)
        payload = resp.json()
        if isinstance(payload, dict):
            return _extract_opinion_text_from_record(payload)
        return ""

    try:
        if opinion_id and opinion_id.isdigit():
            direct_url = COURTLISTENER_OPINION_V4_URL.format(opinion_id=opinion_id)
            text = _fetch_opinion(direct_url)
            if len(text) >= 10:
                return text

        cluster_url = COURTLISTENER_CLUSTER_V4_URL.format(cluster_id=cluster_id)
        resp = client.get(cluster_url, headers=headers, enforce_robots=True)
        cluster_payload = resp.json()
        if not isinstance(cluster_payload, dict):
            return ""

        sub_opinions = cluster_payload.get("sub_opinions") or []
        if not isinstance(sub_opinions, list):
            return ""

        texts: list[str] = []
        for sub in sub_opinions:
            op_url = ""
            if isinstance(sub, str):
                s = sub.strip()
                if s.startswith("https://") or s.startswith("http://"):
                    op_url = s
                elif s.startswith("/"):
                    op_url = f"{COURTLISTENER_BASE_URL}{s}"
                elif s.isdigit():
                    op_url = COURTLISTENER_OPINION_V4_URL.format(opinion_id=s)
            elif isinstance(sub, int):
                op_url = COURTLISTENER_OPINION_V4_URL.format(opinion_id=sub)
            elif isinstance(sub, dict):
                inline = _extract_opinion_text_from_record(sub)
                if inline:
                    texts.append(inline)
                    continue
                if sub.get("id") and str(sub["id"]).isdigit():
                    op_url = COURTLISTENER_OPINION_V4_URL.format(opinion_id=sub["id"])
                elif isinstance(sub.get("resource_uri"), str):
                    uri = sub["resource_uri"].strip()
                    op_url = (
                        uri
                        if uri.startswith("http")
                        else f"{COURTLISTENER_BASE_URL}{uri if uri.startswith('/') else '/' + uri}"
                    )

            if op_url:
                # Normalize http -> https on courtlistener.com
                parsed_op = urllib.parse.urlparse(op_url)
                if parsed_op.scheme == "http" and (parsed_op.hostname or "").lower() in COURTLISTENER_ALLOWED_HOSTS:
                    op_url = urllib.parse.urlunparse(parsed_op._replace(scheme="https"))
                m_op = _OPINION_ID_FROM_URL_RE.search(op_url)
                if m_op and "/api/rest/v3/" in op_url:
                    op_url = COURTLISTENER_OPINION_V4_URL.format(opinion_id=m_op.group(1))
                t = _fetch_opinion(op_url)
                if t:
                    texts.append(t)
                    break  # Lead/first verbatim sub-opinion is sufficient
        return clean_whitespace(" ".join(texts))
    except (RobotsDisallowedError, AntiBotChallengeError) as exc:
        warnings.append(f"cl_v4_blocked:{cluster_id}: {_redact_secret(str(exc), token)}")
        return ""
    except (UpstreamUnavailableError, urllib.error.HTTPError, ValueError, KeyError, json.JSONDecodeError) as exc:
        warnings.append(f"cl_v4_error:{cluster_id}: {_redact_secret(str(exc), token)}")
        return ""


def _extract_pdf_text_if_available(pdf_bytes: bytes) -> str:
    """Extract verbatim text from PDF bytes using system `pdftotext` if installed (no PyPI deps)."""
    pdftotext_bin = shutil.which("pdftotext")
    if not pdftotext_bin:
        return ""
    try:
        proc = subprocess.run(
            [pdftotext_bin, "-", "-"],
            input=pdf_bytes,
            capture_output=True,
            timeout=15,
            check=False,
        )
        if proc.returncode != 0:
            return ""
        return clean_whitespace(proc.stdout.decode("utf-8", errors="replace"))
    except (OSError, subprocess.SubprocessError):
        return ""


def _hydrate_via_tx_official_url(
    *,
    cluster_id: str,
    official_court_url: str,
    client: PoliteHttpClient,
    warnings: list[str],
) -> str:
    """Tier 3: Hydrate verbatim opinion text from an allowlisted official Texas court URL."""
    url = (official_court_url or "").strip()
    if not url:
        return ""
    if not is_allowed_tx_court_url(url):
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        warnings.append(f"disallowed_official_court_url:{cluster_id}:{host or 'invalid'}")
        return ""
    if validate_primary_url(url) is not None:
        warnings.append(f"invalid_official_court_url:{cluster_id}")
        return ""

    try:
        resp = client.get(url, enforce_robots=True)
    except RobotsDisallowedError as exc:
        warnings.append(f"robots_disallowed:{cluster_id}: {exc}")
        return ""
    except AntiBotChallengeError as exc:
        warnings.append(f"antibot_blocked:{cluster_id}: {exc}")
        return ""
    except (UpstreamUnavailableError, urllib.error.HTTPError, OSError) as exc:
        warnings.append(f"tx_court_error:{cluster_id}: {exc}")
        return ""

    ctype = (resp.headers.get("content-type") or "").lower()
    if "application/pdf" in ctype or resp.body.startswith(b"%PDF-"):
        extracted = _extract_pdf_text_if_available(resp.body)
        if len(extracted) < 10:
            warnings.append(f"pdf_text_unavailable:{cluster_id}")
            return ""
        return extracted

    if "text/plain" in ctype:
        return clean_whitespace(resp.text)

    if any(t in ctype for t in ("text/html", "application/xhtml", "text/xml", "application/xml")) or not ctype:
        return strip_markup_to_text(resp.text)

    warnings.append(f"unsupported_content_type:{cluster_id}:{ctype}")
    return ""


def _parse_first_citation(raw_citation: str, cluster_id: str) -> str:
    """Return the first official reporter citation, or fallback 'CourtListener Cluster <id>'."""
    raw = (raw_citation or "").strip()
    if raw:
        # Handle JSON-encoded citation lists e.g. '["685 S.W.3d 123", "2025 WL 999"]'
        if raw.startswith("[") and raw.endswith("]"):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    for item in parsed:
                        cleaned = clean_whitespace(str(item))
                        if len(cleaned) >= 2:
                            return cleaned
            except json.JSONDecodeError:
                pass
        # Handle semicolon or pipe-delimited citations
        for sep in (";", "|"):
            if sep in raw:
                for part in raw.split(sep):
                    cleaned = clean_whitespace(part)
                    if len(cleaned) >= 2:
                        return cleaned
        cleaned = clean_whitespace(raw)
        if len(cleaned) >= 2:
            return cleaned
    return f"CourtListener Cluster {cluster_id}"


def _derive_jurisdiction(row: dict[str, str], manifest: dict[str, Any]) -> str:
    """Derive canonical jurisdiction slug from row metadata, CourtListener court_id, or court_name."""
    row_jur = clean_whitespace(row.get("jurisdiction") or "").lower()
    if row_jur:
        return row_jur

    court_id = clean_whitespace(row.get("court_id") or row.get("court") or "").lower()
    court_name = clean_whitespace(row.get("court_name") or row.get("court") or "").lower()

    if court_id in TX_COURT_NAMES or court_id.startswith(("tex", "txctapp")):
        return "us-texas"

    # Distinguish federal courts (including federal district/bankruptcy courts seated in Texas)
    if court_id and _US_FEDERAL_COURT_ID_RE.match(court_id) and court_id not in {"nd", "nc", "nh", "nm", "ny", "nj", "nv", "ne", "or", "ok", "oh", "id", "il", "in", "ia", "md", "me", "ma", "mi", "mn", "mo", "ms", "mt", "sc", "sd", "tn", "ut", "va", "vt", "wa", "wi", "wv", "wy", "de", "fl", "ga", "hi", "ky", "la", "pa", "ri", "ak", "al", "ar", "az", "ca", "co", "ct", "ks"}:
        return "us-federal"
    if any(tok in court_name for tok in ("united states", "circuit", "bankruptcy court", "district court,")):
        return "us-federal"

    # Map known non-Texas US state CourtListener slugs and court names accurately
    if court_id:
        for prefix, slug in _NON_TX_COURT_PREFIX_TO_SLUG:
            if court_id == prefix or court_id.startswith(prefix):
                return slug
    if court_name:
        for state_name, slug in _US_STATE_NAME_TO_SLUG:
            if re.search(rf"\b{re.escape(state_name)}\b", court_name):
                return slug

    man_jur = clean_whitespace(str(manifest.get("jurisdiction") or "")).lower()
    if man_jur:
        return man_jur
    return "us-texas"


def _derive_court_name(row: dict[str, str]) -> str:
    """Return human-readable court name."""
    raw_court = clean_whitespace(row.get("court") or row.get("court_name") or "")
    raw_id = clean_whitespace(row.get("court_id") or "").lower()
    if raw_court and raw_court.lower() in TX_COURT_NAMES:
        return TX_COURT_NAMES[raw_court.lower()]
    if raw_court:
        return raw_court
    if raw_id in TX_COURT_NAMES:
        return TX_COURT_NAMES[raw_id]
    if raw_id:
        return raw_id
    return "Texas Appellate Court"


def _resolve_primary_url(row: dict[str, str], cluster_id: str) -> str:
    """Resolve and validate the canonical primary URL (CourtListener opinion or allowlisted TX court)."""
    for key in ("primary_url", "courtlistener_url", "absolute_url", "url"):
        raw = (row.get(key) or "").strip()
        if not raw:
            continue
        if raw.startswith("/"):
            candidate_url = f"{COURTLISTENER_BASE_URL}{raw}"
        else:
            candidate_url = raw
        if validate_primary_url(candidate_url) is None:
            return candidate_url

    official_tx = (row.get("official_court_url") or "").strip()
    if official_tx and is_allowed_tx_court_url(official_tx) and validate_primary_url(official_tx) is None:
        return official_tx

    default_cl = f"{COURTLISTENER_BASE_URL}/opinion/{cluster_id}/"
    return default_cl


def _safe_resolve_under_dir(base_dir: Path, rel_path: str) -> Path:
    """Resolve `rel_path` strictly inside `base_dir`, refusing path traversal."""
    resolved_base = base_dir.resolve()
    target = (resolved_base / rel_path).resolve()
    try:
        target.relative_to(resolved_base)
    except ValueError as exc:
        raise ValueError(f"Bundle path escapes HELM_BUNDLE_DIR: {rel_path!r}") from exc
    return target


class HelmBundleSource(BaseSource):
    """Official Helm CourtListener bundle connector (bulk CSV + API v4 + TX courts)."""

    source_id = "helm_bundle"
    display_name = "Helm Legal Bundle (CourtListener Bulk CSV / API v4 / TX Courts)"
    requires_api_key = False
    api_key_env_var = None
    supports_cluster_pre_dedup = True

    def __init__(
        self,
        *,
        bundle_dir: str | Path | None = None,
        bundle_url: str | None = None,
        bulk_opinions_path: str | Path | None = None,
        known_cluster_ids: Iterable[str] | None = None,
        allowed_scopes: Iterable[str] | None = None,
    ) -> None:
        self._bundle_dir_override = Path(bundle_dir) if bundle_dir is not None else None
        self._bundle_url_override = bundle_url
        self._bulk_opinions_override = (
            Path(bulk_opinions_path) if bulk_opinions_path is not None else None
        )
        self._known_cluster_ids: frozenset[str] = frozenset(
            cid
            for cid in (normalize_cluster_id(x) for x in (known_cluster_ids or ()))
            if cid
        )
        self._allowed_scopes_override: frozenset[str] | None = (
            frozenset(s.strip().lower() for s in allowed_scopes if s and s.strip())
            if allowed_scopes is not None
            else None
        )

    def _resolve_allowed_scopes(self) -> frozenset[str]:
        if self._allowed_scopes_override is not None:
            return self._allowed_scopes_override
        raw = os.environ.get("HELM_BUNDLE_SCOPE", "").strip()
        if not raw:
            return frozenset()
        return frozenset(s.strip().lower() for s in raw.split(",") if s.strip())

    def _resolve_config(self) -> tuple[Path | None, str, Path | None]:
        bundle_dir_val = (
            str(self._bundle_dir_override)
            if self._bundle_dir_override is not None
            else os.environ.get("HELM_BUNDLE_DIR", "").strip()
        )
        bundle_url_val = (
            self._bundle_url_override.strip()
            if self._bundle_url_override is not None
            else os.environ.get("HELM_BUNDLE_URL", "").strip()
        )
        bulk_val = (
            str(self._bulk_opinions_override)
            if self._bulk_opinions_override is not None
            else os.environ.get("COURTLISTENER_BULK_OPINIONS_PATH", "").strip()
        )
        return (
            Path(bundle_dir_val) if bundle_dir_val else None,
            bundle_url_val,
            Path(bulk_val) if bulk_val else None,
        )

    def _load_bundle_local(
        self,
        bundle_dir: Path,
        warnings: list[str],
    ) -> tuple[dict[str, Any], str, str]:
        """Load manifest.json (if present) and cases.csv text from local directory."""
        if bundle_dir.is_file() or bundle_dir.suffix:
            assert_not_judge_path(bundle_dir.name)
        if not bundle_dir.exists() or not bundle_dir.is_dir():
            raise FileNotFoundError("Configured HELM_BUNDLE_DIR does not exist or is not a directory")

        # Never touch any sibling judges.csv on disk; log compliance notice if present
        for entry in sorted(bundle_dir.iterdir()):
            if entry.is_file() and FORBIDDEN_JUDGE_FILENAME_RE.search(entry.name):
                warnings.append(
                    f"compliance_notice:ignored_judge_file:{entry.name} ({JUDGE_ANALYTICS_LEGAL_BASIS})"
                )

        manifest: dict[str, Any] = {}
        manifest_path = bundle_dir / "manifest.json"
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            warnings.extend(validate_manifest_compliance(manifest))
            cases_rel, expected_sha = extract_cases_spec_from_manifest(manifest)
        else:
            warnings.append("compliance_warning:manifest_missing")
            cases_rel, expected_sha = "cases.csv", None

        cases_path = _safe_resolve_under_dir(bundle_dir, cases_rel)
        assert_not_judge_path(cases_path.name)
        if not cases_path.is_file():
            raise FileNotFoundError(f"Bundle cases CSV not found: {cases_rel}")

        raw_bytes = cases_path.read_bytes()
        verify_sha256(raw_bytes, expected_sha, label=cases_rel)
        return manifest, raw_bytes.decode("utf-8", errors="replace"), f"local://{cases_rel}"

    def _load_bundle_http(
        self,
        bundle_url: str,
        client: PoliteHttpClient,
        warnings: list[str],
    ) -> tuple[dict[str, Any], str, str, int]:
        """Load manifest.json and cases.csv from HELM_BUNDLE_URL via PoliteHttpClient."""
        assert_not_judge_path(bundle_url)
        parsed = urllib.parse.urlparse(bundle_url)
        if parsed.scheme not in ("https", "http") or not parsed.netloc:
            raise ValueError("HELM_BUNDLE_URL must be a valid http(s) URL")

        base = bundle_url.rstrip("/") + "/"
        manifest_url = urllib.parse.urljoin(base, "manifest.json")
        resp_m = client.get(manifest_url, enforce_robots=True)
        manifest = resp_m.json()
        warnings.extend(validate_manifest_compliance(manifest))
        cases_rel, expected_sha = extract_cases_spec_from_manifest(manifest)

        cases_url = urllib.parse.urljoin(base, cases_rel)
        assert_not_judge_path(cases_url)
        resp_c = client.get(cases_url, enforce_robots=True)
        verify_sha256(resp_c.body, expected_sha, label=cases_rel)
        return manifest, resp_c.body.decode("utf-8", errors="replace"), cases_url, resp_c.status

    def fetch(
        self,
        *,
        since_days: int = 30,
        max_items: int = 10,
        http_client: PoliteHttpClient | None = None,
        known_cluster_ids: Iterable[str] | None = None,
    ) -> SourceRunResult:
        bundle_dir, bundle_url, bulk_path = self._resolve_config()
        if bundle_dir is None and not bundle_url:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="missing_config",
                candidates=[],
                message=(
                    "Skipped: neither HELM_BUNDLE_DIR nor HELM_BUNDLE_URL is configured."
                ),
            )

        client = http_client or PoliteHttpClient()
        warnings: list[str] = []
        http_status: int | None = None
        endpoint_label = ""

        try:
            if bundle_dir is not None:
                manifest, cases_csv_text, endpoint_label = self._load_bundle_local(
                    bundle_dir, warnings
                )
            else:
                manifest, cases_csv_text, endpoint_label, http_status = self._load_bundle_http(
                    bundle_url, client, warnings
                )
        except JudgeAnalyticsForbiddenError as exc:
            warnings.append(f"compliance_blocked: {exc}")
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="compliance_blocked",
                candidates=[],
                endpoint_url=endpoint_label,
                message=str(exc),
                warnings=warnings,
            )
        except (RobotsDisallowedError, AntiBotChallengeError) as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="robots_disallowed",
                candidates=[],
                endpoint_url=bundle_url,
                message=f"Refused without bypass: {exc}",
                warnings=warnings,
            )
        except UpstreamUnavailableError as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                candidates=[],
                http_status=exc.http_status,
                endpoint_url=bundle_url,
                message=str(exc),
                warnings=warnings,
            )
        except (ChecksumMismatchError, FileNotFoundError, ValueError, json.JSONDecodeError, OSError) as exc:
            warnings.append(f"bundle_load_error: {exc}")
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="error",
                candidates=[],
                endpoint_url=endpoint_label,
                message=str(exc),
                warnings=warnings,
            )

        # Parse cases.csv and enforce hard judge-column refusal
        _raise_csv_field_size_limit()
        reader = csv.DictReader(io.StringIO(cases_csv_text))
        try:
            validate_cases_csv_headers(reader.fieldnames)
        except JudgeAnalyticsForbiddenError as exc:
            warnings.append(f"compliance_blocked: {exc}")
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="compliance_blocked",
                candidates=[],
                http_status=http_status,
                endpoint_url=endpoint_label,
                message=str(exc),
                warnings=warnings,
            )

        # Combine known cluster IDs for pre-hydration dedup
        skip_cluster_ids: set[str] = set(self._known_cluster_ids)
        if known_cluster_ids:
            for cid in known_cluster_ids:
                norm = normalize_cluster_id(cid)
                if norm:
                    skip_cluster_ids.add(norm)

        allowed_scopes = self._resolve_allowed_scopes()
        eligible_rows: list[tuple[str, str, dict[str, str]]] = []
        seen_in_csv: set[str] = set()
        skipped_dedup = 0
        skipped_window = 0
        skipped_scope = 0
        skipped_missing_text = 0

        for row_idx, raw_row in enumerate(reader, start=1):
            row = {str(k).strip(): (str(v).strip() if v is not None else "") for k, v in raw_row.items() if k is not None}
            if allowed_scopes:
                row_scope = row.get("scope", "").strip().lower()
                if row_scope not in allowed_scopes:
                    skipped_scope += 1
                    continue

            cid = normalize_cluster_id(row.get("cluster_id") or row.get("id"))
            if not cid:
                skipped_missing_text += 1
                warnings.append(f"missing_primary_text:invalid_cluster_id:row_{row_idx}")
                continue
            if cid in seen_in_csv:
                continue
            seen_in_csv.add(cid)

            if cid in skip_cluster_ids:
                skipped_dedup += 1
                continue

            iso_date = parse_iso_date(
                row.get("date_filed")
                or row.get("dateFiled")
                or row.get("decision_date")
                or row.get("decision_or_action_date")
            )
            if not iso_date:
                continue
            if not is_within_window(iso_date, since_days):
                skipped_window += 1
                continue

            case_name = clean_whitespace(
                row.get("case_name") or row.get("caseName") or row.get("title") or ""
            )
            if len(case_name) < 3:
                continue

            eligible_rows.append((iso_date, cid, row))

        # Deterministic newest-first ordering
        eligible_rows.sort(key=lambda item: (item[0], int(item[1])), reverse=True)

        # Tier 1a: Pre-hydrated sibling files under <HELM_BUNDLE_DIR>/opinions/
        hydrated_texts: dict[str, str] = {}
        if bundle_dir is not None and eligible_rows:
            hydrated_texts.update(
                hydrate_from_local_opinion_files(
                    bundle_dir,
                    [item[2] for item in eligible_rows],
                    warnings,
                )
            )

        # Tier 1b: Single-pass streaming lookup over CourtListener bulk opinions CSV
        if bulk_path is not None and eligible_rows:
            remaining_cids = {cid for _, cid, _ in eligible_rows if cid not in hydrated_texts}
            if remaining_cids:
                if not bulk_path.is_file():
                    warnings.append("bulk_opinions_missing: COURTLISTENER_BULK_OPINIONS_PATH not found")
                else:
                    try:
                        op_to_cluster = {
                            row.get("opinion_id", "").strip(): cid
                            for _, cid, row in eligible_rows
                            if cid in remaining_cids and row.get("opinion_id", "").strip()
                        }
                        bulk_texts = hydrate_from_bulk_opinions_csv(
                            bulk_path,
                            remaining_cids,
                            opinion_id_to_cluster=op_to_cluster,
                        )
                        hydrated_texts.update(bulk_texts)
                    except JudgeAnalyticsForbiddenError as exc:
                        warnings.append(f"compliance_blocked: {exc}")
                        return SourceRunResult(
                            source_id=self.source_id,
                            display_name=self.display_name,
                            status="compliance_blocked",
                            candidates=[],
                            http_status=http_status,
                            endpoint_url=endpoint_label,
                            message=str(exc),
                            warnings=warnings,
                        )

        cl_token = os.environ.get("COURTLISTENER_API_TOKEN", "").strip()
        collected: list[LegalCandidate] = []
        skipped_irrelevant = 0

        for iso_date, cid, row in eligible_rows:
            if len(collected) >= max_items:
                break

            opinion_text = hydrated_texts.get(cid, "")

            # Tier 2: CourtListener REST API v4 (lazy, only when Tier 1 missed & token set)
            if len(opinion_text) < 10 and cl_token:
                opinion_text = _hydrate_via_courtlistener_v4(
                    cluster_id=cid,
                    opinion_id=row.get("opinion_id", "").strip(),
                    token=cl_token,
                    client=client,
                    warnings=warnings,
                )

            # Tier 3: Official Texas Appellate Court Link fallback (allowlisted txcourts.gov only)
            if len(opinion_text) < 10 and row.get("official_court_url"):
                opinion_text = _hydrate_via_tx_official_url(
                    cluster_id=cid,
                    official_court_url=row.get("official_court_url", ""),
                    client=client,
                    warnings=warnings,
                )

            # HARD GUARDRAIL #2: Zero metadata-only fallback / zero LLM synthesis
            if len(clean_whitespace(opinion_text)) < 10:
                skipped_missing_text += 1
                warnings.append(f"missing_primary_text:{cid}")
                continue

            # Domain relevance filter strictly on hydrated primary opinion text
            matched = match_domain_terms(opinion_text)
            if not matched:
                skipped_irrelevant += 1
                continue

            excerpt = extract_verbatim_excerpt(opinion_text, matched)
            if len(excerpt) < 10:
                skipped_missing_text += 1
                warnings.append(f"missing_primary_text:{cid}")
                continue

            primary_url = _resolve_primary_url(row, cid)
            if validate_primary_url(primary_url) is not None:
                warnings.append(f"invalid_primary_url:{cid}")
                continue

            case_name = clean_whitespace(
                row.get("case_name") or row.get("caseName") or row.get("title") or ""
            )
            citation = _parse_first_citation(
                row.get("citation") or row.get("citations") or row.get("official_citation") or "",
                cid,
            )
            docket_no = clean_whitespace(
                row.get("docket_number")
                or row.get("docketNumber")
                or row.get("docket_no")
                or row.get("docket")
                or f"CL-{cid}"
            )
            jurisdiction = _derive_jurisdiction(row, manifest)
            court_name = _derive_court_name(row)

            collected.append(
                build_candidate(
                    source_api=self.source_id,
                    kind="case_law",
                    jurisdiction=jurisdiction,
                    court_or_body=court_name,
                    title=case_name,
                    official_citation=citation,
                    docket_or_app_no=docket_no,
                    decision_or_action_date=iso_date,
                    primary_url=primary_url,
                    primary_excerpt=excerpt,
                    matched_terms=matched,
                    stable_key=f"cl-{cid}",
                )
            )

        scope_part = f", skipped_scope={skipped_scope}" if skipped_scope else ""
        msg = (
            f"Hydrated {len(collected)} candidate(s) from Helm bundle "
            f"(eligible={len(eligible_rows)}, skipped_dedup={skipped_dedup}, "
            f"skipped_window={skipped_window}{scope_part}, skipped_missing_text={skipped_missing_text}, "
            f"skipped_irrelevant={skipped_irrelevant})"
        )
        return SourceRunResult(
            source_id=self.source_id,
            display_name=self.display_name,
            status="ok",
            candidates=collected,
            http_status=http_status,
            endpoint_url=endpoint_label,
            message=_redact_secret(msg, cl_token),
            warnings=[_redact_secret(w, cl_token) for w in warnings],
        )
