"""UK Legislation (legislation.gov.uk Atom/XML + official UK Parliament Bills API).

Monitors:
  1. Official `legislation.gov.uk` Atom/CLML feeds for Children Act 1989 (`ukpga/1989/41`)
     and Children and Families Act 2014 (`ukpga/2014/6`) amendments, commencements,
     and s.1(2A) presumption-of-parental-involvement repeal legislation.
  2. Official UK Parliament Bills REST API (`bills-api.parliament.uk/api/v1/Bills`)
     tracking live UK Parliamentary Bills affecting children, family courts, and parental
     involvement — providing resilient official coverage even during temporary
     `legislation.gov.uk` maintenance windows.
"""

from __future__ import annotations

import urllib.parse
import xml.etree.ElementTree as ET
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

ATOM_NS = "http://www.w3.org/2005/Atom"
UKM_NS = "http://www.legislation.gov.uk/namespaces/metadata"

UK_LEGISLATION_FEEDS: tuple[tuple[str, str, str], ...] = (
    (
        "ukpga/1989/41",
        "Children Act 1989",
        "https://www.legislation.gov.uk/changes/affected/ukpga/1989/41/data.feed",
    ),
    (
        "ukpga/2014/6",
        "Children and Families Act 2014",
        "https://www.legislation.gov.uk/changes/affected/ukpga/2014/6/data.feed",
    ),
)

UK_PARLIAMENT_BILLS_API = "https://bills-api.parliament.uk/api/v1/Bills"

# Search terms for UK Parliament Bills API (family law / children / parental involvement)
PARLIAMENT_SEARCH_TERMS: tuple[str, ...] = (
    "Children's Wellbeing",
    "Children Act",
    "Parental",
    "Family",
)

# High-signal relevance keywords to filter parliamentary bills to family/children law scope
RELEVANT_BILL_KEYWORDS: tuple[str, ...] = (
    "children act",
    "children and families",
    "children's wellbeing",
    "childrens wellbeing",
    "family court",
    "family law",
    "parental involvement",
    "parental responsibility",
    "parental alienation",
    "child contact",
    "child custody",
    "child welfare",
    "child arrangements",
    "presumption of parental",
    "children (wellbeing",
    "domestic abuse",
    "guardianship",
    "family proceedings",
)


def parse_legislation_changes_feed(
    xml_bytes: bytes,
    *,
    act_slug: str,
    act_title: str,
    since_days: int = 30,
) -> list[LegalCandidate]:
    """Parse a `legislation.gov.uk/changes/affected/.../data.feed` Atom/CLML feed."""
    root = ET.fromstring(xml_bytes)
    candidates: list[LegalCandidate] = []

    for entry in root.findall(f"{{{ATOM_NS}}}entry"):
        entry_id = clean_whitespace(entry.findtext(f"{{{ATOM_NS}}}id") or "")
        entry_title = clean_whitespace(entry.findtext(f"{{{ATOM_NS}}}title") or "")
        updated_raw = entry.findtext(f"{{{ATOM_NS}}}updated") or entry.findtext(f"{{{ATOM_NS}}}published") or ""

        effect = entry.find(f".//{{{UKM_NS}}}Effect")
        effect_id = ""
        effect_type = ""
        affected_prov = ""
        affecting_uri = ""
        affecting_title = ""
        affecting_prov = ""
        in_force_date = ""

        if effect is not None:
            effect_id = (effect.attrib.get("EffectId") or "").strip()
            effect_type = (effect.attrib.get("Type") or "").strip()
            affecting_uri = (effect.attrib.get("AffectingURI") or "").strip()
            affected_elem = effect.find(f"{{{UKM_NS}}}AffectedProvisions")
            affected_prov = (
                clean_whitespace("".join(affected_elem.itertext()))
                if affected_elem is not None
                else ""
            )
            affecting_title = clean_whitespace(
                effect.findtext(f"{{{UKM_NS}}}AffectingTitle") or ""
            )
            affecting_elem = effect.find(f"{{{UKM_NS}}}AffectingProvisions")
            affecting_prov = (
                clean_whitespace("".join(affecting_elem.itertext()))
                if affecting_elem is not None
                else ""
            )
            in_force_elem = effect.find(f".//{{{UKM_NS}}}InForce")
            if in_force_elem is not None:
                in_force_date = (in_force_elem.attrib.get("Date") or "").strip()

        iso_date = parse_iso_date(in_force_date) or parse_iso_date(updated_raw)
        if not iso_date or not is_within_window(iso_date, since_days):
            continue

        primary_url = ""
        for link in entry.findall(f"{{{ATOM_NS}}}link"):
            href = (link.attrib.get("href") or "").strip()
            if href and (link.attrib.get("rel") in (None, "alternate")):
                primary_url = href
                break
        if not primary_url:
            primary_url = affecting_uri or (
                entry_id if entry_id.startswith("http") else f"https://www.legislation.gov.uk/{act_slug}"
            )
        # Normalize http -> https on legislation.gov.uk canonical URLs
        if primary_url.startswith("http://www.legislation.gov.uk/"):
            primary_url = "https://" + primary_url[len("http://") :]

        summary = clean_whitespace(entry.findtext(f"{{{ATOM_NS}}}summary") or "")
        parts = [p for p in [entry_title, f"Effect: {effect_type}" if effect_type else "", f"Affected: {affected_prov}" if affected_prov else "", f"Affecting: {affecting_title} {affecting_prov}".strip() if (affecting_title or affecting_prov) else "", summary] if p]
        excerpt = " | ".join(parts)

        title = entry_title or f"{act_title} — {effect_type or 'legislative change'} ({affected_prov or act_slug})"
        docket_id = effect_id or entry_id.rsplit("/", 1)[-1] or act_slug
        citation = f"{act_slug}" + (f" ({affected_prov})" if affected_prov else "")

        terms = extract_matched_terms(f"{act_title} {title} {excerpt}", fallback_term=act_title)
        if "1(2a)" in f"{affected_prov} {excerpt}".lower() and "s.1(2a)" not in [t.lower() for t in terms]:
            terms.append("s.1(2A)")

        candidates.append(
            build_candidate(
                source_api="uk_leg",
                kind="statute",
                jurisdiction="uk",
                court_or_body="UK Parliament / legislation.gov.uk (The National Archives)",
                title=title,
                official_citation=citation,
                docket_or_app_no=docket_id,
                decision_or_action_date=iso_date,
                primary_url=primary_url,
                primary_excerpt=excerpt,
                matched_terms=terms,
                stable_key=f"ukleg-{act_slug}-{docket_id}",
            )
        )
    return candidates


def parse_uk_parliament_bills(
    payload: dict[str, Any],
    *,
    since_days: int = 30,
) -> list[LegalCandidate]:
    """Parse official UK Parliament Bills API JSON response into LegalCandidates."""
    items = payload.get("items") or []
    candidates: list[LegalCandidate] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        bill_id = item.get("billId")
        short_title = clean_whitespace(str(item.get("shortTitle") or ""))
        if not bill_id or not short_title:
            continue

        lowered_title = short_title.lower().replace("\u2019", "'").replace("\u2018", "'")
        if not any(kw in lowered_title for kw in RELEVANT_BILL_KEYWORDS):
            continue

        last_update = parse_iso_date(str(item.get("lastUpdate") or ""))
        if not last_update or not is_within_window(last_update, since_days):
            continue

        current_house = clean_whitespace(str(item.get("currentHouse") or "Parliament"))
        origin_house = clean_whitespace(str(item.get("originatingHouse") or ""))
        is_act = bool(item.get("isAct"))
        stage = item.get("currentStage") or {}
        stage_desc = clean_whitespace(str(stage.get("description") or ""))
        stage_house = clean_whitespace(str(stage.get("house") or current_house))

        excerpt_parts = [
            f"UK Parliament Bill #{bill_id}: {short_title}.",
            f"Originating House: {origin_house}; Current House: {current_house}.",
        ]
        if stage_desc:
            excerpt_parts.append(f"Current Stage: {stage_desc} ({stage_house}).")
        if is_act:
            excerpt_parts.append("Status: Enacted as Act of Parliament.")
        elif item.get("billWithdrawn"):
            excerpt_parts.append(f"Status: Withdrawn ({item['billWithdrawn']}).")
        elif item.get("isDefeated"):
            excerpt_parts.append("Status: Defeated.")
        else:
            excerpt_parts.append(f"Last updated: {last_update}.")

        excerpt = " ".join(excerpt_parts)
        primary_url = f"https://bills.parliament.uk/bills/{bill_id}"
        matched = extract_matched_terms(short_title, fallback_term="UK children & family legislation")
        for kw in RELEVANT_BILL_KEYWORDS:
            if kw in lowered_title and kw not in [m.lower() for m in matched]:
                matched.append(kw)

        candidates.append(
            build_candidate(
                source_api="uk_leg",
                kind="statute" if is_act else "bill",
                jurisdiction="uk",
                court_or_body=f"UK Parliament ({current_house})",
                title=short_title,
                official_citation=f"UK Parliament Bill {bill_id}",
                docket_or_app_no=f"Bill-{bill_id}",
                decision_or_action_date=last_update,
                primary_url=primary_url,
                primary_excerpt=excerpt,
                matched_terms=matched,
                stable_key=f"uk-parliament-bill-{bill_id}",
            )
        )
    return candidates


class UkLegislationSource(BaseSource):
    """Official UK Legislation (legislation.gov.uk Atom + UK Parliament Bills API) connector."""

    source_id = "uk_leg"
    display_name = "UK Legislation & Parliament Bills"
    requires_api_key = False

    def __init__(self, *, include_parliament_bills: bool = True) -> None:
        self.include_parliament_bills = include_parliament_bills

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
        any_http_200 = False
        last_status: int | None = None

        # 1. Primary: legislation.gov.uk Atom/XML feeds for Children Act 1989 & CFA 2014
        for act_slug, act_title, feed_url in UK_LEGISLATION_FEEDS:
            if len(collected) >= max_items:
                break
            try:
                resp = client.get(
                    feed_url,
                    headers={"Accept": "application/atom+xml, application/xml"},
                )
                last_status = resp.status
                any_http_200 = True
                for cand in parse_legislation_changes_feed(
                    resp.body,
                    act_slug=act_slug,
                    act_title=act_title,
                    since_days=since_days,
                ):
                    if cand.primary_url not in seen_urls:
                        seen_urls.add(cand.primary_url)
                        collected.append(cand)
                        if len(collected) >= max_items:
                            break
            except (RobotsDisallowedError, AntiBotChallengeError) as exc:
                warnings.append(f"legislation.gov.uk ({act_slug}): {exc}")
            except UpstreamUnavailableError as exc:
                last_status = exc.http_status or last_status
                warnings.append(f"legislation.gov.uk ({act_slug}) temporarily unavailable: {exc}")
            except Exception as exc:
                warnings.append(f"legislation.gov.uk ({act_slug}) error: {exc}")

        # 2. Secondary/Complementary: UK Parliament Bills official REST API
        if self.include_parliament_bills and len(collected) < max_items:
            for term in PARLIAMENT_SEARCH_TERMS:
                if len(collected) >= max_items:
                    break
                params = urllib.parse.urlencode(
                    {
                        "SearchTerm": term,
                        "SortOrder": "DateUpdatedDescending",
                        "Take": "20",
                    }
                )
                url = f"{UK_PARLIAMENT_BILLS_API}?{params}"
                try:
                    resp = client.get(url, headers={"Accept": "application/json"}, enforce_robots=False)
                    last_status = resp.status
                    any_http_200 = True
                    for cand in parse_uk_parliament_bills(resp.json(), since_days=since_days):
                        if cand.primary_url not in seen_urls:
                            seen_urls.add(cand.primary_url)
                            collected.append(cand)
                            if len(collected) >= max_items:
                                break
                except UpstreamUnavailableError as exc:
                    warnings.append(f"bills-api.parliament.uk ({term}): {exc}")
                except Exception as exc:
                    warnings.append(f"bills-api.parliament.uk ({term}) error: {exc}")

        if not any_http_200:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                http_status=last_status,
                endpoint_url=UK_LEGISLATION_FEEDS[0][2],
                message="; ".join(warnings) or "UK legislative endpoints unavailable",
                warnings=warnings,
            )

        msg = f"Fetched {len(collected)} UK legislation/bill candidate(s)"
        if warnings:
            msg += f" (with {len(warnings)} upstream warning(s); e.g. legislation.gov.uk maintenance)"
        return SourceRunResult(
            source_id=self.source_id,
            display_name=self.display_name,
            status="ok",
            candidates=collected[:max_items],
            http_status=200,
            endpoint_url=UK_LEGISLATION_FEEDS[0][2],
            message=msg,
            warnings=warnings,
        )
