"""Comprehensive unit tests for HelmBundleSource, legal guardrails, and cluster_id dedup."""

from __future__ import annotations

import bz2
import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from farmers.cli import execute_run
from farmers.dedup import RepoDeduplicator, extract_courtlistener_cluster_ids
from farmers.http_client import (
    AntiBotChallengeError,
    HttpResponse,
    PoliteHttpClient,
    RobotsDisallowedError,
    UpstreamUnavailableError,
)
from farmers.sources import ALL_SOURCE_IDS, resolve_sources
from farmers.sources.base import build_candidate
from farmers.sources.helm_bundle import (
    HelmBundleSource,
    JudgeAnalyticsForbiddenError,
    assert_not_judge_path,
    extract_verbatim_excerpt,
    hydrate_from_bulk_opinions_csv,
    is_allowed_tx_court_url,
    match_domain_terms,
    validate_cases_csv_headers,
    validate_manifest_compliance,
)
from farmers.validator import validate_candidate


class RecordingFakeHttpClient(PoliteHttpClient):
    """Offline fake HTTP client that records all requests and enforces robots/auth checks."""

    def __init__(
        self,
        responses: dict[str, HttpResponse | Exception],
        *,
        robots_disallow_prefixes: tuple[str, ...] = (),
    ) -> None:
        super().__init__(min_delay_seconds=0.0, max_retries=0)
        self._responses = responses
        self._robots_disallow_prefixes = robots_disallow_prefixes
        self.calls: list[tuple[str, dict[str, str], bool]] = []

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        enforce_robots: bool = True,
    ) -> HttpResponse:
        self.calls.append((url, dict(headers or {}), enforce_robots))
        if enforce_robots:
            for prefix in self._robots_disallow_prefixes:
                if prefix in url:
                    raise RobotsDisallowedError(f"disallowed by robots.txt for {url}")
        for key, val in self._responses.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        raise AssertionError(f"Unexpected URL requested: {url}")


def _make_cases_csv(rows: list[dict[str, str]], fieldnames: list[str] | None = None) -> bytes:
    buf = io.StringIO()
    if fieldnames is not None:
        cols = fieldnames
    else:
        cols = list(dict.fromkeys(k for row in rows for k in row.keys()))
    writer = csv.DictWriter(buf, fieldnames=cols)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class TestHelmBundleConfigAndManifest(unittest.TestCase):
    def test_registered_in_all_and_skips_gracefully_when_unconfigured(self) -> None:
        self.assertIn("helm_bundle", ALL_SOURCE_IDS)
        resolved = resolve_sources("helm_bundle")
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0].source_id, "helm_bundle")

        with mock.patch.dict(
            os.environ,
            {
                "HELM_BUNDLE_DIR": "",
                "HELM_BUNDLE_URL": "",
                "COURTLISTENER_BULK_OPINIONS_PATH": "",
                "COURTLISTENER_API_TOKEN": "",
            },
            clear=False,
        ):
            res = resolved[0].fetch(since_days=30, max_items=5)
        self.assertEqual(res.status, "missing_config")
        self.assertEqual(res.candidates, [])

    def test_manifest_sha256_verification_passes_and_rejects_mismatch(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "101010",
                    "case_name": "In re A.B.",
                    "citation": "680 S.W.3d 100",
                    "date_filed": "2026-12-15",
                    "docket_number": "05-25-00101-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/101010/in-re-a-b/",
                }
            ]
        )
        opinion_text = (
            "The trial court found clear evidence of parental alienation and deliberate "
            "interference with possessory right under Texas Family Code section 153.134."
        )

        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "opinions").mkdir()
            (bdir / "opinions" / "101010.txt").write_text(opinion_text, encoding="utf-8")

            # Valid SHA-256 passes
            manifest = {
                "jurisdiction": "us-texas",
                "files": {"cases": {"path": "cases.csv", "sha256": _sha256_hex(cases_bytes)}},
                "excluded_files": ["judges.csv"],
            }
            (bdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": ""}, clear=False):
                res = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)
            self.assertEqual(res.status, "ok")
            self.assertEqual(len(res.candidates), 1)
            self.assertEqual(res.candidates[0].jurisdiction, "us-texas")
            self.assertEqual(res.candidates[0].court_or_body, "Court of Appeals of Texas")
            self.assertTrue(validate_candidate(res.candidates[0]).valid)

            # Tampered SHA-256 fails cleanly
            bad_manifest = {
                "jurisdiction": "us-texas",
                "files": {"cases": {"path": "cases.csv", "sha256": "0" * 64}},
                "excluded_files": ["judges.csv"],
            }
            (bdir / "manifest.json").write_text(json.dumps(bad_manifest), encoding="utf-8")
            res_bad = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)
            self.assertEqual(res_bad.status, "error")
            self.assertEqual(res_bad.candidates, [])
            self.assertIn("checksum mismatch", res_bad.message.lower())

    def test_http_bundle_url_loading_and_window_filtering(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "202020",
                    "case_name": "In re Recent Custody Matter",
                    "citation": "",
                    "date_filed": "2026-12-20",
                    "docket_number": "01-26-00012-CV",
                    "court_id": "tex",
                    "absolute_url": "/opinion/202020/in-re-recent-custody-matter/",
                    "official_court_url": "https://search.txcourts.gov/Case.aspx?cn=26-0012",
                },
                {
                    "cluster_id": "202021",
                    "case_name": "In re Old Custody Matter",
                    "citation": "500 S.W.3d 12",
                    "date_filed": "2020-01-10",
                    "docket_number": "01-19-00055-CV",
                    "court_id": "tex",
                    "absolute_url": "/opinion/202021/in-re-old-custody-matter/",
                    "official_court_url": "https://search.txcourts.gov/Case.aspx?cn=19-0055",
                },
            ]
        )
        manifest = {
            "jurisdiction": "us-texas",
            "files": {"cases.csv": _sha256_hex(cases_bytes)},
            "excluded_files": ["judges.csv"],
        }
        tx_html = (
            b"<html><body><p>Applying the Holley best-interest factors and Tex. Fam. Code 156.101, "
            b"the Supreme Court of Texas addressed gatekeeping and denial of possession.</p></body></html>"
        )
        client = RecordingFakeHttpClient(
            {
                "bundle.example.org/manifest.json": HttpResponse(
                    status=200,
                    url="https://bundle.example.org/manifest.json",
                    headers={"content-type": "application/json"},
                    body=json.dumps(manifest).encode("utf-8"),
                ),
                "bundle.example.org/cases.csv": HttpResponse(
                    status=200,
                    url="https://bundle.example.org/cases.csv",
                    headers={"content-type": "text/csv"},
                    body=cases_bytes,
                ),
                "search.txcourts.gov/Case.aspx?cn=26-0012": HttpResponse(
                    status=200,
                    url="https://search.txcourts.gov/Case.aspx?cn=26-0012",
                    headers={"content-type": "text/html; charset=utf-8"},
                    body=tx_html,
                ),
            }
        )
        with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": ""}, clear=False):
            res = HelmBundleSource(bundle_url="https://bundle.example.org").fetch(
                since_days=30,
                max_items=5,
                http_client=client,
            )
        self.assertEqual(res.status, "ok")
        self.assertEqual(len(res.candidates), 1)
        c = res.candidates[0]
        self.assertEqual(c.official_citation, "CourtListener Cluster 202020")
        self.assertEqual(c.court_or_body, "Supreme Court of Texas")
        self.assertIn("gatekeeping", c.matched_terms)
        self.assertTrue(validate_candidate(c).valid)


class TestJudgeAnalyticsHardGuardrail(unittest.TestCase):
    def test_direct_guards_cite_coj_l111_13_and_refuse_judge_files_and_columns(self) -> None:
        for bad_name in ("judges.csv", "exports/judge_analytics.json", "magistrates.csv", "judge_graph.parquet"):
            with self.assertRaises(JudgeAnalyticsForbiddenError) as ctx:
                assert_not_judge_path(bad_name)
            self.assertIn("COJ Art. L. 111-13", str(ctx.exception))

        with self.assertRaises(JudgeAnalyticsForbiddenError) as ctx_col:
            validate_cases_csv_headers(["cluster_id", "case_name", "judge_name", "date_filed"])
        self.assertIn("COJ Art. L. 111-13", str(ctx_col.exception))

        with self.assertRaises(JudgeAnalyticsForbiddenError):
            validate_manifest_compliance(
                {
                    "files": {
                        "cases": {"path": "cases.csv"},
                        "judges": {"path": "judges.csv"},
                    }
                }
            )

    def test_fetch_hard_blocks_manifest_with_judges_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            manifest = {
                "files": [
                    {"name": "cases", "path": "cases.csv"},
                    {"name": "judges", "path": "judges.csv"},
                ]
            }
            (bdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (bdir / "cases.csv").write_text("cluster_id,case_name,date_filed\n", encoding="utf-8")
            (bdir / "judges.csv").write_text("judge_id,name\n1,Hon. Example\n", encoding="utf-8")

            res = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)
            self.assertEqual(res.status, "compliance_blocked")
            self.assertEqual(res.candidates, [])
            self.assertIn("L. 111-13", res.message)

    def test_fetch_hard_blocks_cases_csv_with_judge_analytics_columns(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "303030",
                    "case_name": "Smith v. Smith",
                    "date_filed": "2026-12-01",
                    "judge_id": "42",
                    "reversal_rate": "0.31",
                }
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            manifest = {
                "files": {"cases": {"path": "cases.csv", "sha256": _sha256_hex(cases_bytes)}},
                "excluded_files": ["judges.csv"],
            }
            (bdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (bdir / "cases.csv").write_bytes(cases_bytes)

            res = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)
            self.assertEqual(res.status, "compliance_blocked")
            self.assertEqual(res.candidates, [])
            self.assertTrue(any("compliance_blocked" in w for w in res.warnings))

    def test_sibling_judges_csv_ignored_and_missing_exclusion_logs_compliance_warning(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "303031",
                    "case_name": "In re C.D.",
                    "citation": "681 S.W.3d 44",
                    "date_filed": "2026-12-10",
                    "docket_number": "02-26-00010-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/303031/in-re-c-d/",
                }
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            # Manifest does not include judges.csv AND omits excluded_files declaration
            manifest = {"files": {"cases": {"path": "cases.csv"}}}
            (bdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (bdir / "cases.csv").write_bytes(cases_bytes)
            # Sibling judges.csv exists on disk but must never be opened/ingested
            (bdir / "judges.csv").write_text("judge_id,name\n99,NEVER_READ\n", encoding="utf-8")
            (bdir / "opinions").mkdir()
            (bdir / "opinions" / "303031.txt").write_text(
                "The court ordered reunification therapy after finding persistent visitation interference.",
                encoding="utf-8",
            )

            res = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)
            self.assertEqual(res.status, "ok")
            self.assertEqual(len(res.candidates), 1)
            self.assertNotIn("NEVER_READ", res.candidates[0].primary_excerpt)
            self.assertTrue(any("ignored_judge_file:judges.csv" in w for w in res.warnings))
            self.assertTrue(
                any("manifest_missing_judges_exclusion_declaration" in w for w in res.warnings)
            )


class TestTier1BulkAndSiblingHydration(unittest.TestCase):
    def test_bulk_csv_bz2_single_pass_streaming_and_html_stripping(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "401001",
                    "case_name": "In re E.F.",
                    "citation": "682 S.W.3d 10",
                    "date_filed": "2026-12-18",
                    "docket_number": "03-26-00001-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/401001/in-re-e-f/",
                },
                {
                    "cluster_id": "401002",
                    "case_name": "In re G.H.",
                    "citation": "682 S.W.3d 20",
                    "date_filed": "2026-12-17",
                    "docket_number": "03-26-00002-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/401002/in-re-g-h/",
                },
            ]
        )
        bulk_rows = [
            {
                "id": "9001",
                "cluster_id": "999999",
                "type": "010combined",
                "plain_text": "Unrelated criminal appeal not in bundle.",
                "html_with_citations": "",
                "xml_harvard": "",
            },
            # Dissent row arrives before lead opinion — lead must win
            {
                "id": "9002",
                "cluster_id": "401001",
                "type": "040dissent",
                "plain_text": "Dissenting opinion discussing brief procedural posture only.",
                "html_with_citations": "",
                "xml_harvard": "",
            },
            {
                "id": "9003",
                "cluster_id": "401001",
                "type": "020lead",
                "plain_text": "",
                "html_with_citations": (
                    "<div class='opinion'><p>Mother engaged in <em>alienating behavior</em> and "
                    "failed to encourage and accept a positive relationship under &sect; 153.134.</p></div>"
                ),
                "xml_harvard": "",
            },
            {
                "id": "9004",
                "cluster_id": "401002",
                "type": "010combined",
                "plain_text": "",
                "html_with_citations": "",
                "xml_harvard": (
                    "<opinion><p>Jurisdiction under the UCCJEA and Hague Convention governed "
                    "the international child abduction and custody dispute.</p></opinion>"
                ),
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp) / "bundle"
            bdir.mkdir()
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_files": ["judges.csv"], "files": {"cases": {"path": "cases.csv"}}}),
                encoding="utf-8",
            )

            bulk_bz2 = Path(tmp) / "opinions-2026-12.csv.bz2"
            buf = io.StringIO()
            writer = csv.DictWriter(
                buf,
                fieldnames=["id", "cluster_id", "type", "plain_text", "html_with_citations", "xml_harvard"],
            )
            writer.writeheader()
            writer.writerows(bulk_rows)
            with bz2.open(bulk_bz2, "wt", encoding="utf-8") as fh:
                fh.write(buf.getvalue())

            # Also verify .csv.gz helper directly
            bulk_gz = Path(tmp) / "opinions-2026-12.csv.gz"
            with gzip.open(bulk_gz, "wt", encoding="utf-8") as fh:
                fh.write(buf.getvalue())
            gz_map = hydrate_from_bulk_opinions_csv(bulk_gz, {"401001", "401002"})
            self.assertEqual(set(gz_map.keys()), {"401001", "401002"})
            self.assertIn("alienating behavior", gz_map["401001"])

            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": ""}, clear=False):
                res = HelmBundleSource(
                    bundle_dir=bdir,
                    bulk_opinions_path=bulk_bz2,
                ).fetch(since_days=0, max_items=10)

            self.assertEqual(res.status, "ok")
            self.assertEqual(len(res.candidates), 2)
            by_title = {c.title: c for c in res.candidates}
            self.assertNotIn("<em>", by_title["In re E.F."].primary_excerpt)
            self.assertIn("alienating behavior", by_title["In re E.F."].primary_excerpt)
            self.assertIn("§ 153.134", by_title["In re E.F."].primary_excerpt)
            self.assertIn("UCCJEA", by_title["In re G.H."].primary_excerpt)
            for c in res.candidates:
                self.assertTrue(validate_candidate(c).valid)

    def test_sibling_opinion_txt_sha256_verification(self) -> None:
        text_ok = "The record reflects sustained parental alienation and coaching of the child."
        text_bytes = text_ok.encode("utf-8")
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "402001",
                    "case_name": "In re Hash Verified",
                    "citation": "683 S.W.3d 1",
                    "date_filed": "2026-12-19",
                    "docket_number": "04-26-00001-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/402001/in-re-hash-verified/",
                    "opinion_text_sha256": _sha256_hex(text_bytes),
                },
                {
                    "cluster_id": "402002",
                    "case_name": "In re Hash Mismatch",
                    "citation": "683 S.W.3d 2",
                    "date_filed": "2026-12-19",
                    "docket_number": "04-26-00002-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/402002/in-re-hash-mismatch/",
                    "opinion_text_sha256": "f" * 64,
                },
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_files": ["judges.csv"]}),
                encoding="utf-8",
            )
            (bdir / "opinions").mkdir()
            (bdir / "opinions" / "402001.txt").write_bytes(text_bytes)
            (bdir / "opinions" / "402002.txt").write_bytes(text_bytes)

            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": ""}, clear=False):
                res = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)
            self.assertEqual(len(res.candidates), 1)
            self.assertEqual(res.candidates[0].title, "In re Hash Verified")
            self.assertTrue(any("opinion_checksum_mismatch:402002" in w for w in res.warnings))
            self.assertTrue(any("missing_primary_text:402002" in w for w in res.warnings))


class TestTier2CourtListenerV4Hydration(unittest.TestCase):
    def test_cluster_sub_opinions_and_direct_opinion_id_paths(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "501001",
                    "opinion_id": "",
                    "case_name": "In re Cluster Path",
                    "citation": "684 S.W.3d 100",
                    "date_filed": "2026-12-20",
                    "docket_number": "05-26-00100-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/501001/in-re-cluster-path/",
                },
                {
                    "cluster_id": "501002",
                    "opinion_id": "88002",
                    "case_name": "In re Direct Opinion Path",
                    "citation": "684 S.W.3d 200",
                    "date_filed": "2026-12-21",
                    "docket_number": "05-26-00200-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/501002/in-re-direct-opinion-path/",
                },
            ]
        )
        client = RecordingFakeHttpClient(
            {
                "/api/rest/v4/opinions/88002/": HttpResponse(
                    status=200,
                    url="https://www.courtlistener.com/api/rest/v4/opinions/88002/",
                    headers={"content-type": "application/json"},
                    body=json.dumps(
                        {
                            "id": 88002,
                            "plain_text": "Direct opinion text finding sustained interfering with possession and gatekeeping.",
                        }
                    ).encode("utf-8"),
                ),
                "/api/rest/v4/clusters/501001/": HttpResponse(
                    status=200,
                    url="https://www.courtlistener.com/api/rest/v4/clusters/501001/",
                    headers={"content-type": "application/json"},
                    body=json.dumps(
                        {
                            "id": 501001,
                            "sub_opinions": [
                                "https://www.courtlistener.com/api/rest/v4/opinions/88001/"
                            ],
                        }
                    ).encode("utf-8"),
                ),
                "/api/rest/v4/opinions/88001/": HttpResponse(
                    status=200,
                    url="https://www.courtlistener.com/api/rest/v4/opinions/88001/",
                    headers={"content-type": "application/json"},
                    body=json.dumps(
                        {
                            "id": 88001,
                            "plain_text": "",
                            "html_with_citations": "<p>Sub-opinion addressing <b>reunification therapy</b> and parental alienation.</p>",
                        }
                    ).encode("utf-8"),
                ),
            }
        )

        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_files": ["judges.csv"]}),
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ,
                {"COURTLISTENER_API_TOKEN": "SUPER_SECRET_CL_TOKEN_XYZ"},
                clear=False,
            ):
                res = HelmBundleSource(bundle_dir=bdir).fetch(
                    since_days=0,
                    max_items=10,
                    http_client=client,
                )

        self.assertEqual(res.status, "ok")
        self.assertEqual(len(res.candidates), 2)
        # Verify robots enforcement & Authorization header used on every API call
        self.assertEqual(len(client.calls), 3)
        for url, hdrs, enforce_robots in client.calls:
            self.assertTrue(enforce_robots)
            self.assertEqual(hdrs.get("Authorization"), "Token SUPER_SECRET_CL_TOKEN_XYZ")
            self.assertNotIn("SUPER_SECRET_CL_TOKEN_XYZ", url)

        # Verify secret never leaks into candidates, messages, or warnings
        serialized = json.dumps(res.to_summary_dict()) + "".join(c.to_json() for c in res.candidates)
        self.assertNotIn("SUPER_SECRET_CL_TOKEN_XYZ", serialized)

    def test_secret_never_leaks_on_api_error_or_untrusted_sub_opinion_host(self) -> None:
        secret = "TOP_SECRET_CL_TOKEN_999"
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "501099",
                    "case_name": "In re Secret Guard",
                    "citation": "684 S.W.3d 999",
                    "date_filed": "2026-12-20",
                    "docket_number": "05-26-00999-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/501099/in-re-secret-guard/",
                },
                {
                    "cluster_id": "501100",
                    "case_name": "In re Untrusted Redirect",
                    "citation": "684 S.W.3d 1000",
                    "date_filed": "2026-12-20",
                    "docket_number": "05-26-01000-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/501100/in-re-untrusted-redirect/",
                },
            ]
        )
        client = RecordingFakeHttpClient(
            {
                "/api/rest/v4/clusters/501099/": UpstreamUnavailableError(
                    f"HTTP 503 with leaked token {secret}", http_status=503
                ),
                "/api/rest/v4/clusters/501100/": HttpResponse(
                    status=200,
                    url="https://www.courtlistener.com/api/rest/v4/clusters/501100/",
                    headers={"content-type": "application/json"},
                    body=json.dumps(
                        {"id": 501100, "sub_opinions": ["https://evil.example.com/api/opinions/1/"]}
                    ).encode("utf-8"),
                ),
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_files": ["judges.csv"]}),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": secret}, clear=False):
                res = HelmBundleSource(bundle_dir=bdir).fetch(
                    since_days=0,
                    max_items=10,
                    http_client=client,
                )

        self.assertEqual(res.candidates, [])
        self.assertNotIn(secret, res.message)
        for w in res.warnings:
            self.assertNotIn(secret, w)
        self.assertTrue(any("cl_v4_refused_untrusted_host:501100" in w for w in res.warnings))
        # Confirm evil.example.com was NEVER called
        self.assertFalse(any("evil.example.com" in url for url, _, _ in client.calls))


class TestTier3TxCourtFallbackAndNoMetadataFallback(unittest.TestCase):
    def test_tx_domain_allowlist_and_refusals(self) -> None:
        self.assertTrue(is_allowed_tx_court_url("https://www.txcourts.gov/media/12345/opinion.html"))
        self.assertTrue(is_allowed_tx_court_url("https://search.txcourts.gov/SearchMedia.aspx?MediaID=1"))
        self.assertTrue(is_allowed_tx_court_url("https://txcourts.gov/opinions/2026/001.txt"))
        self.assertFalse(is_allowed_tx_court_url("https://txcourts.gov.evil.com/opinion.html"))
        self.assertFalse(is_allowed_tx_court_url("https://www.bailii.org/ew/cases/2026/1.html"))
        self.assertFalse(is_allowed_tx_court_url("file:///etc/passwd"))

    def test_tier3_txcourts_html_disallowed_domain_and_robots_refusal(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "601001",
                    "case_name": "In re TX Allowed",
                    "citation": "685 S.W.3d 10",
                    "date_filed": "2026-12-22",
                    "docket_number": "06-26-00010-CV",
                    "court_id": "texapp",
                    "official_court_url": "https://search.txcourts.gov/Case.aspx?cn=06-26-00010-CV",
                },
                {
                    "cluster_id": "601002",
                    "case_name": "In re Disallowed Domain",
                    "citation": "685 S.W.3d 20",
                    "date_filed": "2026-12-22",
                    "docket_number": "06-26-00020-CV",
                    "court_id": "texapp",
                    "official_court_url": "https://untrusted-mirror.example.com/opinions/601002.html",
                },
                {
                    "cluster_id": "601003",
                    "case_name": "In re Robots Blocked",
                    "citation": "685 S.W.3d 30",
                    "date_filed": "2026-12-22",
                    "docket_number": "06-26-00030-CV",
                    "court_id": "texapp",
                    "official_court_url": "https://www.txcourts.gov/blocked/opinion-601003.html",
                },
                {
                    "cluster_id": "601004",
                    "case_name": "In re AntiBot Blocked",
                    "citation": "685 S.W.3d 40",
                    "date_filed": "2026-12-22",
                    "docket_number": "06-26-00040-CV",
                    "court_id": "texapp",
                    "official_court_url": "https://www.txcourts.gov/challenge/opinion-601004.html",
                },
            ]
        )
        client = RecordingFakeHttpClient(
            {
                "search.txcourts.gov/Case.aspx?cn=06-26-00010-CV": HttpResponse(
                    status=200,
                    url="https://search.txcourts.gov/Case.aspx?cn=06-26-00010-CV",
                    headers={"content-type": "text/html"},
                    body=(
                        b"<html><body><script>var x=1;</script><p>The court modified conservatorship "
                        b"under Tex. Fam. Code 156.101 based on denial of possession and parental alienation.</p></body></html>"
                    ),
                ),
                "www.txcourts.gov/challenge/opinion-601004.html": AntiBotChallengeError(
                    "Cloudflare Turnstile detected"
                ),
            },
            robots_disallow_prefixes=("www.txcourts.gov/blocked/",),
        )
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_files": ["judges.csv"]}),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": ""}, clear=False):
                res = HelmBundleSource(bundle_dir=bdir).fetch(
                    since_days=0,
                    max_items=10,
                    http_client=client,
                )

        self.assertEqual(res.status, "ok")
        self.assertEqual(len(res.candidates), 1)
        self.assertEqual(res.candidates[0].title, "In re TX Allowed")
        self.assertEqual(
            res.candidates[0].primary_url,
            "https://search.txcourts.gov/Case.aspx?cn=06-26-00010-CV",
        )
        self.assertNotIn("var x=1", res.candidates[0].primary_excerpt)
        self.assertTrue(any("disallowed_official_court_url:601002" in w for w in res.warnings))
        self.assertTrue(any("robots_disallowed:601003" in w for w in res.warnings))
        self.assertTrue(any("antibot_blocked:601004" in w for w in res.warnings))
        # Strict no-metadata-fallback logged for all three unhydrated rows
        for cid in ("601002", "601003", "601004"):
            self.assertIn(f"missing_primary_text:{cid}", res.warnings)
        # Disallowed domain was never contacted
        self.assertFalse(any("untrusted-mirror.example.com" in url for url, _, _ in client.calls))

    def test_strict_no_metadata_fallback_produces_zero_candidates(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "602001",
                    "case_name": "In re Parental Alienation Metadata Only",
                    "citation": "686 S.W.3d 1",
                    "date_filed": "2026-12-22",
                    "docket_number": "07-26-00001-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/602001/in-re-parental-alienation-metadata-only/",
                },
                {
                    "cluster_id": "602002",
                    "case_name": "In re Binary PDF Without Pdftotext",
                    "citation": "686 S.W.3d 2",
                    "date_filed": "2026-12-22",
                    "docket_number": "07-26-00002-CV",
                    "court_id": "texapp",
                    "official_court_url": "https://www.txcourts.gov/media/602002.pdf",
                },
            ]
        )
        client = RecordingFakeHttpClient(
            {
                "www.txcourts.gov/media/602002.pdf": HttpResponse(
                    status=200,
                    url="https://www.txcourts.gov/media/602002.pdf",
                    headers={"content-type": "application/pdf"},
                    body=b"%PDF-1.7\n%binary content",
                )
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_files": ["judges.csv"]}),
                encoding="utf-8",
            )
            with (
                mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": ""}, clear=False),
                mock.patch("farmers.sources.helm_bundle.shutil.which", return_value=None),
            ):
                res = HelmBundleSource(bundle_dir=bdir).fetch(
                    since_days=0,
                    max_items=10,
                    http_client=client,
                )

        self.assertEqual(res.status, "ok")
        self.assertEqual(res.candidates, [])
        self.assertIn("missing_primary_text:602001", res.warnings)
        self.assertIn("pdf_text_unavailable:602002", res.warnings)
        self.assertIn("missing_primary_text:602002", res.warnings)


class TestDomainRelevanceAndExcerptWindow(unittest.TestCase):
    def test_property_only_divorce_skipped_and_pa_opinion_accepted_with_window(self) -> None:
        property_divorce_text = (
            "This appeal concerns the division of community real estate, commercial warehouse "
            "encroaching easements, retirement accounts, and spousal maintenance upon dissolution "
            "of marriage. No minor children were born of the marriage and no conservatorship issues exist."
        )
        self.assertEqual(match_domain_terms(property_divorce_text), [])

        prefix = "Background procedural history of the appeal. " * 25
        core = (
            "The trial court found that Respondent engaged in persistent parental alienation, "
            "gatekeeping, and coaching of the child, refusing to encourage and accept a positive "
            "relationship with the other conservator under Texas Family Code 153.134."
        )
        suffix = "Additional appellate record discussion regarding attorney fees and costs. " * 25
        pa_opinion_text = f"{prefix}{core}{suffix}"

        terms = match_domain_terms(pa_opinion_text)
        self.assertIn("parental alienation", terms)
        self.assertIn("gatekeeping", terms)
        self.assertIn("coaching", terms)
        self.assertIn("153.134", terms)
        self.assertIn("encourage and accept a positive relationship", terms)

        excerpt = extract_verbatim_excerpt(pa_opinion_text, terms)
        self.assertIn("parental alienation", excerpt)
        self.assertLessEqual(len(excerpt), 2000)
        self.assertLess(len(excerpt), len(pa_opinion_text))

        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "701001",
                    "case_name": "In re Marriage of Property Only",
                    "citation": "687 S.W.3d 1",
                    "date_filed": "2026-12-20",
                    "docket_number": "08-26-00001-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/701001/in-re-marriage-of-property-only/",
                },
                {
                    "cluster_id": "701002",
                    "case_name": "In re Interest of Minor Child",
                    "citation": "687 S.W.3d 2",
                    "date_filed": "2026-12-20",
                    "docket_number": "08-26-00002-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/701002/in-re-interest-of-minor-child/",
                },
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_files": ["judges.csv"]}),
                encoding="utf-8",
            )
            (bdir / "opinions").mkdir()
            (bdir / "opinions" / "701001.txt").write_text(property_divorce_text, encoding="utf-8")
            (bdir / "opinions" / "701002.txt").write_text(pa_opinion_text, encoding="utf-8")

            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": ""}, clear=False):
                res = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)

        self.assertEqual(len(res.candidates), 1)
        self.assertEqual(res.candidates[0].title, "In re Interest of Minor Child")
        self.assertIn("parental alienation", res.candidates[0].primary_excerpt)
        self.assertEqual(res.candidates[0].verification_status, "pending_human_review")
        self.assertTrue(validate_candidate(res.candidates[0]).valid)


class TestCourtListenerClusterDeduplication(unittest.TestCase):
    def test_extract_cluster_ids_from_all_supported_sources(self) -> None:
        ids = extract_courtlistener_cluster_ids(
            cluster_id="111",
            candidate_id="helm-bundle-us-texas-cl-222-abcdef1234",
            citation="CourtListener Cluster 333",
            url="https://www.courtlistener.com/opinion/444/in-re-example/",
        )
        self.assertEqual(ids, {"111", "222", "333", "444"})

    def test_repo_dedup_and_seen_index_catch_cluster_even_when_citation_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "case-law" / "us-texas").mkdir(parents=True)
            # Indexed via YAML frontmatter courtlistener_cluster_id
            (root / "case-law" / "us-texas" / "case-a.md").write_text(
                "---\ncourtlistener_cluster_id: 801001\n---\n# Case A\n",
                encoding="utf-8",
            )
            # Indexed via CourtListener opinion URL in body
            (root / "case-law" / "us-texas" / "case-b.md").write_text(
                "# Case B\nPrimary link: https://www.courtlistener.com/opinion/801002/in-re-b/\n",
                encoding="utf-8",
            )
            # Indexed via CourtListener Cluster citation
            (root / "case-law" / "us-texas" / "case-c.md").write_text(
                "---\nofficial_citation: \"CourtListener Cluster 801003\"\n---\n# Case C\n",
                encoding="utf-8",
            )

            dedup = RepoDeduplicator(repo_root=root)
            self.assertTrue({"801001", "801002", "801003"}.issubset(dedup.courtlistener_cluster_ids))

            # Same cluster 801001, but reporter citation AND URL changed (slip op -> published reporter)
            c_changed_cit = build_candidate(
                source_api="helm_bundle",
                kind="case_law",
                jurisdiction="us-texas",
                court_or_body="Court of Appeals of Texas",
                title="Case A (Published Reporter Update)",
                official_citation="690 S.W.3d 555",
                docket_or_app_no="09-26-00555-CV",
                decision_or_action_date="2026-12-20",
                primary_url="https://search.txcourts.gov/Case.aspx?cn=09-26-00555-CV",
                primary_excerpt="Updated verbatim excerpt discussing parental alienation findings.",
                matched_terms=["parental alienation"],
                stable_key="cl-801001",
            )
            m = dedup.check(c_changed_cit)
            self.assertTrue(m.is_duplicate)
            self.assertEqual(m.reason, "courtlistener_cluster_id")
            self.assertEqual(m.matched_value, "801001")

            # New cluster 801099 passes, gets persisted to seen-index.json, then blocks updated citation
            c_new = build_candidate(
                source_api="helm_bundle",
                kind="case_law",
                jurisdiction="us-texas",
                court_or_body="Supreme Court of Texas",
                title="In re Fresh Cluster",
                official_citation="CourtListener Cluster 801099",
                docket_or_app_no="26-0199",
                decision_or_action_date="2026-12-22",
                primary_url="https://www.courtlistener.com/opinion/801099/in-re-fresh-cluster/",
                primary_excerpt="Verbatim opinion discussing interference with possessory right.",
                matched_terms=["interference with possessory right"],
                stable_key="cl-801099",
            )
            self.assertFalse(dedup.check(c_new).is_duplicate)
            dedup.record(c_new)
            dedup.save_seen_index()

            seen_data = json.loads((root / "review-queue" / "seen-index.json").read_text(encoding="utf-8"))
            self.assertIn("801099", seen_data["courtlistener_cluster_ids"])

            reloaded = RepoDeduplicator(repo_root=root)
            c_new_reporter = build_candidate(
                source_api="helm_bundle",
                kind="case_law",
                jurisdiction="us-texas",
                court_or_body="Supreme Court of Texas",
                title="In re Fresh Cluster (Later Published)",
                official_citation="692 S.W.3d 777",
                docket_or_app_no="26-0199-REV",
                decision_or_action_date="2026-12-22",
                primary_url="https://www.courtlistener.com/opinion/801099/in-re-fresh-cluster-published/",
                primary_excerpt="Slightly revised excerpt text discussing interference with possessory right.",
                matched_terms=["interference with possessory right"],
                stable_key="cl-801099",
            )
            m_reloaded = reloaded.check(c_new_reporter)
            self.assertTrue(m_reloaded.is_duplicate)
            self.assertEqual(m_reloaded.reason, "courtlistener_cluster_id")
            self.assertEqual(m_reloaded.matched_value, "801099")

    def test_cli_pre_dedup_skips_already_seen_cluster_before_api_hydration(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "901001",
                    "case_name": "In re Already Seen Cluster",
                    "citation": "691 S.W.3d 10",
                    "date_filed": "2026-12-22",
                    "docket_number": "10-26-00010-CV",
                    "court_id": "texapp",
                    "absolute_url": "/opinion/901001/in-re-already-seen/",
                }
            ]
        )
        # Client fails if ANY HTTP call is made — proves zero wasted API calls!
        client = RecordingFakeHttpClient({})

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            qdir = root / "review-queue"
            (root / "case-law" / "us-texas").mkdir(parents=True)
            (root / "case-law" / "us-texas" / "existing.md").write_text(
                "---\ncourtlistener_cluster_id: 901001\n---\n# Existing\n",
                encoding="utf-8",
            )
            bdir = Path(tmp) / "bundle"
            bdir.mkdir()
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_files": ["judges.csv"]}),
                encoding="utf-8",
            )

            with mock.patch.dict(
                os.environ,
                {"COURTLISTENER_API_TOKEN": "token-not-used-because-pre-dedup"},
                clear=False,
            ):
                report = execute_run(
                    sources=[HelmBundleSource(bundle_dir=bdir)],
                    repo_root=root,
                    queue_dir=qdir,
                    since_days=0,
                    max_per_source=10,
                    dry_run=True,
                    pre_dedup=True,
                    http_client=client,
                )

        self.assertEqual(len(client.calls), 0)
        self.assertEqual(report.source_results[0].status, "ok")
        self.assertIn("skipped_dedup=1", report.source_results[0].message)
        self.assertEqual(report.accepted_candidates, [])


class TestHelm20270102BundleCompatibility(unittest.TestCase):
    def test_descriptive_files_mapping_and_excluded_from_export_manifest(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "910001",
                    "case_name": "In re A.B.C.",
                    "citations": "715 S.W.3d 451",
                    "date_filed": "2025-05-15",
                    "docket_number": "05-24-00111-CV",
                    "court_id": "txctapp5",
                    "court_name": "Texas Court of Appeals, 5th District (Dallas)",
                    "courtlistener_url": "https://www.courtlistener.com/opinion/910001/x/",
                    "has_opinion_text": "true",
                    "scope": "tx_state_court_family",
                }
            ]
        )
        manifest = {
            "schema_version": "helm-legal-bundle/1.0",
            "build_date": "2027-01-02",
            "files": {
                "cases.csv": "bundle contract columns first (cluster_id .. has_opinion_text), then extras",
                "opinions/<cluster_id>.txt": "verbatim opinion text, HTML stripped, no summarising",
                "attorneys.csv": "record_tier bar_directory_unvetted; not for practitioners/lawyers/us.json",
            },
            "excluded_from_export": [
                "judges.csv",
                "trial_judges.csv",
                "trial_judge_mentions.csv",
                "trial_courts.csv",
                "nodes.csv",
                "edges.csv",
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "opinions").mkdir()
            (bdir / "opinions" / "910001.txt").write_text(
                "The trial court evaluated whether each parent can encourage and accept a positive relationship under Tex. Fam. Code 153.134.",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": "", "HELM_BUNDLE_SCOPE": ""}, clear=False):
                res = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)

        self.assertEqual(res.status, "ok")
        self.assertEqual(res.warnings, [])
        self.assertEqual(len(res.candidates), 1)
        cand = res.candidates[0]
        self.assertEqual(cand.jurisdiction, "us-texas")
        self.assertEqual(cand.court_or_body, "Texas Court of Appeals, 5th District (Dallas)")
        self.assertTrue(validate_candidate(cand).valid)

    def test_descriptive_files_mapping_still_hard_blocks_judges_csv_key(self) -> None:
        manifest = {
            "files": {
                "cases.csv": "bundle contract columns first",
                "judges.csv": "judicial officers table",
            },
        }
        with self.assertRaises(JudgeAnalyticsForbiddenError):
            validate_manifest_compliance(manifest)

    def test_txctapp_slugs_blank_court_id_and_non_tx_jurisdictions(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "910010",
                    "case_name": "In re Dist Four",
                    "citations": "690 S.W.3d 10",
                    "date_filed": "2025-01-10",
                    "docket_number": "04-24-00010-CV",
                    "court_id": "txctapp4",
                    "court_name": "",
                    "courtlistener_url": "https://www.courtlistener.com/opinion/910010/x/",
                    "scope": "tx_state_court_family",
                },
                {
                    "cluster_id": "910011",
                    "case_name": "In re Blank Court",
                    "citations": "690 S.W.3d 11",
                    "date_filed": "2025-01-11",
                    "docket_number": "05-24-00011-CV",
                    "court_id": "",
                    "court_name": "",
                    "courtlistener_url": "https://www.courtlistener.com/opinion/910011/x/",
                    "scope": "tx_state_court_family",
                },
                {
                    "cluster_id": "910012",
                    "case_name": "In re Colorado Matter",
                    "citations": "2025 COA 29",
                    "date_filed": "2025-03-13",
                    "docket_number": "24CA0012",
                    "court_id": "coloctapp",
                    "court_name": "Colorado Court of Appeals",
                    "courtlistener_url": "https://www.courtlistener.com/opinion/910012/x/",
                    "scope": "other_court_tx_attorney_family",
                },
                {
                    "cluster_id": "910013",
                    "case_name": "Rodriguez v. Respondent",
                    "citations": "818 F.3d 100",
                    "date_filed": "2016-03-28",
                    "docket_number": "15-50001",
                    "court_id": "ca5",
                    "court_name": "Court of Appeals for the Fifth Circuit",
                    "courtlistener_url": "https://www.courtlistener.com/opinion/910013/x/",
                    "scope": "other_court_tx_attorney_family",
                },
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_from_export": ["judges.csv"]}),
                encoding="utf-8",
            )
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "opinions").mkdir()
            for cid in ("910010", "910011", "910012", "910013"):
                (bdir / "opinions" / f"{cid}.txt").write_text(
                    "The appellate court reviewed parental alienation and UCCJEA jurisdiction findings.",
                    encoding="utf-8",
                )
            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": "", "HELM_BUNDLE_SCOPE": ""}, clear=False):
                res_all = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)
            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": "", "HELM_BUNDLE_SCOPE": "tx_state_court_family"}, clear=False):
                res_tx = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)

        self.assertEqual(res_all.status, "ok")
        self.assertEqual(len(res_all.candidates), 4)
        by_title = {c.title: c for c in res_all.candidates}
        self.assertEqual(by_title["In re Dist Four"].jurisdiction, "us-texas")
        self.assertEqual(
            by_title["In re Dist Four"].court_or_body,
            "Texas Court of Appeals, 4th District (San Antonio)",
        )
        self.assertEqual(by_title["In re Blank Court"].jurisdiction, "us-texas")
        self.assertEqual(by_title["In re Blank Court"].court_or_body, "Texas Appellate Court")
        self.assertEqual(by_title["In re Colorado Matter"].jurisdiction, "us-colorado")
        self.assertEqual(by_title["Rodriguez v. Respondent"].jurisdiction, "us-federal")
        for c in res_all.candidates:
            self.assertTrue(validate_candidate(c).valid)

        # Scope filter restricts cleanly to tx_state_court_family only
        self.assertEqual(len(res_tx.candidates), 2)
        self.assertTrue(all(c.jurisdiction == "us-texas" for c in res_tx.candidates))
        self.assertIn("skipped_scope=2", res_tx.message)

    def test_malformed_non_numeric_cluster_rows_skip_with_missing_primary_text(self) -> None:
        cases_bytes = _make_cases_csv(
            [
                {
                    "cluster_id": "<attorneys>APPELLEE ATTORNEY: Example",
                    "case_name": "Child Support Division",
                    "date_filed": "TX 78711-",
                    "court_id": "",
                    "has_opinion_text": "false",
                },
                {
                    "cluster_id": "910020",
                    "case_name": "In re Valid Case",
                    "citations": "700 S.W.3d 1",
                    "date_filed": "2025-02-01",
                    "docket_number": "01-24-00020-CV",
                    "court_id": "texapp",
                    "courtlistener_url": "https://www.courtlistener.com/opinion/910020/x/",
                    "has_opinion_text": "true",
                },
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            (bdir / "manifest.json").write_text(
                json.dumps({"excluded_from_export": ["judges.csv"]}),
                encoding="utf-8",
            )
            (bdir / "cases.csv").write_bytes(cases_bytes)
            (bdir / "opinions").mkdir()
            (bdir / "opinions" / "910020.txt").write_text(
                "The court addressed gatekeeping and denial of possession.",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"COURTLISTENER_API_TOKEN": ""}, clear=False):
                res = HelmBundleSource(bundle_dir=bdir).fetch(since_days=0, max_items=10)

        self.assertEqual(res.status, "ok")
        self.assertEqual(len(res.candidates), 1)
        self.assertIn("missing_primary_text:invalid_cluster_id:row_1", res.warnings)
        self.assertIn("skipped_missing_text=1", res.message)


if __name__ == "__main__":
    unittest.main()
