"""Base connector interface and shared deterministic parsing helpers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import re
from typing import Iterable

from farmers.http_client import PoliteHttpClient
from farmers.models import (
    REQUIRED_VERIFICATION_STATUS,
    LegalCandidate,
    SourceRunResult,
    compute_content_sha256,
    make_candidate_id,
    utc_now_iso,
)

# Shared high-signal domain terms for deterministic matching
DEFAULT_FAMILY_TERMS: tuple[str, ...] = (
    "parental alienation",
    "alienating behaviour",
    "alienating behavior",
    "alienating behaviours",
    "alienating behaviors",
    "implacable hostility",
    "contact enforcement",
    "contact rights",
    "right of contact",
    "access rights",
    "visiting rights",
    "parenting time",
    "reunification therapy",
    "gatekeeping",
    "hague convention",
    "child abduction",
    "parental responsibility",
    "brussels ii",
    "2019/1111",
    "2201/2003",
    "children act 1989",
    "children and families act 2014",
    "presumption of parental involvement",
    "kayden's law",
    "shared parenting",
    "uccjea",
    "family justice council",
    "section 1(2a)",
    "s.1(2a)",
)


def cutoff_date(since_days: int, *, today: date | None = None) -> date:
    """Compute inclusive UTC cutoff date for `since_days`."""
    ref = today or datetime.now(timezone.utc).date()
    return ref - timedelta(days=max(0, since_days))


def clean_whitespace(text: str) -> str:
    """Collapse internal whitespace cleanly while preserving verbatim words."""
    return re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()


def parse_iso_date(raw: str | None) -> str | None:
    """Parse common official API date formats into strict ISO YYYY-MM-DD."""
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None

    # ISO-8601 prefix YYYY-MM-DD
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", s)
    if m:
        try:
            date.fromisoformat(m.group(1))
            return m.group(1)
        except ValueError:
            return None

    # RFC 2822 (RSS pubDate)
    try:
        dt = parsedate_to_datetime(s)
        if dt is not None:
            return dt.date().isoformat()
    except (TypeError, ValueError, IndexError):
        pass

    # DD/MM/YYYY or DD Month YYYY
    for fmt in ("%d/%m/%Y", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def is_within_window(iso_date: str, since_days: int, *, today: date | None = None) -> bool:
    """Return True if `iso_date` >= today - since_days (or since_days <= 0 means no window)."""
    if since_days <= 0:
        return True
    try:
        d = date.fromisoformat(iso_date)
    except ValueError:
        return False
    return d >= cutoff_date(since_days, today=today)


def extract_matched_terms(
    text: str,
    terms: Iterable[str] = DEFAULT_FAMILY_TERMS,
    *,
    fallback_term: str | None = None,
) -> list[str]:
    """Return sorted unique domain terms matched case-insensitively in `text`."""
    lowered = (text or "").lower()
    matched = sorted({t for t in terms if t.lower() in lowered})
    if not matched and fallback_term:
        return [fallback_term]
    return matched


def build_candidate(
    *,
    source_api: str,
    kind: str,
    jurisdiction: str,
    court_or_body: str,
    title: str,
    official_citation: str,
    docket_or_app_no: str,
    decision_or_action_date: str,
    primary_url: str,
    primary_excerpt: str,
    matched_terms: list[str],
    stable_key: str | None = None,
    fetched_at: str | None = None,
) -> LegalCandidate:
    """Construct a deterministic LegalCandidate with computed SHA-256 and candidate_id."""
    cleaned_excerpt = clean_whitespace(primary_excerpt)[:2000]
    cleaned_title = clean_whitespace(title)[:300]
    cleaned_court = clean_whitespace(court_or_body)[:200]
    cleaned_cit = clean_whitespace(official_citation)[:160]
    cleaned_docket = clean_whitespace(docket_or_app_no)[:120]
    key = stable_key or f"{cleaned_cit}-{cleaned_docket}-{decision_or_action_date}"

    sha = compute_content_sha256(
        source_api=source_api,
        official_citation=cleaned_cit,
        docket_or_app_no=cleaned_docket,
        decision_or_action_date=decision_or_action_date,
        primary_url=primary_url.strip(),
        primary_excerpt=cleaned_excerpt,
    )
    return LegalCandidate(
        candidate_id=make_candidate_id(source_api, jurisdiction, key),
        source_api=source_api,
        kind=kind,
        jurisdiction=jurisdiction,
        court_or_body=cleaned_court,
        title=cleaned_title,
        official_citation=cleaned_cit,
        docket_or_app_no=cleaned_docket,
        decision_or_action_date=decision_or_action_date,
        primary_url=primary_url.strip(),
        primary_excerpt=cleaned_excerpt,
        matched_terms=list(dict.fromkeys(t.strip() for t in matched_terms if t.strip())),
        content_sha256=sha,
        fetched_at=fetched_at or utc_now_iso(),
        verification_status=REQUIRED_VERIFICATION_STATUS,
    )


class BaseSource(ABC):
    """Abstract base class for every official primary-source legal farmer."""

    source_id: str = ""
    display_name: str = ""
    requires_api_key: bool = False
    api_key_env_var: str | None = None

    @abstractmethod
    def fetch(
        self,
        *,
        since_days: int = 30,
        max_items: int = 10,
        http_client: PoliteHttpClient | None = None,
    ) -> SourceRunResult:
        """Query the official primary-source API and return structured candidates."""
