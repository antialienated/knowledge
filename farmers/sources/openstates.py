"""OpenStates v3 official REST API connector (key-gated: OPENSTATES_API_KEY).

Complements LegiScan for US 50-state family law, child custody, shared parenting,
and Kayden's Law / reunification therapy legislative tracking via
https://v3.openstates.org/bills.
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

OPENSTATES_BILLS_V3 = "https://v3.openstates.org/bills"

DEFAULT_OPENSTATES_QUERIES: tuple[tuple[str, str], ...] = (
    ("parental alienation", "parental alienation"),
    ("reunification therapy", "reunification therapy"),
    ("shared parenting", "shared parenting"),
    ("child custody parenting time", "parenting time"),
)


def _jurisdiction_slug(raw_jurisdiction: dict[str, Any] | str | None) -> str:
    if isinstance(raw_jurisdiction, dict):
        jid = str(raw_jurisdiction.get("id") or "")
        m = re.search(r"state:([a-z]{2})", jid, re.IGNORECASE)
        if m:
            return f"us-{m.group(1).lower()}"
        name = clean_whitespace(str(raw_jurisdiction.get("name") or "")).lower()
        return f"us-{re.sub(r'[^a-z0-9]+', '-', name).strip('-')}" if name else "us"
    return "us"


def parse_openstates_v3(
    payload: dict[str, Any],
    *,
    matched_query_term: str,
    since_days: int = 30,
) -> list[LegalCandidate]:
    """Parse OpenStates v3 `/bills` JSON response into LegalCandidates."""
    results = payload.get("results") or []
    candidates: list[LegalCandidate] = []

    for row in results:
        if not isinstance(row, dict):
            continue
        bill_id = clean_whitespace(str(row.get("id") or ""))
        identifier = clean_whitespace(str(row.get("identifier") or ""))
        title = clean_whitespace(str(row.get("title") or ""))
        session = clean_whitespace(str(row.get("session") or ""))
        iso_date = parse_iso_date(
            str(row.get("latest_action_date") or row.get("updated_at") or "")
        )
        if not bill_id or not identifier or not title or not iso_date:
            continue
        if not is_within_window(iso_date, since_days):
            continue

        # Prefer official state legislature source URL if present, fallback to openstates_url
        primary_url = ""
        sources = row.get("sources") or []
        if isinstance(sources, list):
            for src in sources:
                if isinstance(src, dict) and str(src.get("url") or "").startswith("http"):
                    primary_url = str(src["url"]).strip()
                    break
        if not primary_url:
            primary_url = str(row.get("openstates_url") or "").strip()
        if not primary_url:
            continue

        jur_obj = row.get("jurisdiction") or {}
        jur_name = (
            clean_whitespace(str(jur_obj.get("name") or "US State Legislature"))
            if isinstance(jur_obj, dict)
            else "US State Legislature"
        )
        jur_slug = _jurisdiction_slug(jur_obj)
        latest_action = clean_whitespace(str(row.get("latest_action_description") or ""))

        official_citation = f"{jur_name} {identifier}" + (f" ({session})" if session else "")
        excerpt_parts = [f"{official_citation}: {title}."]
        if latest_action:
            excerpt_parts.append(f"Latest action ({iso_date}): {latest_action}.")
        excerpt = " ".join(excerpt_parts)

        terms = extract_matched_terms(f"{title} {latest_action}", fallback_term=matched_query_term)
        if matched_query_term not in terms:
            terms.insert(0, matched_query_term)

        candidates.append(
            build_candidate(
                source_api="openstates",
                kind="bill",
                jurisdiction=jur_slug,
                court_or_body=f"{jur_name} Legislature (via OpenStates v3)",
                title=title,
                official_citation=official_citation,
                docket_or_app_no=bill_id,
                decision_or_action_date=iso_date,
                primary_url=primary_url,
                primary_excerpt=excerpt,
                matched_terms=terms,
                stable_key=f"openstates-{bill_id}",
            )
        )
    return candidates


class OpenStatesSource(BaseSource):
    """Official OpenStates v3 API connector (requires OPENSTATES_API_KEY)."""

    source_id = "openstates"
    display_name = "US State Legislation (OpenStates API v3)"
    requires_api_key = True
    api_key_env_var = "OPENSTATES_API_KEY"

    def __init__(self, *, queries: tuple[tuple[str, str], ...] = DEFAULT_OPENSTATES_QUERIES) -> None:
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
                endpoint_url=OPENSTATES_BILLS_V3,
                message=f"Skipped: environment variable {self.api_key_env_var} is not set.",
            )

        client = http_client or PoliteHttpClient()
        collected: list[LegalCandidate] = []
        seen_urls: set[str] = set()
        warnings: list[str] = []
        last_status: int | None = None
        action_since = cutoff_date(since_days).isoformat() if since_days > 0 else ""

        headers = {
            "X-API-KEY": api_key,
            "Accept": "application/json",
        }

        for query_str, label in self.queries:
            if len(collected) >= max_items:
                break
            params: dict[str, str] = {
                "q": query_str,
                "sort": "updated_desc",
                "per_page": str(min(max_items, 20)),
            }
            if action_since:
                params["action_since"] = action_since
            url = f"{OPENSTATES_BILLS_V3}?{urllib.parse.urlencode(params)}"
            try:
                resp = client.get(url, headers=headers, enforce_robots=False)
                last_status = resp.status
                for cand in parse_openstates_v3(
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
                endpoint_url=OPENSTATES_BILLS_V3,
                message="; ".join(warnings),
                warnings=warnings,
            )

        return SourceRunResult(
            source_id=self.source_id,
            display_name=self.display_name,
            status="ok",
            candidates=collected[:max_items],
            http_status=last_status or 200,
            endpoint_url=OPENSTATES_BILLS_V3,
            message=f"Fetched {len(collected)} OpenStates v3 US bill candidate(s)",
            warnings=warnings,
        )
