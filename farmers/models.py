"""Strict data models and JSON schema helpers for primary-source legal candidates."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any

VALID_KINDS = frozenset({"case_law", "statute", "bill"})
REQUIRED_VERIFICATION_STATUS = "pending_human_review"

REQUIRED_FIELDS = (
    "candidate_id",
    "source_api",
    "kind",
    "jurisdiction",
    "court_or_body",
    "title",
    "official_citation",
    "docket_or_app_no",
    "decision_or_action_date",
    "primary_url",
    "primary_excerpt",
    "matched_terms",
    "content_sha256",
    "fetched_at",
    "verification_status",
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def compute_content_sha256(
    *,
    source_api: str,
    official_citation: str,
    docket_or_app_no: str,
    decision_or_action_date: str,
    primary_url: str,
    primary_excerpt: str,
) -> str:
    """Compute a deterministic SHA-256 fingerprint over canonical primary-source fields."""
    canonical = json.dumps(
        {
            "source_api": source_api.strip(),
            "official_citation": official_citation.strip(),
            "docket_or_app_no": docket_or_app_no.strip(),
            "decision_or_action_date": decision_or_action_date.strip(),
            "primary_url": primary_url.strip(),
            "primary_excerpt": primary_excerpt.strip(),
        },
        sort_keys=True,
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def make_candidate_id(source_api: str, jurisdiction: str, stable_key: str) -> str:
    """Build a deterministic, URL-safe candidate_id."""
    slug = slugify(f"{source_api}-{jurisdiction}-{stable_key}", max_len=72)
    digest = hashlib.sha256(f"{source_api}|{jurisdiction}|{stable_key}".encode("utf-8")).hexdigest()[:10]
    return f"{slug}-{digest}"


def slugify(text: str, max_len: int = 80) -> str:
    """Convert arbitrary text to a lowercase ASCII hyphenated slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip("-")
    return cleaned or "candidate"


@dataclass(frozen=True)
class LegalCandidate:
    """Immutable primary-source legal candidate awaiting human legal verification."""

    candidate_id: str
    source_api: str
    kind: str
    jurisdiction: str
    court_or_body: str
    title: str
    official_citation: str
    docket_or_app_no: str
    decision_or_action_date: str
    primary_url: str
    primary_excerpt: str
    matched_terms: list[str]
    content_sha256: str
    fetched_at: str
    verification_status: str = REQUIRED_VERIFICATION_STATUS

    def to_dict(self) -> dict[str, Any]:
        """Serialize candidate to a JSON-compatible dictionary."""
        data = asdict(self)
        data["matched_terms"] = list(self.matched_terms)
        return data

    def to_json(self, indent: int = 2) -> str:
        """Serialize candidate to pretty JSON."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False, sort_keys=True) + "\n"

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "LegalCandidate":
        """Construct a LegalCandidate from a dictionary, enforcing required keys."""
        missing = [k for k in REQUIRED_FIELDS if k not in raw]
        if missing:
            raise ValueError(f"Missing required LegalCandidate fields: {', '.join(missing)}")
        matched_terms = raw["matched_terms"]
        if not isinstance(matched_terms, list) or not all(isinstance(t, str) for t in matched_terms):
            raise ValueError("matched_terms must be a list of strings")
        return cls(
            candidate_id=str(raw["candidate_id"]),
            source_api=str(raw["source_api"]),
            kind=str(raw["kind"]),
            jurisdiction=str(raw["jurisdiction"]),
            court_or_body=str(raw["court_or_body"]),
            title=str(raw["title"]),
            official_citation=str(raw["official_citation"]),
            docket_or_app_no=str(raw["docket_or_app_no"]),
            decision_or_action_date=str(raw["decision_or_action_date"]),
            primary_url=str(raw["primary_url"]),
            primary_excerpt=str(raw["primary_excerpt"]),
            matched_terms=[str(t) for t in matched_terms],
            content_sha256=str(raw["content_sha256"]),
            fetched_at=str(raw["fetched_at"]),
            verification_status=str(raw["verification_status"]),
        )


@dataclass
class SourceRunResult:
    """Structured execution report for a single official-API connector."""

    source_id: str
    display_name: str
    status: str  # ok | missing_api_key | missing_config | compliance_blocked | robots_disallowed | upstream_unavailable | error
    candidates: list[LegalCandidate] = field(default_factory=list)
    message: str = ""
    http_status: int | None = None
    endpoint_url: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "display_name": self.display_name,
            "status": self.status,
            "candidate_count": len(self.candidates),
            "http_status": self.http_status,
            "endpoint_url": self.endpoint_url,
            "message": self.message,
            "warnings": list(self.warnings),
        }


LEGAL_CANDIDATE_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "LegalCandidate",
    "type": "object",
    "additionalProperties": False,
    "required": list(REQUIRED_FIELDS),
    "properties": {
        "candidate_id": {"type": "string", "minLength": 4},
        "source_api": {"type": "string", "minLength": 2},
        "kind": {"type": "string", "enum": sorted(VALID_KINDS)},
        "jurisdiction": {"type": "string", "minLength": 2},
        "court_or_body": {"type": "string", "minLength": 2},
        "title": {"type": "string", "minLength": 3},
        "official_citation": {"type": "string", "minLength": 2},
        "docket_or_app_no": {"type": "string", "minLength": 2},
        "decision_or_action_date": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
        "primary_url": {"type": "string", "format": "uri"},
        "primary_excerpt": {"type": "string", "minLength": 10},
        "matched_terms": {
            "type": "array",
            "minItems": 1,
            "items": {"type": "string", "minLength": 1},
        },
        "content_sha256": {"type": "string", "pattern": r"^[0-9a-f]{64}$"},
        "fetched_at": {"type": "string", "minLength": 20},
        "verification_status": {"type": "string", "const": REQUIRED_VERIFICATION_STATUS},
    },
}
