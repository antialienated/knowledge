"""Unit tests for RepoDeduplicator (flat + legacy layouts) and QueueWriter."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from farmers.dedup import RepoDeduplicator, normalize_citation, normalize_docket, normalize_url
from farmers.models import SourceRunResult
from farmers.queue_writer import render_candidate_markdown, render_pr_summary, write_candidate_to_queue
from farmers.sources.base import build_candidate
from farmers.validator import validate_queue_directory


class TestDedupAndQueue(unittest.TestCase):
    def test_normalizers(self) -> None:
        self.assertEqual(normalize_citation("[2026] EWFC 38"), "2026 ewfc 38")
        self.assertEqual(normalize_docket("App. no. 35532/12"), "35532/12")
        self.assertEqual(
            normalize_url("http://www.hudoc.echr.coe.int/eng/?i=001-254053&utm_source=test#top"),
            "https://hudoc.echr.coe.int/eng?i=001-254053",
        )

    def test_dedup_scans_both_canonical_flat_and_legacy_layouts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Canonical flat layout directories
            (root / "case-law" / "echr").mkdir(parents=True)
            (root / "case-law" / "echr" / "bondavalli.md").write_text(
                "---\napplication_no: 35532/12\n---\n# Bondavalli v. Italy\n",
                encoding="utf-8",
            )
            (root / "case-studies").mkdir(parents=True)
            (root / "case-studies" / "flat-uk.md").write_text(
                "# Re X [2025] EWCA Civ 999\nhttps://caselaw.nationalarchives.gov.uk/ewca/civ/2025/999\n",
                encoding="utf-8",
            )
            # Legacy fallback layout directory
            (root / "knowledge" / "case-studies").mkdir(parents=True)
            (root / "knowledge" / "case-studies" / "re-y.md").write_text(
                "# Re Y [2026] EWFC 38\nNeutral citation: [2026] EWFC 38\n",
                encoding="utf-8",
            )
            # Quarantine directory
            (root / "quarantine").mkdir(parents=True)
            (root / "quarantine" / "bad-entry.md").write_text(
                "---\nofficial_citation: ECLI:EU:C:2026:369\n---\n",
                encoding="utf-8",
            )

            dedup = RepoDeduplicator(repo_root=root)
            self.assertIn("case-law", dedup.scanned_dirs)
            self.assertIn("case-studies", dedup.scanned_dirs)
            self.assertIn("knowledge/case-studies", dedup.scanned_dirs)
            self.assertIn("quarantine", dedup.scanned_dirs)

            # Duplicate by ECHR application_no from case-law/
            c_echr = build_candidate(
                source_api="hudoc",
                kind="case_law",
                jurisdiction="echr",
                court_or_body="ECHR",
                title="Bondavalli v. Italy",
                official_citation="ECLI:CE:ECHR:2015:1117JUD003553212",
                docket_or_app_no="35532/12",
                decision_or_action_date="2015-11-17",
                primary_url="https://hudoc.echr.coe.int/eng?i=001-158899",
                primary_excerpt="Violation of Article 8 right to respect for family life.",
                matched_terms=["Article 8"],
            )
            m1 = dedup.check(c_echr)
            self.assertTrue(m1.is_duplicate)
            self.assertEqual(m1.reason, "docket_or_app_no")

            # Duplicate by citation from legacy knowledge/case-studies/
            c_uk_legacy = build_candidate(
                source_api="uk_tna",
                kind="case_law",
                jurisdiction="uk",
                court_or_body="Family Court",
                title="Re Y",
                official_citation="[2026] EWFC 38",
                docket_or_app_no="ewfc/2026/38",
                decision_or_action_date="2026-02-10",
                primary_url="https://caselaw.nationalarchives.gov.uk/ewfc/2026/38",
                primary_excerpt="Regulated expert witness guidance in alienating behaviour proceedings.",
                matched_terms=["alienating behaviour"],
            )
            m2 = dedup.check(c_uk_legacy)
            self.assertTrue(m2.is_duplicate)
            self.assertEqual(m2.reason, "official_citation")

            # Duplicate by URL from canonical flat case-studies/
            c_uk_flat = build_candidate(
                source_api="uk_tna",
                kind="case_law",
                jurisdiction="uk",
                court_or_body="Court of Appeal",
                title="Re X",
                official_citation="[2025] EWCA Civ 999",
                docket_or_app_no="ewca/civ/2025/999",
                decision_or_action_date="2025-07-01",
                primary_url="https://caselaw.nationalarchives.gov.uk/ewca/civ/2025/999/",
                primary_excerpt="Appellate review of contact enforcement order.",
                matched_terms=["contact enforcement"],
            )
            self.assertTrue(dedup.check(c_uk_flat).is_duplicate)

            # Duplicate by ECLI in quarantine/
            c_quar = build_candidate(
                source_api="eurlex",
                kind="case_law",
                jurisdiction="eu",
                court_or_body="CJEU",
                title="Case C-190/25",
                official_citation="ECLI:EU:C:2026:369",
                docket_or_app_no="C-190/25",
                decision_or_action_date="2026-04-30",
                primary_url="https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62025CC0190",
                primary_excerpt="Opinion of Advocate General regarding Regulation 2201/2003.",
                matched_terms=["2201/2003"],
            )
            self.assertTrue(dedup.check(c_quar).is_duplicate)

            # Brand-new candidate passes dedup, then seen-index catches it on reload
            c_new = build_candidate(
                source_api="uk_tna",
                kind="case_law",
                jurisdiction="uk",
                court_or_body="Family Court",
                title="Brand New Case",
                official_citation="[2026] EWFC 999",
                docket_or_app_no="ewfc/2026/999",
                decision_or_action_date="2026-12-01",
                primary_url="https://caselaw.nationalarchives.gov.uk/ewfc/2026/999",
                primary_excerpt="Fresh judgment on child contact enforcement and alienating behaviours.",
                matched_terms=["alienating behaviours"],
            )
            self.assertFalse(dedup.check(c_new).is_duplicate)
            dedup.record(c_new)
            dedup.save_seen_index()

            reloaded = RepoDeduplicator(repo_root=root)
            m_hash = reloaded.check(c_new)
            self.assertTrue(m_hash.is_duplicate)
            self.assertEqual(m_hash.reason, "content_sha256")

    def test_real_repo_dedup_detects_existing_entries(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        dedup = RepoDeduplicator(repo_root=repo_root)
        self.assertGreater(dedup.indexed_files, 50)

        # Known entry in knowledge/case-studies/re-y-2026-ewfc-38.md
        known_uk = build_candidate(
            source_api="uk_tna",
            kind="case_law",
            jurisdiction="uk",
            court_or_body="Family Court",
            title="Re Y",
            official_citation="[2026] EWFC 38",
            docket_or_app_no="ewfc/2026/38",
            decision_or_action_date="2026-02-10",
            primary_url="https://caselaw.nationalarchives.gov.uk/ewfc/2026/38",
            primary_excerpt="Existing entry already in repository.",
            matched_terms=["alienating behaviour"],
        )
        self.assertTrue(dedup.check(known_uk).is_duplicate)

        # Known entry in case-law/echr/bondavalli-v-italy-2015.md
        known_echr = build_candidate(
            source_api="hudoc",
            kind="case_law",
            jurisdiction="echr",
            court_or_body="ECHR",
            title="Bondavalli v. Italy",
            official_citation="ECLI:CE:ECHR:2015:1117JUD003553212",
            docket_or_app_no="35532/12",
            decision_or_action_date="2015-11-17",
            primary_url="https://hudoc.echr.coe.int/eng?i=001-158899",
            primary_excerpt="Existing ECHR entry already in repository.",
            matched_terms=["Article 8"],
        )
        self.assertTrue(dedup.check(known_echr).is_duplicate)

    def test_queue_writer_and_pr_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            qdir = Path(tmp) / "review-queue"
            cand = build_candidate(
                source_api="hudoc",
                kind="case_law",
                jurisdiction="echr",
                court_or_body="European Court of Human Rights (CHAMBER)",
                title="CASE OF BEVAN AND OTHERS v. THE CZECH REPUBLIC",
                official_citation="ECLI:CE:ECHR:2026:1217JUD002713723",
                docket_or_app_no="27137/23",
                decision_or_action_date="2026-12-17",
                primary_url="https://hudoc.echr.coe.int/eng?i=001-254053",
                primary_excerpt="Violation of Article 8 - Right to respect for private and family life.",
                matched_terms=["Article 8", "contact rights"],
            )
            art = write_candidate_to_queue(cand, qdir)
            self.assertTrue(art.markdown_path.exists())
            self.assertTrue(art.json_path.exists())

            md = art.markdown_path.read_text(encoding="utf-8")
            self.assertIn("Human Verification Checklist", md)
            self.assertIn("Primary URL HTTP 200 verified", md)
            self.assertIn("Exact date & court/bench verified", md)
            self.assertIn("Party alignment & procedural posture verified", md)
            self.assertIn("Verbatim pinpoint paragraphs checked", md)
            self.assertIn("No PAS-label overclaim", md)
            self.assertIn("pending_human_review", md)

            sidecar = json.loads(art.json_path.read_text(encoding="utf-8"))
            self.assertEqual(sidecar["verification_status"], "pending_human_review")
            checked, failures = validate_queue_directory(qdir)
            self.assertEqual(checked, 1)
            self.assertEqual(failures, [])

            summary = render_pr_summary(
                source_results=[
                    SourceRunResult(
                        source_id="hudoc",
                        display_name="ECHR HUDOC",
                        status="ok",
                        candidates=[cand],
                        http_status=200,
                        message="Fetched 1",
                    ),
                    SourceRunResult(
                        source_id="courtlistener",
                        display_name="CourtListener",
                        status="missing_api_key",
                        message="Skipped",
                    ),
                ],
                queued_artifacts=[art],
                rejected_count=0,
                duplicate_count=1,
                since_days=30,
            )
            self.assertIn("CASE OF BEVAN" if False else "ECLI:CE:ECHR:2026:1217JUD002713723", summary)
            self.assertIn("missing_api_key", summary)
            self.assertIn("Draft PR ONLY stages primary-source candidates", summary)


if __name__ == "__main__":
    unittest.main()
