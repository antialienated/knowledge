"""ECHR HUDOC official REST/JSON Query API connector.

Queries https://hudoc.echr.coe.int/app/query/results for Article 8 judgments
involving parental alienation, contact/access/visiting rights, and Hague
Convention non-enforcement.
"""

from __future__ import annotations

import urllib.parse
from typing import Any

from farmers.http_client import (
    AntiBotChallengeError,
    PoliteHttpClient,
    RobotsDisallowedError,
    UpstreamUnavailableError,
)
from farmers.models import LegalCandidate, SourceRunResult
from farmers.sources.base import (
    BaseSource,
    build_candidate,
    clean_whitespace,
    extract_matched_terms,
    is_within_window,
    parse_iso_date,
)

HUDOC_QUERY_API = "https://hudoc.echr.coe.int/app/query/results"
HUDOC_DOC_URL_TEMPLATE = "https://hudoc.echr.coe.int/eng?i={itemid}"

DEFAULT_HUDOC_QUERY = (
    'contentsitename:ECHR AND (NOT (doctype=PR OR doctype=HFCOMOLD OR doctype=HECOMOLD)) '
    'AND ((documentcollectionid="JUDGMENTS")) '
    'AND (article:"8") '
    'AND ("parental alienation" OR "contact rights" OR "access rights" '
    'OR "right of contact" OR "visiting rights" OR "Hague Convention")'
)

HUDOC_SELECT_FIELDS = (
    "itemid,docname,appno,kpdate,respondent,conclusion,ecli,importance,"
    "doctypebranch,article,languageisocode"
)


def parse_hudoc_results(
    payload: dict[str, Any],
    *,
    since_days: int = 30,
) -> list[LegalCandidate]:
    """Parse HUDOC JSON query response into LegalCandidates."""
    results = payload.get("results") or []
    candidates: list[LegalCandidate] = []

    for row in results:
        cols = row.get("columns") if isinstance(row, dict) else None
        if not isinstance(cols, dict):
            continue

        itemid = clean_whitespace(str(cols.get("itemid") or ""))
        docname = clean_whitespace(str(cols.get("docname") or ""))
        appno = clean_whitespace(str(cols.get("appno") or ""))
        kpdate = parse_iso_date(str(cols.get("kpdate") or ""))
        respondent = clean_whitespace(str(cols.get("respondent") or ""))
        conclusion = clean_whitespace(str(cols.get("conclusion") or ""))
        ecli = clean_whitespace(str(cols.get("ecli") or ""))
        branch = clean_whitespace(str(cols.get("doctypebranch") or "Chamber"))
        article = clean_whitespace(str(cols.get("article") or "8"))

        if not itemid or not docname or not appno or not kpdate:
            continue
        if not is_within_window(kpdate, since_days):
            continue

        official_citation = ecli if ecli else f"ECHR HUDOC {itemid}"
        primary_url = HUDOC_DOC_URL_TEMPLATE.format(itemid=urllib.parse.quote(itemid))

        excerpt_parts = [
            f"{docname} (App. no. {appno}; Respondent: {respondent or 'Council of Europe State'}; Articles: {article}).",
        ]
        if conclusion:
            excerpt_parts.append(f"Conclusion: {conclusion}")
        if ecli:
            excerpt_parts.append(f"ECLI: {ecli}")
        excerpt = " ".join(excerpt_parts)

        terms = extract_matched_terms(
            f"{docname} {conclusion} article 8",
            fallback_term="Article 8 contact/family life",
        )
        if "Article 8" not in terms:
            terms.insert(0, "Article 8")

        candidates.append(
            build_candidate(
                source_api="hudoc",
                kind="case_law",
                jurisdiction="echr",
                court_or_body=f"European Court of Human Rights ({branch})",
                title=docname,
                official_citation=official_citation,
                docket_or_app_no=appno,
                decision_or_action_date=kpdate,
                primary_url=primary_url,
                primary_excerpt=excerpt,
                matched_terms=terms,
                stable_key=f"hudoc-{itemid}-{appno}",
            )
        )

    return candidates


class HudocSource(BaseSource):
    """Official ECHR HUDOC JSON Query API connector."""

    source_id = "hudoc"
    display_name = "ECHR HUDOC Official Query API"
    requires_api_key = False

    def __init__(self, *, query: str = DEFAULT_HUDOC_QUERY) -> None:
        self.query = query

    def fetch(
        self,
        *,
        since_days: int = 30,
        max_items: int = 10,
        http_client: PoliteHttpClient | None = None,
    ) -> SourceRunResult:
        client = http_client or PoliteHttpClient()
        # Request slightly more rows so post-filtering by since_days still returns up to max_items
        fetch_length = max(max_items * 3, 25)
        params = urllib.parse.urlencode(
            {
                "query": self.query,
                "select": HUDOC_SELECT_FIELDS,
                "sort": "kpdate Descending",
                "start": "0",
                "length": str(min(fetch_length, 100)),
            }
        )
        url = f"{HUDOC_QUERY_API}?{params}"

        try:
            resp = client.get(url, headers={"Accept": "application/json"})
            payload = resp.json()
            candidates = parse_hudoc_results(payload, since_days=since_days)[:max_items]
            total_hits = payload.get("resultcount", 0)
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="ok",
                candidates=candidates,
                http_status=resp.status,
                endpoint_url=HUDOC_QUERY_API,
                message=f"Fetched {len(candidates)} HUDOC Article 8 judgment(s) within {since_days}d window (query total: {total_hits})",
            )
        except (RobotsDisallowedError, AntiBotChallengeError) as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="robots_disallowed",
                message=str(exc),
                endpoint_url=HUDOC_QUERY_API,
            )
        except UpstreamUnavailableError as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                http_status=exc.http_status,
                message=str(exc),
                endpoint_url=HUDOC_QUERY_API,
            )
        except Exception as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="error",
                message=str(exc),
                endpoint_url=HUDOC_QUERY_API,
            )
