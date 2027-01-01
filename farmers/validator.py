"""Hard legal-hygiene validation gate for primary-source legal candidates.

Rejects placeholder text, missing/invalid ISO dates, portal-root-only URLs,
empty citations/docket IDs, non-official/anti-bot-blocked domains, or malformed schemas.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import json
from pathlib import Path
import re
import sys
import urllib.parse

from farmers.models import (
    LEGAL_CANDIDATE_JSON_SCHEMA,
    REQUIRED_VERIFICATION_STATUS,
    VALID_KINDS,
    LegalCandidate,
)

# Forbidden placeholder phrases (case-insensitive)
PLACEHOLDER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bto\s+be\s+confirmed\b", re.IGNORECASE),
    re.compile(r"\btbd\b", re.IGNORECASE),
    re.compile(r"\btba\b", re.IGNORECASE),
    re.compile(r"\bplaceholder\b", re.IGNORECASE),
    re.compile(r"\bpending\s+(?:citation|verification|text|url)\b", re.IGNORECASE),
    re.compile(r"\blorem\s+ipsum\b", re.IGNORECASE),
    re.compile(r"\[\s*(?:insert|todo|tbd|tbc)\b", re.IGNORECASE),
    re.compile(r"\bunknown\s+citation\b", re.IGNORECASE),
)

# Portal root paths that do not identify a specific primary document
PORTAL_ROOT_PATHS = frozenset(
    {
        "",
        "/",
        "/index",
        "/index.html",
        "/index.htm",
        "/home",
        "/home.html",
        "/homepage.html",
        "/search",
        "/search/",
        "/eng",
        "/eng/",
        "/en",
        "/en/",
        "/legal-content/en/txt",
        "/legal-content/en/txt/",
    }
)

# Domains explicitly forbidden as primary farmer outputs (e.g. Anubis PoW gated BAILII)
DISALLOWED_DOMAINS = frozenset({"bailii.org", "www.bailii.org"})

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    errors: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return self.valid


def validate_iso_date(value: str) -> str | None:
    """Return error string if `value` is not a valid strict ISO YYYY-MM-DD date."""
    if not value or not ISO_DATE_RE.match(value.strip()):
        return f"decision_or_action_date must be strict ISO YYYY-MM-DD (got {value!r})"
    try:
        parsed = date.fromisoformat(value.strip())
    except ValueError as exc:
        return f"decision_or_action_date is not a valid calendar date: {exc}"
    if parsed.year < 1800 or parsed.year > 2100:
        return f"decision_or_action_date year out of plausible range: {parsed.year}"
    return None


def validate_primary_url(url: str) -> str | None:
    """Ensure `primary_url` is a valid non-root official HTTP(S) document URL."""
    raw = (url or "").strip()
    if not raw:
        return "primary_url is empty"
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("https", "http"):
        return f"primary_url must use https/http scheme (got {parsed.scheme!r})"
    host = (parsed.hostname or "").lower()
    if not host or "." not in host:
        return f"primary_url has invalid host: {host!r}"
    if host in DISALLOWED_DOMAINS:
        return f"primary_url uses disallowed non-official/PoW-gated host: {host}"

    norm_path = parsed.path.lower()
    query_params = urllib.parse.parse_qs(parsed.query)

    # Check if path is portal-root-only AND has no document-identifying query parameters
    if norm_path in PORTAL_ROOT_PATHS:
        doc_query_keys = {"i", "uri", "celex", "id", "bill", "billid", "doc", "case", "ecli"}
        matched_doc_keys = {k.lower() for k in query_params} & doc_query_keys
        if not matched_doc_keys:
            return f"primary_url is a portal-root-only URL without document identifier: {raw}"
        # Verify at least one document query value is non-empty and non-trivial
        if not any(
            any(v.strip() for v in query_params[k])
            for k in query_params
            if k.lower() in doc_query_keys
        ):
            return f"primary_url document query parameter is empty: {raw}"
    return None


def find_placeholder_violations(candidate: LegalCandidate) -> list[str]:
    """Scan all text fields for forbidden placeholder strings."""
    fields_to_check = {
        "title": candidate.title,
        "court_or_body": candidate.court_or_body,
        "official_citation": candidate.official_citation,
        "docket_or_app_no": candidate.docket_or_app_no,
        "primary_excerpt": candidate.primary_excerpt,
        "primary_url": candidate.primary_url,
    }
    violations: list[str] = []
    for field_name, text in fields_to_check.items():
        if not text:
            continue
        for pat in PLACEHOLDER_PATTERNS:
            match = pat.search(text)
            if match:
                violations.append(
                    f"placeholder text {match.group(0)!r} found in {field_name}"
                )
                break
    return violations


def validate_candidate(candidate: LegalCandidate) -> ValidationResult:
    """Apply all hard legal-hygiene checks to a LegalCandidate."""
    errors: list[str] = []

    if not candidate.candidate_id or len(candidate.candidate_id.strip()) < 4:
        errors.append("candidate_id must be at least 4 characters")
    if not candidate.source_api or not candidate.source_api.strip():
        errors.append("source_api must be non-empty")
    if candidate.kind not in VALID_KINDS:
        errors.append(f"kind must be one of {sorted(VALID_KINDS)} (got {candidate.kind!r})")
    if not candidate.jurisdiction or len(candidate.jurisdiction.strip()) < 2:
        errors.append("jurisdiction must be non-empty")
    if not candidate.court_or_body or len(candidate.court_or_body.strip()) < 2:
        errors.append("court_or_body must be non-empty")
    if not candidate.title or len(candidate.title.strip()) < 3:
        errors.append("title must be at least 3 characters")
    if not candidate.official_citation or len(candidate.official_citation.strip()) < 2:
        errors.append("official_citation must be non-empty")
    if not candidate.docket_or_app_no or len(candidate.docket_or_app_no.strip()) < 2:
        errors.append("docket_or_app_no must be non-empty")

    date_err = validate_iso_date(candidate.decision_or_action_date)
    if date_err:
        errors.append(date_err)

    url_err = validate_primary_url(candidate.primary_url)
    if url_err:
        errors.append(url_err)

    if not candidate.primary_excerpt or len(candidate.primary_excerpt.strip()) < 10:
        errors.append("primary_excerpt must contain verbatim API text (>= 10 chars)")

    if not candidate.matched_terms or not all(
        isinstance(t, str) and t.strip() for t in candidate.matched_terms
    ):
        errors.append("matched_terms must contain at least one non-empty term")

    if not SHA256_RE.match((candidate.content_sha256 or "").strip()):
        errors.append("content_sha256 must be a 64-character lowercase hex SHA-256 digest")

    try:
        datetime.fromisoformat(candidate.fetched_at.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        errors.append(f"fetched_at must be a valid ISO-8601 timestamp (got {candidate.fetched_at!r})")

    if candidate.verification_status != REQUIRED_VERIFICATION_STATUS:
        errors.append(
            f"verification_status must always be {REQUIRED_VERIFICATION_STATUS!r} "
            f"(got {candidate.verification_status!r})"
        )

    errors.extend(find_placeholder_violations(candidate))

    return ValidationResult(valid=len(errors) == 0, errors=tuple(errors))


def validate_queue_directory(queue_dir: Path) -> tuple[int, list[tuple[Path, tuple[str, ...]]]]:
    """Validate every candidate JSON sidecar under `<queue_dir>/candidates/`."""
    candidates_root = queue_dir / "candidates"
    if not candidates_root.exists():
        return 0, []

    checked = 0
    failures: list[tuple[Path, tuple[str, ...]]] = []
    for json_path in sorted(candidates_root.rglob("*.json")):
        checked += 1
        try:
            raw = json.loads(json_path.read_text(encoding="utf-8"))
            cand = LegalCandidate.from_dict(raw)
            res = validate_candidate(cand)
            if not res.valid:
                failures.append((json_path, res.errors))
        except Exception as exc:
            failures.append((json_path, (f"parse/schema error: {exc}",)))
    return checked, failures


def main(argv: list[str] | None = None) -> int:
    """Standalone CLI validator for CI workflows (`python3 -m farmers.validator review-queue`)."""
    args = argv if argv is not None else sys.argv[1:]
    queue_dir = Path(args[0]) if args else Path("review-queue")
    checked, failures = validate_queue_directory(queue_dir)
    if failures:
        print(f"VALIDATION FAILED: {len(failures)}/{checked} candidate files invalid:", file=sys.stderr)
        for path, errs in failures:
            print(f"  - {path}:", file=sys.stderr)
            for err in errs:
                print(f"      * {err}", file=sys.stderr)
        return 1
    print(f"VALIDATION PASSED: {checked} candidate file(s) verified against {LEGAL_CANDIDATE_JSON_SCHEMA['title']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
