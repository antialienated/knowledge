"""CourtListener REST API v4 connector (key-gated: COURTLISTENER_API_TOKEN).

Monitors US federal and state appellate opinions for parental alienation,
gatekeeping, UCCJEA, Hague Convention (ICARA), and custody interference via
Free Law Project's official CourtListener v4 Search API.
"""

from __future__ import annotations

import os
import re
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

COURTLISTENER_SEARCH_V4 = "https://www.courtlistener.com/api/rest/v4/search/"
COURTLISTENER_BASE_URL = "https://www.courtlistener.com"

HTML_TAG_RE = re.compile(r"<[^>]+>")

DEFAULT_CL_QUERIES: tuple[tuple[str, str], ...] = (
    ('"parental alienation" AND custody', "parental alienation"),
    ('"gatekeeping" AND "parenting time"', "gatekeeping"),
    ('"UCCJEA" AND ("custody" OR "parenting")', "UCCJEA"),
    ('"Hague Convention" AND "child abduction" AND "custody"', "Hague Convention"),
)


def _strip_html(raw: str) -> str:
    return clean_whitespace(HTML_TAG_RE.sub(" ", raw or ""))


def parse_courtlistener_v4(
    payload: dict[str, Any],
    *,
    matched_query_term: str,
    since_days: int = 30,
) -> list[LegalCandidate]:
    """Parse CourtListener REST API v4 search results into LegalCandidates."""
    results = payload.get("results") or []
    candidates: list[LegalCandidate] = []

    for row in results:
        if not isinstance(row, dict):
            continue
        case_name = clean_whitespace(
            str(row.get("caseName") or row.get("caseNameFull") or "")
        )
        iso_date = parse_iso_date(str(row.get("dateFiled") or ""))
        if not case_name or not iso_date or not is_within_window(iso_date, since_days):
            continue

        abs_url = str(row.get("absolute_url") or "").strip()
        if not abs_url:
            continue
        primary_url = (
            abs_url
            if abs_url.startswith("http")
            else f"{COURTLISTENER_BASE_URL}{abs_url if abs_url.startswith('/') else '/' + abs_url}"
        )

        citations = row.get("citation") or []
        if isinstance(citations, list) and citations:
            official_citation = clean_whitespace(str(citations[0]))
        elif isinstance(citations, str) and citations.strip():
            official_citation = clean_whitespace(citations)
        else:
            cluster_id = row.get("cluster_id") or row.get("id")
            official_citation = f"CourtListener Cluster {cluster_id}" if cluster_id else ""

        docket_no = clean_whitespace(
            str(row.get("docketNumber") or row.get("docket_id") or row.get("cluster_id") or "")
        )
        court = clean_whitespace(str(row.get("court") or row.get("court_id") or "US Court"))

        if not official_citation or not docket_no:
            continue

        # Extract verbatim snippet from nested opinions[0].snippet or top-level snippet
        snippet = ""
        opinions = row.get("opinions") or []
        if isinstance(opinions, list) and opinions and isinstance(opinions[0], dict):
            snippet = _strip_html(str(opinions[0].get("snippet") or ""))
        if not snippet:
            snippet = _strip_html(str(row.get("snippet") or ""))
        if len(snippet) < 20:
            snippet = f"{case_name}, {official_citation} ({court}, filed {iso_date})."

        terms = extract_matched_terms(f"{case_name} {snippet}", fallback_term=matched_query_term)
        if matched_query_term not in terms:
            terms.insert(0, matched_query_term)

        candidates.append(
            build_candidate(
                source_api="courtlistener",
                kind="case_law",
                jurisdiction="us",
                court_or_body=court,
                title=case_name,
                official_citation=official_citation,
                docket_or_app_no=docket_no,
                decision_or_action_date=iso_date,
                primary_url=primary_url,
                primary_excerpt=snippet,
                matched_terms=terms,
                stable_key=f"cl-{row.get('cluster_id') or docket_no}",
            )
        )
    return candidates


class CourtListenerSource(BaseSource):
    """Official CourtListener REST API v4 connector (requires COURTLISTENER_API_TOKEN)."""

    source_id = "courtlistener"
    display_name = "US CourtListener REST API v4 (Free Law Project)"
    requires_api_key = True
    api_key_env_var = "COURTLISTENER_API_TOKEN"

    def __init__(self, *, queries: tuple[tuple[str, str], ...] = DEFAULT_CL_QUERIES) -> None:
        self.queries = queries

    def fetch(
        self,
        *,
        since_days: int = 30,
        max_items: int = 10,
        http_client: PoliteHttpClient | None = None,
    ) -> SourceRunResult:
        token = os.environ.get(self.api_key_env_var or "", "").strip()
        if not token:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="missing_api_key",
                endpoint_url=COURTLISTENER_SEARCH_V4,
                message=f"Skipped: environment variable {self.api_key_env_var} is not set.",
            )

        client = http_client or PoliteHttpClient()
        collected: list[LegalCandidate] = []
        seen_urls: set[str] = set()
        warnings: list[str] = []
        last_status: int | None = None
        filed_after = cutoff_date(since_days).isoformat() if since_days > 0 else ""

        headers = {
            "Authorization": f"Token {token}",
            "Accept": "application/json",
        }

        for query_str, label in self.queries:
            if len(collected) >= max_items:
                break
            params: dict[str, str] = {
                "type": "o",
                "q": query_str,
                "order_by": "dateFiled desc",
            }
            if filed_after:
                params["filed_after"] = filed_after
            url = f"{COURTLISTENER_SEARCH_V4}?{urllib.parse.urlencode(params)}"
            try:
                resp = client.get(url, headers=headers, enforce_robots=False)
                last_status = resp.status
                for cand in parse_courtlistener_v4(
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
                warnings.append(f"query {label!r}: {exc}")
            except Exception as exc:
                warnings.append(f"query {label!r}: {exc}")

        if last_status is None and warnings:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                endpoint_url=COURTLISTENER_SEARCH_V4,
                message="; ".join(warnings),
                warnings=warnings,
            )

        return SourceRunResult(
            source_id=self.source_id,
            display_name=self.display_name,
            status="ok",
            candidates=collected[:max_items],
            http_status=last_status or 200,
            endpoint_url=COURTLISTENER_SEARCH_V4,
            message=f"Fetched {len(collected)} US CourtListener v4 opinion candidate(s)",
            warnings=warnings,
        )
