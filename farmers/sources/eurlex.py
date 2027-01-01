"""EUR-Lex CELLAR official SPARQL API connector.

Monitors CJEU rulings (judgments, orders, Advocate General opinions) and EU acts
citing Regulation (EU) 2019/1111 (Brussels II-ter) and Regulation (EC) No 2201/2003
(Brussels II-bis) via the EU Publications Office official CELLAR SPARQL endpoint.
"""

from __future__ import annotations

import re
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

EURLEX_SPARQL_ENDPOINT = "https://publications.europa.eu/webapi/rdf/sparql"
EURLEX_DOC_URL_TEMPLATE = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}"

CASE_NO_RE = re.compile(r"\bCase\s+([CT]-\d+/\d{2}(?:\s*PPU)?)\b", re.IGNORECASE)


def build_cellar_sparql_query(limit: int = 40) -> str:
    """Build an indexed CELLAR SPARQL query over works citing Brussels II-ter / II-bis."""
    return f"""
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?work ?celex ?ecli ?date ?title ?citedCelex WHERE {{
  ?work cdm:work_cites_work ?cited .
  ?cited cdm:resource_legal_id_celex ?citedCelex .
  VALUES ?citedCelex {{
    "32019R1111"^^<http://www.w3.org/2001/XMLSchema#string>
    "32003R2201"^^<http://www.w3.org/2001/XMLSchema#string>
  }}
  ?work cdm:resource_legal_id_celex ?celex .
  FILTER(REGEX(STR(?celex), "^(620[0-9]{{2}}C[JOC]|320[0-9]{{2}}[RLD])"))
  OPTIONAL {{ ?work cdm:case-law_ecli ?ecli . }}
  OPTIONAL {{ ?work cdm:work_date_document ?date . }}
  OPTIONAL {{
    ?exp cdm:expression_belongs_to_work ?work ;
         cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
         cdm:expression_title ?title .
  }}
}} ORDER BY DESC(?date) LIMIT {int(limit)}
""".strip()


def _celex_to_case_number(celex: str, title: str) -> str:
    match = CASE_NO_RE.search(title)
    if match:
        return match.group(1)
    # Derive CJEU docket from CELEX e.g. 62025CJ0190 -> C-190/25
    m = re.match(r"^6(\d{4})C[JOCA](\d{4})", celex)
    if m:
        year_2 = m.group(1)[2:]
        num = str(int(m.group(2)))
        return f"C-{num}/{year_2}"
    return f"CELEX:{celex}"


def parse_eurlex_sparql(
    payload: dict[str, Any],
    *,
    since_days: int = 30,
) -> list[LegalCandidate]:
    """Parse CELLAR SPARQL JSON bindings into LegalCandidates."""
    bindings = (payload.get("results") or {}).get("bindings") or []
    candidates: list[LegalCandidate] = []
    seen_celex: set[str] = set()

    for row in bindings:
        if not isinstance(row, dict):
            continue
        celex = clean_whitespace((row.get("celex") or {}).get("value") or "")
        ecli = clean_whitespace((row.get("ecli") or {}).get("value") or "")
        iso_date = parse_iso_date((row.get("date") or {}).get("value") or "")
        raw_title = clean_whitespace((row.get("title") or {}).get("value") or "")
        cited = clean_whitespace((row.get("citedCelex") or {}).get("value") or "")

        if not celex or celex in seen_celex or not iso_date:
            continue
        if not is_within_window(iso_date, since_days):
            continue
        seen_celex.add(celex)

        is_case = celex.startswith("6")
        kind = "case_law" if is_case else "statute"
        court_or_body = (
            "Court of Justice of the European Union (CJEU)"
            if is_case
            else "European Union (EUR-Lex Official Journal)"
        )

        # Normalize title (CELLAR titles often use '#' as sentence separator)
        display_title = raw_title.replace("#", " — ") if raw_title else f"EUR-Lex Document {celex}"
        short_title = display_title[:240]
        official_citation = ecli if ecli else f"CELEX:{celex}"
        docket_no = _celex_to_case_number(celex, display_title)
        primary_url = EURLEX_DOC_URL_TEMPLATE.format(celex=urllib.parse.quote(celex))

        cited_label = (
            "Regulation (EU) 2019/1111 (Brussels II-ter)"
            if cited == "32019R1111"
            else "Regulation (EC) No 2201/2003 (Brussels II-bis)"
        )
        excerpt = (
            display_title
            if len(display_title) >= 30
            else f"{display_title} (CELEX {celex}; cites {cited_label})."
        )

        terms = extract_matched_terms(
            f"{display_title} {cited_label}",
            fallback_term="Brussels II-ter (2019/1111)" if cited == "32019R1111" else "Brussels II-bis (2201/2003)",
        )
        reg_tag = "2019/1111" if cited == "32019R1111" else "2201/2003"
        if reg_tag not in terms:
            terms.insert(0, reg_tag)

        candidates.append(
            build_candidate(
                source_api="eurlex",
                kind=kind,
                jurisdiction="eu",
                court_or_body=court_or_body,
                title=short_title,
                official_citation=official_citation,
                docket_or_app_no=docket_no,
                decision_or_action_date=iso_date,
                primary_url=primary_url,
                primary_excerpt=excerpt,
                matched_terms=terms,
                stable_key=f"eurlex-{celex}",
            )
        )

    return candidates


class EurLexSource(BaseSource):
    """Official EUR-Lex CELLAR SPARQL API connector."""

    source_id = "eurlex"
    display_name = "EUR-Lex CELLAR SPARQL (CJEU / Brussels II-ter)"
    requires_api_key = False

    def fetch(
        self,
        *,
        since_days: int = 30,
        max_items: int = 10,
        http_client: PoliteHttpClient | None = None,
    ) -> SourceRunResult:
        client = http_client or PoliteHttpClient()
        sparql = build_cellar_sparql_query(limit=max(max_items * 4, 40))
        url = f"{EURLEX_SPARQL_ENDPOINT}?{urllib.parse.urlencode({'query': sparql})}"

        try:
            resp = client.get(
                url,
                headers={"Accept": "application/sparql-results+json"},
                timeout=30.0,
                enforce_robots=False,  # Public SPARQL API endpoint
            )
            candidates = parse_eurlex_sparql(resp.json(), since_days=since_days)[:max_items]
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="ok",
                candidates=candidates,
                http_status=resp.status,
                endpoint_url=EURLEX_SPARQL_ENDPOINT,
                message=f"Fetched {len(candidates)} EUR-Lex/CJEU Brussels II candidate(s) within {since_days}d window",
            )
        except (RobotsDisallowedError, AntiBotChallengeError) as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="robots_disallowed",
                message=str(exc),
                endpoint_url=EURLEX_SPARQL_ENDPOINT,
            )
        except UpstreamUnavailableError as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                http_status=exc.http_status,
                message=str(exc),
                endpoint_url=EURLEX_SPARQL_ENDPOINT,
            )
        except Exception as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="error",
                message=str(exc),
                endpoint_url=EURLEX_SPARQL_ENDPOINT,
            )
