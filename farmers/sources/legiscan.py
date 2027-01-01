"""LegiScan official API connector (key-gated: LEGISCAN_API_KEY).

Tracks US 50-state legislation on Kayden's Law / VAWA custody reforms,
shared-parenting presumptions, reunification therapy restrictions, and
parenting-time enforcement/contempt via https://api.legiscan.com/.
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
    extract_matched_terms,
    is_within_window,
    parse_iso_date,
)

LEGISCAN_API_BASE = "https://api.legiscan.com/"

DEFAULT_LEGISCAN_QUERIES: tuple[tuple[str, str], ...] = (
    ('"Kayden\'s Law" OR "reunification therapy"', "Kayden's Law / reunification therapy"),
    ('"parental alienation" AND custody', "parental alienation"),
    ('"shared parenting" AND "rebuttable presumption"', "shared parenting presumption"),
    ('"parenting time" AND ("contempt" OR "make-up")', "parenting time enforcement"),
)


def parse_legiscan_search(
    payload: dict[str, Any],
    *,
    matched_query_term: str,
    since_days: int = 30,
) -> list[LegalCandidate]:
    """Parse LegiScan `getSearch` / `getSearchRaw` JSON response into LegalCandidates."""
    if str(payload.get("status", "")).upper() == "ERROR":
        return []

    searchresult = payload.get("searchresult") or {}
    if not isinstance(searchresult, dict):
        return []

    candidates: list[LegalCandidate] = []
    for key, row in searchresult.items():
        if key == "summary" or not isinstance(row, dict):
            continue

        bill_id = str(row.get("bill_id") or "").strip()
        state = clean_whitespace(str(row.get("state") or "")).upper()
        bill_number = clean_whitespace(str(row.get("bill_number") or ""))
        title = clean_whitespace(str(row.get("title") or ""))
        last_action = clean_whitespace(str(row.get("last_action") or ""))
        iso_date = parse_iso_date(str(row.get("last_action_date") or ""))
        primary_url = str(row.get("state_link") or row.get("url") or "").strip()

        if not bill_id or not state or not bill_number or not title or not iso_date or not primary_url:
            continue
        if not is_within_window(iso_date, since_days):
            continue

        jurisdiction = f"us-{state.lower()}"
        official_citation = f"{state} {bill_number}"
        docket_no = f"LegiScan-{bill_id}"

        excerpt_parts = [f"{state} {bill_number}: {title}."]
        if last_action:
            excerpt_parts.append(f"Last action ({iso_date}): {last_action}.")
        excerpt = " ".join(excerpt_parts)

        terms = extract_matched_terms(f"{title} {last_action}", fallback_term=matched_query_term)
        if matched_query_term not in terms:
            terms.insert(0, matched_query_term)

        candidates.append(
            build_candidate(
                source_api="legiscan",
                kind="bill",
                jurisdiction=jurisdiction,
                court_or_body=f"{state} State Legislature (via LegiScan)",
                title=title,
                official_citation=official_citation,
                docket_or_app_no=docket_no,
                decision_or_action_date=iso_date,
                primary_url=primary_url,
                primary_excerpt=excerpt,
                matched_terms=terms,
                stable_key=f"legiscan-{state}-{bill_number}-{bill_id}",
            )
        )
    return candidates


class LegiScanSource(BaseSource):
    """Official LegiScan Pull API connector (requires LEGISCAN_API_KEY)."""

    source_id = "legiscan"
    display_name = "US 50-State Legislation (LegiScan API)"
    requires_api_key = True
    api_key_env_var = "LEGISCAN_API_KEY"

    def __init__(self, *, queries: tuple[tuple[str, str], ...] = DEFAULT_LEGISCAN_QUERIES) -> None:
        self.queries = queries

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
                endpoint_url=LEGISCAN_API_BASE,
                message=f"Skipped: environment variable {self.api_key_env_var} is not set.",
            )

        client = http_client or PoliteHttpClient()
        collected: list[LegalCandidate] = []
        seen_urls: set[str] = set()
        warnings: list[str] = []
        last_status: int | None = None

        for query_str, label in self.queries:
            if len(collected) >= max_items:
                break
            params = urllib.parse.urlencode(
                {
                    "key": api_key,
                    "op": "getSearch",
                    "state": "ALL",
                    "query": query_str,
                    "year": "2",  # current + prior legislative session
                }
            )
            url = f"{LEGISCAN_API_BASE}?{params}"
            try:
                resp = client.get(url, headers={"Accept": "application/json"}, enforce_robots=False)
                last_status = resp.status
                for cand in parse_legiscan_search(
                    resp.json(),
                    matched_query_term=label,
                    since_days=since_days,
                ):
                    if cand.primary_url not in seen_urls:
                        seen_urls.add(cand.primary_url)
                        collected.append(cand)
                        if len(collected) >= max_items:
                            break
            except UpstreamUnavailableError as exc:
                last_status = exc.http_status
                # Never leak API key in warning text
                warnings.append(f"query {label!r}: upstream unavailable (HTTP {exc.http_status})")
            except Exception as exc:
                warnings.append(f"query {label!r}: {type(exc).__name__}")

        if last_status is None and warnings:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                endpoint_url=LEGISCAN_API_BASE,
                message="; ".join(warnings),
                warnings=warnings,
            )

        return SourceRunResult(
            source_id=self.source_id,
            display_name=self.display_name,
            status="ok",
            candidates=collected[:max_items],
            http_status=last_status or 200,
            endpoint_url=LEGISCAN_API_BASE,
            message=f"Fetched {len(collected)} LegiScan US state bill candidate(s)",
            warnings=warnings,
        )
