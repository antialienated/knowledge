"""Unit tests for all 10 official primary-source connectors and CLI runner."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from farmers.cli import execute_run
from farmers.http_client import (
    AntiBotChallengeError,
    HttpResponse,
    PoliteHttpClient,
    UpstreamUnavailableError,
)
from farmers.sources import ALL_SOURCE_IDS, FREE_SOURCE_IDS, KEYED_SOURCE_IDS, resolve_sources
from farmers.sources.canlii import CanLiiSource, parse_canlii_case_browse
from farmers.sources.courtlistener import CourtListenerSource, parse_courtlistener_v4
from farmers.sources.eurlex import parse_eurlex_sparql
from farmers.sources.fcfcoa import FcfcoaSource, parse_fcfcoa_rss
from farmers.sources.hudoc import parse_hudoc_results
from farmers.sources.juportal import JuportalSource, parse_juportal_rss
from farmers.sources.legiscan import LegiScanSource, parse_legiscan_search
from farmers.sources.openstates import OpenStatesSource, parse_openstates_v3
from farmers.sources.uk_legislation import (
    UkLegislationSource,
    parse_legislation_changes_feed,
    parse_uk_parliament_bills,
)
from farmers.sources.uk_tna import parse_uk_tna_atom
from farmers.validator import validate_candidate


class FakeHttpClient(PoliteHttpClient):
    """Deterministic fake HTTP client for offline unit testing."""

    def __init__(self, responses: dict[str, HttpResponse | Exception], robots: dict[str, tuple[bool, str]] | None = None) -> None:
        super().__init__(min_delay_seconds=0.0, max_retries=0)
        self._responses = responses
        self._robots = robots or {}

    def check_robots(self, url: str) -> tuple[bool, str]:
        for prefix, res in self._robots.items():
            if url.startswith(prefix):
                return res
        return True, "allowed"

    def get(self, url: str, *, headers=None, timeout=None, enforce_robots=True) -> HttpResponse:  # type: ignore[override]
        for prefix, val in self._responses.items():
            if prefix in url:
                if isinstance(val, Exception):
                    raise val
                return val
        raise AssertionError(f"Unexpected URL in FakeHttpClient: {url}")


class TestZeroKeyParsers(unittest.TestCase):
    def test_uk_tna_atom_and_akn_excerpt(self) -> None:
        atom_xml = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:tna="https://caselaw.nationalarchives.gov.uk">
  <entry>
    <title>QR v ST</title>
    <link href="https://caselaw.nationalarchives.gov.uk/ewfc/b/2026/300" rel="alternate"/>
    <link href="https://caselaw.nationalarchives.gov.uk/ewfc/b/2026/300/data.xml" rel="alternate" type="application/akn+xml"/>
    <published>2026-12-20T00:00:00+00:00</published>
    <author><name>Family Court (District and circuit judges)</name></author>
    <tna:identifier slug="ewfc/b/2026/300" type="ukncn">[2026] EWFC 300 (B)</tna:identifier>
    <tna:identifier slug="tna.2vsdzhq4" type="fclid">2vsdzhq4</tna:identifier>
    <tna:uri>d-3c6a28f9-6a03-4a1c-8423-a187dc8ae79c</tna:uri>
  </entry>
</feed>"""
        akn_xml = b"""<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0">
  <judgment><judgmentBody>
    <paragraph><content><p>The Family Court applied the Family Justice Council guidance on alienating behaviour and found the three-stage test satisfied.</p></content></paragraph>
  </judgmentBody></judgment>
</akomaNtoso>"""
        client = FakeHttpClient(
            {
                "/ewfc/b/2026/300/data.xml": HttpResponse(
                    status=200,
                    url="https://caselaw.nationalarchives.gov.uk/ewfc/b/2026/300/data.xml",
                    headers={"content-type": "application/xml"},
                    body=akn_xml,
                )
            }
        )
        cands = parse_uk_tna_atom(
            atom_xml,
            matched_query_term="alienating behaviour",
            since_days=0,
            http_client=client,
            fetch_akn_excerpt=True,
        )
        self.assertEqual(len(cands), 1)
        c = cands[0]
        self.assertEqual(c.official_citation, "[2026] EWFC 300 (B)")
        self.assertEqual(c.decision_or_action_date, "2026-12-20")
        self.assertIn("Family Justice Council guidance on alienating behaviour", c.primary_excerpt)
        self.assertTrue(validate_candidate(c).valid)

    def test_uk_legislation_changes_feed_and_parliament_fallback(self) -> None:
        changes_xml = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata">
  <entry>
    <id>http://www.legislation.gov.uk/changes/affected/ukpga/1989/41/affecting/ukpga/2026/12/key-abc123</id>
    <title>Children Act 1989 s. 1(2A) repealed</title>
    <updated>2026-12-18T10:00:00Z</updated>
    <link rel="alternate" href="https://www.legislation.gov.uk/ukpga/2026/12/section/4"/>
    <content type="text/xml">
      <ukm:Effect EffectId="key-abc123" Type="repeal" AffectingURI="http://www.legislation.gov.uk/id/ukpga/2026/12">
        <ukm:AffectedProvisions>s. 1(2A)</ukm:AffectedProvisions>
        <ukm:AffectingTitle>Children's Wellbeing and Schools Act 2026</ukm:AffectingTitle>
        <ukm:AffectingProvisions>s. 4</ukm:AffectingProvisions>
        <ukm:InForceDates><ukm:InForce Date="2026-12-18" Qualification="wholly in force"/></ukm:InForceDates>
      </ukm:Effect>
    </content>
  </entry>
</feed>"""
        cands = parse_legislation_changes_feed(
            changes_xml,
            act_slug="ukpga/1989/41",
            act_title="Children Act 1989",
            since_days=0,
        )
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].kind, "statute")
        self.assertIn("s.1(2A)", cands[0].matched_terms)
        self.assertTrue(validate_candidate(cands[0]).valid)

        # UK Parliament Bills JSON parser
        bills_json = {
            "items": [
                {
                    "billId": 4256,
                    "shortTitle": "Children's Wellbeing and Schools Bill",
                    "currentHouse": "Lords",
                    "originatingHouse": "Commons",
                    "lastUpdate": "2026-12-22T12:00:00Z",
                    "isAct": False,
                    "currentStage": {"description": "Report stage", "house": "Lords"},
                },
                {
                    "billId": 9999,
                    "shortTitle": "Unrelated Road Tolls Bill",
                    "currentHouse": "Commons",
                    "originatingHouse": "Commons",
                    "lastUpdate": "2026-12-22T12:00:00Z",
                    "isAct": False,
                },
            ]
        }
        bill_cands = parse_uk_parliament_bills(bills_json, since_days=0)
        self.assertEqual(len(bill_cands), 1)
        self.assertEqual(bill_cands[0].kind, "bill")
        self.assertEqual(bill_cands[0].primary_url, "https://bills.parliament.uk/bills/4256")
        self.assertTrue(validate_candidate(bill_cands[0]).valid)

        # Verify graceful fallback when legislation.gov.uk returns 503 while Parliament API is 200
        client = FakeHttpClient(
            {
                "legislation.gov.uk": UpstreamUnavailableError("HTTP 503 maintenance", http_status=503),
                "bills-api.parliament.uk": HttpResponse(
                    status=200,
                    url="https://bills-api.parliament.uk/api/v1/Bills",
                    headers={"content-type": "application/json"},
                    body=json.dumps(bills_json).encode("utf-8"),
                ),
            }
        )
        res = UkLegislationSource().fetch(since_days=0, max_items=5, http_client=client)
        self.assertEqual(res.status, "ok")
        self.assertEqual(len(res.candidates), 1)
        self.assertGreaterEqual(len(res.warnings), 1)

    def test_hudoc_parser(self) -> None:
        payload = {
            "resultcount": 1,
            "results": [
                {
                    "columns": {
                        "itemid": "001-254053",
                        "docname": "CASE OF BEVAN AND OTHERS v. THE CZECH REPUBLIC",
                        "appno": "27137/23",
                        "kpdate": "2026-12-17T00:00:00",
                        "respondent": "CZE",
                        "ecli": "ECLI:CE:ECHR:2026:1217JUD002713723",
                        "conclusion": "Violation of Article 8 - Right to respect for private and family life",
                        "doctypebranch": "CHAMBER",
                        "article": "8;8-1;41",
                    }
                }
            ],
        }
        cands = parse_hudoc_results(payload, since_days=0)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].primary_url, "https://hudoc.echr.coe.int/eng?i=001-254053")
        self.assertEqual(cands[0].docket_or_app_no, "27137/23")
        self.assertTrue(validate_candidate(cands[0]).valid)

    def test_eurlex_sparql_parser(self) -> None:
        payload = {
            "results": {
                "bindings": [
                    {
                        "celex": {"type": "literal", "value": "62025CJ0190"},
                        "ecli": {"type": "literal", "value": "ECLI:EU:C:2026:801"},
                        "date": {"type": "literal", "value": "2026-12-10"},
                        "citedCelex": {"type": "literal", "value": "32019R1111"},
                        "title": {
                            "type": "literal",
                            "value": "Case C-190/25: Judgment of the Court on parental responsibility under Regulation (EU) 2019/1111",
                        },
                    }
                ]
            }
        }
        cands = parse_eurlex_sparql(payload, since_days=0)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].docket_or_app_no, "C-190/25")
        self.assertEqual(
            cands[0].primary_url,
            "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62025CJ0190",
        )
        self.assertTrue(validate_candidate(cands[0]).valid)

    def test_juportal_robots_compliance_and_local_rss(self) -> None:
        # Must refuse when robots.txt disallows
        client = FakeHttpClient({}, robots={"https://juportal.be/": (False, "disallowed by robots.txt")})
        with mock.patch.dict(os.environ, {"JUPORTAL_FEED_PATH": ""}, clear=False):
            res = JuportalSource().fetch(since_days=0, max_items=5, http_client=client)
        self.assertEqual(res.status, "robots_disallowed")
        self.assertEqual(res.candidates, [])

        # Local authorized RSS feed parsing
        rss = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><item>
  <title>Cour de cassation - ECLI:BE:CASS:2026:ARR.20261215.1F.2</title>
  <link>https://juportal.just.fgov.be/content/ECLI:BE:CASS:2026:ARR.20261215.1F.2</link>
  <pubDate>Tue, 15 Dec 2026 00:00:00 GMT</pubDate>
  <description>Droit aux relations personnelles et aliénation parentale dans le cadre de l'hébergement.</description>
</item></channel></rss>""".encode("utf-8")
        cands = parse_juportal_rss(rss, since_days=0)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].official_citation, "ECLI:BE:CASS:2026:ARR.20261215.1F.2")
        self.assertTrue(validate_candidate(cands[0]).valid)

    def test_fcfcoa_rss_parser_and_antibot_refusal(self) -> None:
        rss = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
  <item>
    <title>Smith &amp; Jones [2026] FedCFamC1F 412</title>
    <link>https://www.judgments.fedcourt.gov.au/judgments/Judgments/fcfcoa/2026/2026fedcfamc1f412</link>
    <pubDate>Mon, 21 Dec 2026 02:00:00 GMT</pubDate>
    <description>FAMILY LAW - parenting orders - parental alienation allegations and best interests of the child.</description>
  </item>
  <item>
    <title>Corp Ltd [2026] FCA 2070</title>
    <link>https://www.judgments.fedcourt.gov.au/judgments/Judgments/fca/single/2026/2026fca2070</link>
    <pubDate>Mon, 21 Dec 2026 02:00:00 GMT</pubDate>
    <description>CORPORATIONS - scheme of arrangement.</description>
  </item>
</channel></rss>"""
        cands = parse_fcfcoa_rss(rss, since_days=0)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].official_citation, "[2026] FedCFamC1F 412")
        self.assertTrue(validate_candidate(cands[0]).valid)

        # Anti-bot gate must never be bypassed
        client = FakeHttpClient({"judgments.fedcourt.gov.au": AntiBotChallengeError("Cloudflare challenge")})
        with mock.patch.dict(os.environ, {"FCFCOA_FEED_PATH": ""}, clear=False):
            res = FcfcoaSource().fetch(since_days=0, max_items=5, http_client=client)
        self.assertEqual(res.status, "robots_disallowed")


class TestKeyGatedSources(unittest.TestCase):
    def test_all_keyed_sources_skip_gracefully_when_env_unset(self) -> None:
        env_clear = {
            "COURTLISTENER_API_TOKEN": "",
            "LEGISCAN_API_KEY": "",
            "OPENSTATES_API_KEY": "",
            "CANLII_API_KEY": "",
        }
        with mock.patch.dict(os.environ, env_clear, clear=False):
            for sid in KEYED_SOURCE_IDS:
                src = resolve_sources(sid)[0]
                res = src.fetch(since_days=30, max_items=5)
                self.assertEqual(res.status, "missing_api_key", msg=f"{sid} did not skip cleanly")
                self.assertEqual(res.candidates, [])

    def test_courtlistener_v4_mocked(self) -> None:
        fixture = {
            "results": [
                {
                    "cluster_id": 987654,
                    "caseName": "In re Marriage of Doe",
                    "dateFiled": "2026-12-15",
                    "citation": ["2026 COA 142"],
                    "docketNumber": "25CA1099",
                    "court": "Colorado Court of Appeals",
                    "absolute_url": "/opinion/987654/in-re-marriage-of-doe/",
                    "opinions": [
                        {
                            "snippet": "The trial court considered <em>parental alienation</em> and gatekeeping under the UCCJEA."
                        }
                    ],
                }
            ]
        }
        cands = parse_courtlistener_v4(fixture, matched_query_term="parental alienation", since_days=0)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].primary_url, "https://www.courtlistener.com/opinion/987654/in-re-marriage-of-doe/")
        self.assertNotIn("<em>", cands[0].primary_excerpt)
        self.assertTrue(validate_candidate(cands[0]).valid)

        client = FakeHttpClient(
            {
                "courtlistener.com/api/rest/v4/search/": HttpResponse(
                    status=200,
                    url="https://www.courtlistener.com/api/rest/v4/search/",
                    headers={"content-type": "application/json"},
                    body=json.dumps(fixture).encode("utf-8"),
                )
            }
        )
        with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": "test-secret-token"}, clear=False):
            res = CourtListenerSource().fetch(since_days=0, max_items=5, http_client=client)
        self.assertEqual(res.status, "ok")
        self.assertEqual(len(res.candidates), 1)

    def test_legiscan_mocked_and_secret_not_leaked(self) -> None:
        fixture = {
            "status": "OK",
            "searchresult": {
                "summary": {"count": 1},
                "0": {
                    "bill_id": 1928374,
                    "state": "PA",
                    "bill_number": "SB 55",
                    "title": "Kayden's Law Custody and Reunification Therapy Standards Act",
                    "last_action": "Referred to Judiciary Committee",
                    "last_action_date": "2026-12-19",
                    "state_link": "https://www.legis.state.pa.us/cfdocs/billinfo/billinfo.cfm?syear=2025&body=S&type=B&bn=55",
                },
            },
        }
        cands = parse_legiscan_search(fixture, matched_query_term="Kayden's Law", since_days=0)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].jurisdiction, "us-pa")
        self.assertEqual(cands[0].kind, "bill")
        self.assertTrue(validate_candidate(cands[0]).valid)

        # Verify API key is never leaked in warnings on failure
        client = FakeHttpClient({"api.legiscan.com": UpstreamUnavailableError("HTTP 503", http_status=503)})
        with mock.patch.dict(os.environ, {"LEGISCAN_API_KEY": "SUPER_SECRET_LEGI_KEY"}, clear=False):
            res = LegiScanSource().fetch(since_days=0, max_items=5, http_client=client)
        self.assertNotIn("SUPER_SECRET_LEGI_KEY", res.message)
        self.assertNotIn("SUPER_SECRET_LEGI_KEY", res.endpoint_url)

    def test_openstates_v3_mocked(self) -> None:
        fixture = {
            "results": [
                {
                    "id": "ocd-bill/12345-67890",
                    "identifier": "HB 1042",
                    "session": "2026A",
                    "title": "Shared Parenting Presumption and Make-Up Parenting Time Enforcement Act",
                    "latest_action_date": "2026-12-16",
                    "latest_action_description": "Passed House Family Law Subcommittee",
                    "jurisdiction": {"id": "ocd-jurisdiction/country:us/state:fl/government", "name": "Florida"},
                    "sources": [{"url": "https://www.flsenate.gov/Session/Bill/2026/1042"}],
                    "openstates_url": "https://openstates.org/fl/bills/2026A/HB1042/",
                }
            ]
        }
        cands = parse_openstates_v3(fixture, matched_query_term="shared parenting", since_days=0)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].jurisdiction, "us-fl")
        self.assertEqual(cands[0].primary_url, "https://www.flsenate.gov/Session/Bill/2026/1042")
        self.assertTrue(validate_candidate(cands[0]).valid)

        client = FakeHttpClient(
            {
                "v3.openstates.org/bills": HttpResponse(
                    status=200,
                    url="https://v3.openstates.org/bills",
                    headers={"content-type": "application/json"},
                    body=json.dumps(fixture).encode("utf-8"),
                )
            }
        )
        with mock.patch.dict(os.environ, {"OPENSTATES_API_KEY": "test-openstates-key"}, clear=False):
            res = OpenStatesSource().fetch(since_days=0, max_items=5, http_client=client)
        self.assertEqual(res.status, "ok")
        self.assertEqual(len(res.candidates), 1)

    def test_canlii_v1_mocked_and_secret_not_leaked(self) -> None:
        fixture = {
            "cases": [
                {
                    "caseId": {"en": "2026onca812"},
                    "title": "A.M. v. C.H.",
                    "citation": "2026 ONCA 812",
                    "docketNumber": "COA-25-CV-0411",
                    "decisionDate": "2026-12-14",
                    "keywords": "Family law — Parenting time — Parental alienation — Best interests of the child",
                    "url": "https://www.canlii.org/en/on/onca/doc/2026/2026onca812/2026onca812.html",
                }
            ]
        }
        cands = parse_canlii_case_browse(
            fixture,
            database_id="onca",
            court_name="Court of Appeal for Ontario",
            since_days=0,
        )
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].jurisdiction, "ca")
        self.assertEqual(cands[0].official_citation, "2026 ONCA 812")
        self.assertTrue(validate_candidate(cands[0]).valid)

        client = FakeHttpClient({"api.canlii.org": UpstreamUnavailableError("HTTP 503", http_status=503)})
        with mock.patch.dict(os.environ, {"CANLII_API_KEY": "SUPER_SECRET_CANLII"}, clear=False):
            res = CanLiiSource().fetch(since_days=0, max_items=5, http_client=client)
        self.assertNotIn("SUPER_SECRET_CANLII", res.message)
        self.assertNotIn("SUPER_SECRET_CANLII", res.endpoint_url)


class TestCliOrchestration(unittest.TestCase):
    def test_resolve_sources_presets(self) -> None:
        self.assertEqual([s.source_id for s in resolve_sources("all")], list(ALL_SOURCE_IDS))
        self.assertEqual([s.source_id for s in resolve_sources("free")], list(FREE_SOURCE_IDS))
        self.assertEqual([s.source_id for s in resolve_sources("keyed")], list(KEYED_SOURCE_IDS))
        self.assertEqual([s.source_id for s in resolve_sources("hudoc,uk_tna")], ["hudoc", "uk_tna"])
        with self.assertRaises(ValueError):
            resolve_sources("bailii")

    def test_execute_run_dry_run_and_write_modes(self) -> None:
        fixture = {
            "resultcount": 1,
            "results": [
                {
                    "columns": {
                        "itemid": "001-254053",
                        "docname": "CASE OF BEVAN AND OTHERS v. THE CZECH REPUBLIC",
                        "appno": "27137/23",
                        "kpdate": "2026-12-17T00:00:00",
                        "respondent": "CZE",
                        "ecli": "ECLI:CE:ECHR:2026:1217JUD002713723",
                        "conclusion": "Violation of Article 8 - Right to respect for private and family life",
                        "doctypebranch": "CHAMBER",
                        "article": "8;8-1;41",
                    }
                }
            ],
        }
        client = FakeHttpClient(
            {
                "hudoc.echr.coe.int/app/query/results": HttpResponse(
                    status=200,
                    url="https://hudoc.echr.coe.int/app/query/results",
                    headers={"content-type": "application/json"},
                    body=json.dumps(fixture).encode("utf-8"),
                )
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            qdir = root / "review-queue"
            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": ""}, clear=False):
                sources = resolve_sources("hudoc,courtlistener")
                dry_report = execute_run(
                    sources=sources,
                    repo_root=root,
                    queue_dir=qdir,
                    since_days=0,
                    max_per_source=5,
                    dry_run=True,
                    http_client=client,
                )
                self.assertEqual(len(dry_report.accepted_candidates), 1)
                self.assertEqual(len(dry_report.queued_artifacts), 0)
                self.assertFalse(qdir.exists())

                write_report = execute_run(
                    sources=sources,
                    repo_root=root,
                    queue_dir=qdir,
                    since_days=0,
                    max_per_source=5,
                    dry_run=False,
                    http_client=client,
                )
                self.assertEqual(len(write_report.queued_artifacts), 1)
                self.assertTrue((qdir / "PR_SUMMARY.md").exists())
                self.assertTrue((qdir / "seen-index.json").exists())

                # Second run deduplicates cleanly via seen-index.json
                second_report = execute_run(
                    sources=sources,
                    repo_root=root,
                    queue_dir=qdir,
                    since_days=0,
                    max_per_source=5,
                    dry_run=False,
                    http_client=client,
                )
                self.assertEqual(len(second_report.accepted_candidates), 0)
                self.assertEqual(len(second_report.duplicates), 1)


if __name__ == "__main__":
    unittest.main()
