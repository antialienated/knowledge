"""UK National Archives Find Case Law (caselaw.nationalarchives.gov.uk) Atom/AKN connector.

Zero-key official UK government primary source (explicitly replaces BAILII, which
enforces Anubis PoW and must never be scraped).
"""

from __future__ import annotations

import urllib.parse
import xml.etree.ElementTree as ET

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
    cutoff_date,
    extract_matched_terms,
    is_within_window,
    parse_iso_date,
)

ATOM_NS = "http://www.w3.org/2005/Atom"
TNA_NS = "https://caselaw.nationalarchives.gov.uk"
AKN_NS = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"

UK_TNA_ATOM_URL = "https://caselaw.nationalarchives.gov.uk/atom.xml"

# Official UK TNA court slugs covering Family Court, High Court Family Div, Court of Appeal, UKSC
DEFAULT_COURTS: tuple[str, ...] = ("ewfc", "ewhc/fam", "ewca/civ", "uksc")

# Targeted official full-text queries
DEFAULT_QUERIES: tuple[tuple[str, str], ...] = (
    ('"alienating behaviour"', "alienating behaviour"),
    ('"parental alienation"', "parental alienation"),
    ('"implacable hostility"', "implacable hostility"),
    ('"Family Justice Council" AND "contact"', "Family Justice Council"),
)


def extract_akn_verbatim_excerpt(xml_bytes: bytes, search_terms: list[str], max_chars: int = 900) -> str:
    """Extract a concise verbatim paragraph from official Akoma Ntoso XML matching search terms."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return ""

    paragraphs: list[str] = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag == "p":
            txt = clean_whitespace("".join(elem.itertext()))
            if len(txt) >= 40:
                paragraphs.append(txt)

    lowered_terms = [t.lower() for t in search_terms if t]
    for para in paragraphs:
        p_low = para.lower()
        if any(term in p_low for term in lowered_terms):
            return para[:max_chars]

    # Fallback: first substantive paragraph of the judgment body
    for para in paragraphs:
        if len(para) >= 80:
            return para[:max_chars]
    return ""


def parse_uk_tna_atom(
    xml_bytes: bytes,
    *,
    matched_query_term: str,
    since_days: int = 30,
    http_client: PoliteHttpClient | None = None,
    fetch_akn_excerpt: bool = True,
) -> list[LegalCandidate]:
    """Parse UK National Archives Find Case Law Atom XML into LegalCandidates."""
    root = ET.fromstring(xml_bytes)
    candidates: list[LegalCandidate] = []

    for entry in root.findall(f"{{{ATOM_NS}}}entry"):
        title = clean_whitespace(entry.findtext(f"{{{ATOM_NS}}}title") or "")
        published_raw = entry.findtext(f"{{{ATOM_NS}}}published") or entry.findtext(f"{{{ATOM_NS}}}updated") or ""
        iso_date = parse_iso_date(published_raw)
        if not iso_date or not is_within_window(iso_date, since_days):
            continue

        court_name = clean_whitespace(
            entry.findtext(f"{{{ATOM_NS}}}author/{{{ATOM_NS}}}name") or "UK Courts & Tribunals"
        )

        primary_url = ""
        akn_url = ""
        for link in entry.findall(f"{{{ATOM_NS}}}link"):
            rel = (link.attrib.get("rel") or "").lower()
            ltype = (link.attrib.get("type") or "").lower()
            href = (link.attrib.get("href") or "").strip()
            if not href:
                continue
            if rel == "alternate" and not ltype and not primary_url:
                primary_url = href
            elif "akn+xml" in ltype or href.endswith("/data.xml"):
                akn_url = href

        ncn = ""
        fclid = ""
        slug_id = ""
        for ident in entry.findall(f"{{{TNA_NS}}}identifier"):
            itype = (ident.attrib.get("type") or "").lower()
            val = clean_whitespace(ident.text or "")
            if itype == "ukncn" and val:
                ncn = val
                slug_id = (ident.attrib.get("slug") or "").strip()
            elif itype == "fclid" and val:
                fclid = val
        tna_uri = clean_whitespace(entry.findtext(f"{{{TNA_NS}}}uri") or "")

        official_citation = ncn or (f"TNA:{fclid}" if fclid else tna_uri)
        docket_or_app_no = slug_id or fclid or tna_uri
        if not title or not primary_url or not official_citation or not docket_or_app_no:
            continue

        summary_text = clean_whitespace(entry.findtext(f"{{{ATOM_NS}}}summary") or "")
        excerpt = ""
        if fetch_akn_excerpt and http_client is not None and akn_url:
            try:
                akn_resp = http_client.get(
                    akn_url,
                    headers={"Accept": "application/akn+xml, application/xml"},
                    timeout=15.0,
                )
                excerpt = extract_akn_verbatim_excerpt(akn_resp.body, [matched_query_term])
            except Exception:
                excerpt = ""

        if not excerpt:
            excerpt = (
                summary_text
                if len(summary_text) >= 20
                else f"{title} ({official_citation}), {court_name}, published {iso_date} via The National Archives Find Case Law."
            )

        terms = extract_matched_terms(
            f"{title} {excerpt}",
            fallback_term=matched_query_term,
        )
        if matched_query_term not in terms:
            terms.insert(0, matched_query_term)

        candidates.append(
            build_candidate(
                source_api="uk_tna",
                kind="case_law",
                jurisdiction="uk",
                court_or_body=court_name,
                title=title,
                official_citation=official_citation,
                docket_or_app_no=docket_or_app_no,
                decision_or_action_date=iso_date,
                primary_url=primary_url,
                primary_excerpt=excerpt,
                matched_terms=terms,
                stable_key=tna_uri or slug_id or official_citation,
            )
        )

    return candidates


class UkTnaSource(BaseSource):
    """Official UK National Archives Find Case Law Atom/Akoma Ntoso connector."""

    source_id = "uk_tna"
    display_name = "UK National Archives Find Case Law"
    requires_api_key = False

    def __init__(
        self,
        *,
        courts: tuple[str, ...] = DEFAULT_COURTS,
        queries: tuple[tuple[str, str], ...] = DEFAULT_QUERIES,
        fetch_akn_excerpt: bool = True,
    ) -> None:
        self.courts = courts
        self.queries = queries
        self.fetch_akn_excerpt = fetch_akn_excerpt

    def fetch(
        self,
        *,
        since_days: int = 30,
        max_items: int = 10,
        http_client: PoliteHttpClient | None = None,
    ) -> SourceRunResult:
        client = http_client or PoliteHttpClient()
        collected: list[LegalCandidate] = []
        seen_urls: set[str] = set()
        warnings: list[str] = []
        last_status: int | None = None

        from_date = cutoff_date(since_days).isoformat() if since_days > 0 else ""

        for query_str, label in self.queries:
            if len(collected) >= max_items:
                break
            params: list[tuple[str, str]] = [
                ("query", query_str),
                ("order", "-date"),
                ("per_page", str(min(max_items, 15))),
            ]
            for court in self.courts:
                params.append(("court", court))
            if from_date:
                params.append(("from_date", from_date))

            url = f"{UK_TNA_ATOM_URL}?{urllib.parse.urlencode(params)}"
            try:
                resp = client.get(url, headers={"Accept": "application/atom+xml, application/xml"})
                last_status = resp.status
                parsed = parse_uk_tna_atom(
                    resp.body,
                    matched_query_term=label,
                    since_days=since_days,
                    http_client=client,
                    fetch_akn_excerpt=self.fetch_akn_excerpt,
                )
                for cand in parsed:
                    if cand.primary_url in seen_urls:
                        continue
                    seen_urls.add(cand.primary_url)
                    collected.append(cand)
                    if len(collected) >= max_items:
                        break
            except (RobotsDisallowedError, AntiBotChallengeError) as exc:
                return SourceRunResult(
                    source_id=self.source_id,
                    display_name=self.display_name,
                    status="robots_disallowed",
                    message=str(exc),
                    endpoint_url=UK_TNA_ATOM_URL,
                )
            except UpstreamUnavailableError as exc:
                warnings.append(f"query {label!r}: {exc}")
                last_status = exc.http_status
            except Exception as exc:
                warnings.append(f"query {label!r}: {exc}")

        if last_status is None and warnings:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                message="; ".join(warnings),
                endpoint_url=UK_TNA_ATOM_URL,
                warnings=warnings,
            )

        return SourceRunResult(
            source_id=self.source_id,
            display_name=self.display_name,
            status="ok",
            candidates=collected[:max_items],
            http_status=last_status or 200,
            endpoint_url=UK_TNA_ATOM_URL,
            message=f"Fetched {len(collected)} UK TNA case law candidate(s)"
            + (f" ({len(warnings)} warning(s))" if warnings else ""),
            warnings=warnings,
        )
