"""Unit tests for LegalCandidate model and hard legal-hygiene validator."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from farmers.models import LegalCandidate
from farmers.sources.base import build_candidate
from farmers.validator import (
    validate_candidate,
    validate_iso_date,
    validate_primary_url,
    validate_queue_directory,
)


def make_valid_candidate(**overrides: object) -> LegalCandidate:
    base = build_candidate(
        source_api="uk_tna",
        kind="case_law",
        jurisdiction="uk",
        court_or_body="Family Court (High Court Judges)",
        title="QR v ST",
        official_citation="[2026] EWFC 300 (B)",
        docket_or_app_no="ewfc/b/2026/300",
        decision_or_action_date="2026-10-14",
        primary_url="https://caselaw.nationalarchives.gov.uk/ewfc/b/2026/300",
        primary_excerpt="The court examined allegations of alienating behaviour applying the Family Justice Council guidance.",
        matched_terms=["alienating behaviour"],
    )
    if overrides:
        return replace(base, **overrides)  # type: ignore[arg-type]
    return base


class TestModelsAndValidator(unittest.TestCase):
    def test_valid_candidate_roundtrip_and_passes_validator(self) -> None:
        cand = make_valid_candidate()
        restored = LegalCandidate.from_dict(cand.to_dict())
        self.assertEqual(cand, restored)
        result = validate_candidate(restored)
        self.assertTrue(result.valid, msg=result.errors)

    def test_rejects_to_be_confirmed_placeholder(self) -> None:
        cand = make_valid_candidate(
            primary_excerpt="Expert evidence must come from a regulated practitioner — quote text to be confirmed."
        )
        res = validate_candidate(cand)
        self.assertFalse(res.valid)
        self.assertTrue(any("placeholder" in e.lower() for e in res.errors))

    def test_rejects_tbd_placeholder_in_citation(self) -> None:
        cand = make_valid_candidate(official_citation="Citation TBD")
        res = validate_candidate(cand)
        self.assertFalse(res.valid)
        self.assertTrue(any("placeholder" in e.lower() for e in res.errors))

    def test_rejects_missing_or_invalid_iso_dates(self) -> None:
        for bad_date in ("", "2026/10/14", "14 October 2026", "2026-02-30", "2026-13-01"):
            self.assertIsNotNone(validate_iso_date(bad_date), msg=f"Expected failure for {bad_date!r}")
            cand = make_valid_candidate(decision_or_action_date=bad_date)
            self.assertFalse(validate_candidate(cand).valid)

    def test_rejects_portal_root_and_disallowed_urls(self) -> None:
        bad_urls = (
            "",
            "ftp://caselaw.nationalarchives.gov.uk/ewfc/2026/1",
            "https://caselaw.nationalarchives.gov.uk/",
            "https://caselaw.nationalarchives.gov.uk",
            "https://hudoc.echr.coe.int/eng",
            "https://eur-lex.europa.eu/homepage.html",
            "https://eur-lex.europa.eu/legal-content/EN/TXT/",
            "https://www.bailii.org/ew/cases/EWFC/HCJ/2026/38.html",
        )
        for url in bad_urls:
            self.assertIsNotNone(validate_primary_url(url), msg=f"Expected failure for {url!r}")
            cand = make_valid_candidate(primary_url=url)
            self.assertFalse(validate_candidate(cand).valid)

    def test_accepts_valid_query_based_official_urls(self) -> None:
        good_urls = (
            "https://hudoc.echr.coe.int/eng?i=001-254053",
            "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62025CJ0190",
            "https://caselaw.nationalarchives.gov.uk/ewfc/b/2026/300",
            "https://bills.parliament.uk/bills/4176",
        )
        for url in good_urls:
            self.assertIsNone(validate_primary_url(url), msg=f"Unexpected failure for {url!r}")

    def test_rejects_empty_citation_or_docket_or_wrong_status(self) -> None:
        self.assertFalse(validate_candidate(make_valid_candidate(official_citation="")).valid)
        self.assertFalse(validate_candidate(make_valid_candidate(docket_or_app_no="")).valid)
        self.assertFalse(validate_candidate(make_valid_candidate(verification_status="approved")).valid)
        self.assertFalse(validate_candidate(make_valid_candidate(kind="blog_post")).valid)
        self.assertFalse(validate_candidate(make_valid_candidate(primary_excerpt="short")).valid)

    def test_validate_queue_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            qdir = Path(tmp) / "review-queue"
            cdir = qdir / "candidates" / "uk"
            cdir.mkdir(parents=True)
            valid = make_valid_candidate()
            (cdir / "good.json").write_text(valid.to_json(), encoding="utf-8")
            checked, failures = validate_queue_directory(qdir)
            self.assertEqual(checked, 1)
            self.assertEqual(failures, [])

            bad = make_valid_candidate(primary_excerpt="Summary TBD by reviewer later")
            (cdir / "bad.json").write_text(bad.to_json(), encoding="utf-8")
            checked, failures = validate_queue_directory(qdir)
            self.assertEqual(checked, 2)
            self.assertEqual(len(failures), 1)
            self.assertEqual(failures[0][0].name, "bad.json")


if __name__ == "__main__":
    unittest.main()
