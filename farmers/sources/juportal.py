"""Belgian JUPORTAL (juportal.be / juportal.just.fgov.be) compliant connector.

Live robots.txt verification on `https://juportal.be/robots.txt` confirms:
    User-agent: *
    Disallow: /
    User-agent: DG_JUSTICE_CRAWLER
    Allow: /

Because JUPORTAL publishes no public REST API and explicitly disallows general
automated crawling, this connector STRICTLY enforces `robots.txt` (never spoofing
`DG_JUSTICE_CRAWLER`). When no operator-supplied local RSS/Atom feed export
(`JUPORTAL_FEED_PATH`) is configured, it verifies `robots.txt` and cleanly returns
`status="robots_disallowed"` with documented compliant workflow instructions.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET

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

JUPORTAL_HOME_URL = "https://juportal.be/"
ECLI_BE_RE = re.compile(r"\bECLI:BE:[A-Z0-9]+:\d{4}:[A-Z0-9._-]+\b", re.IGNORECASE)

BELGIAN_FAMILY_TERMS: tuple[str, ...] = (
    "aliénation parentale",
    "alienation parentale",
    "ouderverstoting",
    "droit aux relations personnelles",
    "omgangsrecht",
    "hébergement",
    "verblijfsregeling",
    "autorité parentale",
    "ouderlijk gezag",
    "enlèvement d'enfant",
    "kinderontvoering",
    "parental alienation",
    "hague",
)


def parse_juportal_rss(xml_bytes: bytes, *, since_days: int = 30) -> list[LegalCandidate]:
    """Parse an operator-supplied JUPORTAL RSS/Atom alert feed into LegalCandidates."""
    root = ET.fromstring(xml_bytes)
    candidates: list[LegalCandidate] = []

    items = root.findall(".//item")
    if not items:
        atom_ns = "{http://www.w3.org/2005/Atom}"
        items = root.findall(f".//{atom_ns}entry")

    for item in items:
        title = clean_whitespace(
            item.findtext("title")
            or item.findtext("{http://www.w3.org/2005/Atom}title")
            or ""
        )
        link = clean_whitespace(
            item.findtext("link")
            or (item.find("{http://www.w3.org/2005/Atom}link").attrib.get("href", "") if item.find("{http://www.w3.org/2005/Atom}link") is not None else "")
        )
        desc = clean_whitespace(
            item.findtext("description")
            or item.findtext("{http://www.w3.org/2005/Atom}summary")
            or ""
        )
        pub_raw = (
            item.findtext("pubDate")
            or item.findtext("{http://www.w3.org/2005/Atom}published")
            or item.findtext("{http://www.w3.org/2005/Atom}updated")
            or ""
        )
        iso_date = parse_iso_date(pub_raw)
        if not title or not link or not iso_date or not is_within_window(iso_date, since_days):
            continue

        combined = f"{title} {desc} {link}"
        ecli_match = ECLI_BE_RE.search(combined)
        if not ecli_match:
            continue
        ecli = ecli_match.group(0).upper()
        parts = ecli.split(":")
        court_code = parts[2] if len(parts) > 2 else "BE"
        docket_id = parts[4] if len(parts) > 4 else ecli

        matched = extract_matched_terms(combined, BELGIAN_FAMILY_TERMS)
        if not matched:
            continue

        candidates.append(
            build_candidate(
                source_api="juportal",
                kind="case_law",
                jurisdiction="be",
                court_or_body=f"Belgian Judiciary — JUPORTAL ({court_code})",
                title=title,
                official_citation=ecli,
                docket_or_app_no=docket_id,
                decision_or_action_date=iso_date,
                primary_url=link,
                primary_excerpt=desc if len(desc) >= 20 else f"{title} ({ecli})",
                matched_terms=matched,
                stable_key=f"juportal-{ecli}",
            )
        )
    return candidates


class JuportalSource(BaseSource):
    """Compliant Belgian JUPORTAL connector (respects robots.txt; supports manual RSS export)."""

    source_id = "juportal"
    display_name = "Belgium JUPORTAL (FPS Justice)"
    requires_api_key = False

    def __init__(self, *, feed_path: str | None = None) -> None:
        self.feed_path = feed_path

    def fetch(
        self,
        *,
        since_days: int = 30,
        max_items: int = 10,
        http_client: PoliteHttpClient | None = None,
    ) -> SourceRunResult:
        configured_path = self.feed_path or os.environ.get("JUPORTAL_FEED_PATH", "").strip()
        if configured_path:
            path = Path(configured_path)
            if not path.exists():
                return SourceRunResult(
                    source_id=self.source_id,
                    display_name=self.display_name,
                    status="error",
                    message=f"Configured JUPORTAL_FEED_PATH does not exist: {path}",
                    endpoint_url=str(path),
                )
            try:
                candidates = parse_juportal_rss(path.read_bytes(), since_days=since_days)[:max_items]
                return SourceRunResult(
                    source_id=self.source_id,
                    display_name=self.display_name,
                    status="ok",
                    candidates=candidates,
                    endpoint_url=str(path),
                    message=f"Parsed {len(candidates)} candidate(s) from operator-supplied JUPORTAL feed",
                )
            except Exception as exc:
                return SourceRunResult(
                    source_id=self.source_id,
                    display_name=self.display_name,
                    status="error",
                    message=f"Failed to parse JUPORTAL feed {path}: {exc}",
                    endpoint_url=str(path),
                )

        # Live compliant robots.txt check — never bypass Disallow: / or spoof DG_JUSTICE_CRAWLER
        client = http_client or PoliteHttpClient()
        try:
            allowed, detail = client.check_robots(JUPORTAL_HOME_URL)
        except UpstreamUnavailableError as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                http_status=exc.http_status,
                endpoint_url=JUPORTAL_HOME_URL,
                message=str(exc),
            )

        if not allowed:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="robots_disallowed",
                http_status=200,
                endpoint_url="https://juportal.be/robots.txt",
                message=(
                    f"Skipped compliantly: {detail}. JUPORTAL exposes no public REST API and restricts "
                    "automated crawling to DG_JUSTICE_CRAWLER. Export a human-configured JUPORTAL RSS alert "
                    "and pass its path via JUPORTAL_FEED_PATH to ingest Belgian ECLI decisions."
                ),
            )

        return SourceRunResult(
            source_id=self.source_id,
            display_name=self.display_name,
            status="robots_disallowed",
            endpoint_url=JUPORTAL_HOME_URL,
            message="JUPORTAL exposes no public JSON/Atom search API; supply JUPORTAL_FEED_PATH from a user-configured RSS alert.",
        )
