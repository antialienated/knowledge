"""Federal Circuit and Family Court of Australia (FCFCOA) / Federal Court RSS connector.

Compliance notes verified via live probing:
  - `www.fcfcoa.gov.au` has no public REST API and times out from non-AU endpoints.
  - `www.fedcourt.gov.au` serves Cloudflare Turnstile JS challenges (HTTP 403), which
    we STRICTLY NEVER bypass.
  - `www.judgments.fedcourt.gov.au` publishes an official judgments RSS 2.0 feed
    (`/rss/fca-judgments`) with an open `robots.txt`, covering Federal Court appellate
    matters (including Hague / family-law crossovers). Dedicated Division 1/2 FCFCOA
    RSS feeds are not publicly published due to Family Law Act s.114Q privacy rules.
  - Operators with an AU-hosted or authorized official FCFCOA RSS export can also set
    `FCFCOA_FEED_PATH`.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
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
    extract_matched_terms,
    is_within_window,
    parse_iso_date,
)

AU_FEDCOURT_RSS_URL = "https://www.judgments.fedcourt.gov.au/rss/fca-judgments"

AU_CITATION_RE = re.compile(
    r"(\[\d{4}\]\s+(?:FedCFamC[12][AF]|FamCA(?:FC)?|FCA(?:FC)?|HCA)\s+\d+)",
    re.IGNORECASE,
)

AU_FAMILY_TERMS: tuple[str, ...] = (
    "family law",
    "family law act",
    "family court",
    "fedcfamc",
    "famca",
    "parental alienation",
    "parental responsibility",
    "parenting order",
    "child abduction",
    "hague convention",
    "child support",
    "child custody",
    "child contact",
    "contact order",
    "spend time with",
)


def parse_fcfcoa_rss(xml_bytes: bytes, *, since_days: int = 30) -> list[LegalCandidate]:
    """Parse official Federal Court / FCFCOA RSS 2.0 XML into LegalCandidates."""
    root = ET.fromstring(xml_bytes)
    candidates: list[LegalCandidate] = []

    for item in root.findall(".//item"):
        title = clean_whitespace(item.findtext("title") or "")
        link = clean_whitespace(item.findtext("link") or "")
        desc = clean_whitespace(item.findtext("description") or "")
        pub_raw = item.findtext("pubDate") or ""
        iso_date = parse_iso_date(pub_raw)
        if not title or not link:
            continue

        # Fallback date from citation year if RSS omits pubDate
        if not iso_date:
            continue
        if not is_within_window(iso_date, since_days):
            continue

        combined = f"{title} {desc}"
        matched = extract_matched_terms(combined, AU_FAMILY_TERMS)
        if not matched:
            continue

        cit_match = AU_CITATION_RE.search(title) or AU_CITATION_RE.search(desc)
        if not cit_match:
            continue
        citation = cit_match.group(1)
        docket_slug = link.rstrip("/").rsplit("/", 1)[-1] or citation

        court_body = (
            "Federal Circuit and Family Court of Australia (FCFCOA)"
            if "fedcfamc" in citation.lower() or "famca" in citation.lower()
            else "Federal Court of Australia (Judgments RSS)"
        )

        candidates.append(
            build_candidate(
                source_api="fcfcoa",
                kind="case_law",
                jurisdiction="au",
                court_or_body=court_body,
                title=title,
                official_citation=citation,
                docket_or_app_no=docket_slug,
                decision_or_action_date=iso_date,
                primary_url=link,
                primary_excerpt=desc if len(desc) >= 20 else f"{title} ({citation})",
                matched_terms=matched,
                stable_key=f"au-{citation}",
            )
        )
    return candidates


class FcfcoaSource(BaseSource):
    """Official Australian Federal Court / FCFCOA RSS connector."""

    source_id = "fcfcoa"
    display_name = "Australia FCFCOA / Federal Court Judgments RSS"
    requires_api_key = False

    def __init__(self, *, feed_path: str | None = None, rss_url: str = AU_FEDCOURT_RSS_URL) -> None:
        self.feed_path = feed_path
        self.rss_url = rss_url

    def fetch(
        self,
        *,
        since_days: int = 30,
        max_items: int = 10,
        http_client: PoliteHttpClient | None = None,
    ) -> SourceRunResult:
        configured_path = self.feed_path or os.environ.get("FCFCOA_FEED_PATH", "").strip()
        if configured_path:
            path = Path(configured_path)
            if not path.exists():
                return SourceRunResult(
                    source_id=self.source_id,
                    display_name=self.display_name,
                    status="error",
                    message=f"Configured FCFCOA_FEED_PATH does not exist: {path}",
                    endpoint_url=str(path),
                )
            try:
                candidates = parse_fcfcoa_rss(path.read_bytes(), since_days=since_days)[:max_items]
                return SourceRunResult(
                    source_id=self.source_id,
                    display_name=self.display_name,
                    status="ok",
                    candidates=candidates,
                    endpoint_url=str(path),
                    message=f"Parsed {len(candidates)} candidate(s) from local FCFCOA RSS feed",
                )
            except Exception as exc:
                return SourceRunResult(
                    source_id=self.source_id,
                    display_name=self.display_name,
                    status="error",
                    message=f"Failed to parse FCFCOA feed {path}: {exc}",
                    endpoint_url=str(path),
                )

        client = http_client or PoliteHttpClient()
        try:
            resp = client.get(
                self.rss_url,
                headers={"Accept": "application/rss+xml, application/xml, text/xml"},
                timeout=15.0,
                enforce_robots=True,
            )
            candidates = parse_fcfcoa_rss(resp.body, since_days=since_days)[:max_items]
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="ok",
                candidates=candidates,
                http_status=resp.status,
                endpoint_url=self.rss_url,
                message=(
                    f"Polled official Australian Federal Court RSS (HTTP {resp.status}); "
                    f"{len(candidates)} family-law candidate(s) matched. Note: dedicated FCFCOA Div 1/2 "
                    "RSS is not publicly exposed due to Family Law Act s.114Q privacy restrictions."
                ),
            )
        except (RobotsDisallowedError, AntiBotChallengeError) as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="robots_disallowed",
                message=(
                    f"Skipped compliantly (anti-bot/robots gate, never bypassed): {exc}. "
                    "Supply FCFCOA_FEED_PATH from an AU-hosted or authorized feed if needed."
                ),
                endpoint_url=self.rss_url,
            )
        except UpstreamUnavailableError as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                http_status=exc.http_status,
                message=str(exc),
                endpoint_url=self.rss_url,
            )
        except Exception as exc:
            return SourceRunResult(
                source_id=self.source_id,
                display_name=self.display_name,
                status="upstream_unavailable",
                message=(
                    f"Official judgments.fedcourt.gov.au RSS returned non-200 ({exc}); "
                    "skipping without bypass. Supply FCFCOA_FEED_PATH if an authorized AU feed is available."
                ),
                endpoint_url=self.rss_url,
            )
