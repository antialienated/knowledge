"""CanLII REST API v1 connector (key-gated: CANLII_API_KEY).

Monitors Canadian Supreme Court and provincial Courts of Appeal (`csc-scc`,
`onca`, `bcca`, `abca`, `qcca`, `mbca`, `nsca`, `skca`) for family-law,
parenting time, alienation, and Hague Convention decisions via
https://api.canlii.org/v1/.
"""

from __future__ import annotations

import os
import urllib.parse
from typing import Any

from farmers.http_client import PoliteHttpClient, UpstreamUnavailableError
from farmers.models import LegalCandidate, SourceRunResult
from farmers.sources.base import (
    BaseSource,
    build_candidate,
    clean_whitespace,
    cutoff_date,
    extract_matched_terms,
    is_within_window,
    parse_iso_date,
)

CANLII_API_V1_BASE = "https://api.canlii.org/v1"

DEFAULT_CANLII_DATABASES: tuple[tuple[str, str], ...] = (
    ("csc-scc", "Supreme Court of Canada"),
    ("onca", "Court of Appeal for Ontario"),
    ("bcca", "Court of Appeal for British Columbia"),
    ("abca", "Court of Appeal of Alberta"),
    ("qcca", "Court of Appeal of Quebec"),
)

CANLII_FAMILY_KEYWORDS: tuple[str, ...] = (
    "parental alienation",
    "alienation",
    "parenting time",
    "decision-making responsibility",
    "custody",
    "access",
    "divorce act",
    "family law",
    "child protection",
    "children's law",
    "hague convention",
    "best interests of the child",
    "garde",
    "aliénation parentale",
)


def parse_canlii_case_browse(
    payload: dict[str, Any],
    *,
    database_id: str,
    court_name: str,
    since_days: int = 30,
) -> list[LegalCandidate]:
    """Parse CanLII API v1 `caseBrowse` (and optional `keywords` metadata) into LegalCandidates."""
    cases = payload.get("cases") or []
    candidates: list[LegalCandidate] = []

    for row in cases:
        if not isinstance(row, dict):
            continue
        case_id_obj = row.get("caseId")
        case_id = (
            clean_whitespace(str(case_id_obj.get("en") or case_id_obj.get("fr") or ""))
            if isinstance(case_id_obj, dict)
            else clean_whitespace(str(case_id_obj or ""))
        )
        title = clean_whitespace(str(row.get("title") or ""))
        citation = clean_whitespace(str(row.get("citation") or ""))
        keywords = clean_whitespace(str(row.get("keywords") or ""))
        docket = clean_whitespace(str(row.get("docketNumber") or case_id))
        iso_date = parse_iso_date(str(row.get("decisionDate") or row.get("publishedDate") or ""))
        primary_url = str(row.get("url") or "").strip()
        if not primary_url and case_id:
            primary_url = f"https://www.canlii.org/en/ca/{database_id}/doc/{case_id}/{case_id}.html"

        if not title or not citation or not docket or not iso_date or not primary_url:
            continue
        if not is_within_window(iso_date, since_days):
            continue

        combined = f"{title} {keywords}"
        matched = extract_matched_terms(combined, CANLII_FAMILY_KEYWORDS)
        if not matched:
            continue

        excerpt = (
            f"{title} ({citation}, {court_name}, decided {iso_date}). Keywords: {keywords}"
            if keywords
            else f"{title} ({citation}, {court_name}, decided {iso_date})."
        )

        candidates.append(
            build_candidate(
                source_api="canlii",
                kind="case_law",
                jurisdiction="ca",
                court_or_body=court_name,
                title=title,
                official_citation=citation,
                docket_or_app_no=docket,
                decision_or_action_date=iso_date,
                primary_url=primary_url,
                primary_excerpt=excerpt,
                matched_terms=matched,
                stable_key=f"canlii-{database_id}-{case_id or citation}",
            )
        )
    return candidates


class CanLiiSource(BaseSource):
    """Official CanLII REST API v1 connector (requires CANLII_API_KEY)."""

    source_id = "canlii"
    display_name = "Canada Appellate Case Law (CanLII API v1)"
    requires_api_key = True
    api_key_env_var = "CANLII_API_KEY"

    def __init__(
        self,
        *,
        databases: tuple[tuple[str, str], ...] = DEFAULT_CANLII_DATABASES,
    ) -> None:
        self.databases = databases

    def fetch(
        self,
        *,
        since_days: int = 30,
        max_items: int = 10,
        http_client: PoliteHttpClient | None = None,
    ) -> SourceRunResult:
        api_key = os.environ.get(self.api_key_env_var or "", "").strip()
        if not api_key:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="missing_api_key",
                endpoint_url=f"{CANLII_API_V1_BASE}/caseBrowse/en/",
                message=f"Skipped: environment variable {self.api_key_env_var} is not set.",
            )

        client = http_client or PoliteHttpClient()
        collected: list[LegalCandidate] = []
        seen_urls: set[str] = set()
        warnings: list[str] = []
        last_status: int | None = None
        after_date = cutoff_date(since_days).isoformat() if since_days > 0 else ""

        for db_id, court_name in self.databases:
            if len(collected) >= max_items:
                break
            params: dict[str, str] = {
                "api_key": api_key,
                "offset": "0",
                "resultCount": "50",
            }
            if after_date:
                params["decisionDateAfter"] = after_date
            url = f"{CANLII_API_V1_BASE}/caseBrowse/en/{db_id}/?{urllib.parse.urlencode(params)}"
            try:
                resp = client.get(url, headers={"Accept": "application/json"}, enforce_robots=False)
                last_status = resp.status
                for cand in parse_canlii_case_browse(
                    resp.json(),
                    database_id=db_id,
                    court_name=court_name,
                    since_days=since_days,
                ):
                    if cand.primary_url not in seen_urls:
                        seen_urls.add(cand.primary_url)
                        collected.append(cand)
                        if len(collected) >= max_items:
                            break
            except UpstreamUnavailableError as exc:
                last_status = exc.http_status
                # Never leak api_key in warning messages
                warnings.append(f"db {db_id}: upstream unavailable (HTTP {exc.http_status})")
            except Exception as exc:
                warnings.append(f"db {db_id}: {type(exc).__name__}")

        if last_status is None and warnings:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                endpoint_url=f"{CANLII_API_V1_BASE}/caseBrowse/en/",
                message="; ".join(warnings),
                warnings=warnings,
            )

        return SourceRunResult(
            source_id=self.source_id,
            display_name=self.display_name,
            status="ok",
            candidates=collected[:max_items],
            http_status=last_status or 200,
            endpoint_url=f"{CANLII_API_V1_BASE}/caseBrowse/en/",
            message=f"Fetched {len(collected)} CanLII appellate candidate(s)",
            warnings=warnings,
        )
