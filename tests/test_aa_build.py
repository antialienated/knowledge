"""Unit and integration tests for bin/aa-build manifest, exclusions, and hygiene."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
AA_BUILD = REPO_ROOT / "bin" / "aa-build"


def run_build(repo_root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["AA_REPO_ROOT"] = str(repo_root)
    return subprocess.run(
        [sys.executable, str(AA_BUILD), *args],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
    )


class TestManifestExclusionsAndInclusions(unittest.TestCase):
    """Verify quarantine/, status: quarantined, review-queue/, and Dec 2026 pack indexing."""

    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="aa-build-test-"))
        shutil.copytree(REPO_ROOT / "schemas", self.tmp / "schemas")
        for d in (
            "case-studies",
            "case-law/echr",
            "jurisdictions",
            "practitioners/lawyers",
            "practitioners/therapists",
            "evidence",
            "playbooks",
            "statutes",
            "clinical",
            "templates",
            "quarantine/case-law/echr",
            "quarantine/case-studies",
            "review-queue/case-law/united-states",
            "review-queue/case-studies",
        ):
            (self.tmp / d).mkdir(parents=True, exist_ok=True)

        # Valid active case study
        active_cs = {
            "schema_version": "1.0",
            "slug": "active-case-2025",
            "caption": "Active Case [2025] TEST 1",
            "jurisdiction_code": "UK-EWS",
            "decision_date": "2025-05-01",
            "court": "Test Family Court",
            "summary": "Active verified summary.",
            "holding": "Active verified holding.",
            "verbatim_quotes": [
                {
                    "text": "Verified verbatim court quote.",
                    "language": "en",
                    "paragraph": "para. 12",
                    "source_url": "https://caselaw.nationalarchives.gov.uk/example",
                }
            ],
            "sources": [
                {
                    "title": "Official Judgment",
                    "url": "https://caselaw.nationalarchives.gov.uk/example",
                }
            ],
            "author": "Alan Markson",
            "license": "CC-BY-4.0",
        }
        (self.tmp / "case-studies" / "active-case-2025.json").write_text(
            json.dumps(active_cs, indent=2), encoding="utf-8"
        )

        # Quarantined case study (via JSON status: quarantined)
        quarantined_cs = dict(active_cs, slug="quarantined-case-2026", status="quarantined")
        (self.tmp / "case-studies" / "quarantined-case-2026.json").write_text(
            json.dumps(quarantined_cs, indent=2), encoding="utf-8"
        )

        # Case study placed inside quarantine/ and review-queue/
        (self.tmp / "quarantine" / "case-studies" / "dir-quarantined.json").write_text(
            json.dumps(dict(active_cs, slug="dir-quarantined"), indent=2), encoding="utf-8"
        )
        (self.tmp / "review-queue" / "case-studies" / "unverified-farmer.json").write_text(
            json.dumps(dict(active_cs, slug="unverified-farmer"), indent=2), encoding="utf-8"
        )

        # Case-law: active judicial opinion, active statute, frontmatter status: quarantined, inside quarantine/, inside review-queue/
        (self.tmp / "case-law" / "echr" / "active-echr.md").write_text(
            "---\nentry_type: judicial_opinion\ntitle: Active ECHR Decision\ndecision_date: \"2025-01-15\"\ndate_decided: \"2025-01-15\"\nstatus: active\n---\n# Active ECHR Decision\nBody.\n",
            encoding="utf-8",
        )
        (self.tmp / "case-law" / "echr" / "active-statute.md").write_text(
            "---\nentry_type: statute\ntitle: Active Statute Entry\nstatus: active\n---\n# Active Statute Entry\nBody.\n",
            encoding="utf-8",
        )
        (self.tmp / "case-law" / "echr" / "quarantined-echr.md").write_text(
            "---\ntitle: Quarantined ECHR Entry\nstatus: quarantined\n---\n# Quarantined ECHR Entry\nBody.\n",
            encoding="utf-8",
        )
        (self.tmp / "case-law" / "echr" / "quarantined-echr.json").write_text(
            '{"stale": true}\n', encoding="utf-8"
        )
        (self.tmp / "quarantine" / "case-law" / "echr" / "moved-quarantine.md").write_text(
            "# Moved to Quarantine\nBody.\n", encoding="utf-8"
        )
        (self.tmp / "review-queue" / "case-law" / "united-states" / "farmer-draft.md").write_text(
            "# Unverified Farmer Draft\nBody.\n", encoding="utf-8"
        )

        # Playbooks & evidence (active + quarantined)
        (self.tmp / "playbooks" / "reunification-two-parents-playbook.md").write_text(
            '---\ntitle: "Reunification & Two Healthy Parents"\n---\n# Reunification\n',
            encoding="utf-8",
        )
        (self.tmp / "playbooks" / "quarantined-playbook.md").write_text(
            "---\ntitle: Do Not Publish\nstatus: quarantined\n---\n# Hidden\n",
            encoding="utf-8",
        )
        (self.tmp / "evidence" / "uk-fjc-parliament-alienating-behaviours-2026.md").write_text(
            '---\ntitle: "UK FJC 2024-2026"\n---\n# UK FJC\n',
            encoding="utf-8",
        )
        (self.tmp / "evidence" / "quarantined-evidence.md").write_text(
            "---\ntitle: Hidden Evidence\nstatus: quarantined\n---\n# Hidden\n",
            encoding="utf-8",
        )
        (self.tmp / "statutes" / "example-statute.md").write_text("# Example Statute\n", encoding="utf-8")
        (self.tmp / "clinical" / "example-clinical.md").write_text("# Example Clinical\n", encoding="utf-8")
        (self.tmp / "templates" / "example-template.md").write_text("# Example Template\n", encoding="utf-8")
        (self.tmp / "jurisdictions" / "active-jur.md").write_text("# Active Jurisdiction\n", encoding="utf-8")
        (self.tmp / "jurisdictions" / "quarantined-jur.md").write_text(
            "---\nstatus: quarantined\n---\n# Quarantined Jurisdiction\n", encoding="utf-8"
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_quarantine_and_review_queue_excluded_from_manifest_and_indexes(self) -> None:
        res_v = run_build(self.tmp, "validate")
        self.assertEqual(res_v.returncode, 0, res_v.stderr + res_v.stdout)

        res_cl = run_build(self.tmp, "caselaw")
        self.assertEqual(res_cl.returncode, 0, res_cl.stderr + res_cl.stdout)

        res_m = run_build(self.tmp, "manifest")
        self.assertEqual(res_m.returncode, 0, res_m.stderr + res_m.stdout)

        manifest = json.loads((self.tmp / "manifest.json").read_text(encoding="utf-8"))
        cs_index = json.loads((self.tmp / "case-studies" / "index.json").read_text(encoding="utf-8"))
        cl_index = json.loads((self.tmp / "case-law" / "index.json").read_text(encoding="utf-8"))

        # Rule 1 & 2: quarantine/, status: quarantined, and review-queue/ excluded everywhere
        cs_slugs = [c["slug"] for c in cs_index["cases"]]
        self.assertEqual(cs_slugs, ["active-case-2025"])
        self.assertEqual(manifest["counts"]["case_studies"], 1)

        cl_slugs = [e["slug"] for entries in cl_index["jurisdictions"].values() for e in entries]
        self.assertEqual(cl_slugs, ["active-echr", "active-statute"])
        self.assertEqual(cl_index["count"], 2)
        self.assertEqual(cl_index["judicial_opinions_count"], 1)
        self.assertEqual(cl_index["statutes_count"], 1)
        self.assertEqual(manifest["counts"]["case_law"], 2)
        self.assertEqual(manifest["counts"]["judicial_opinions_count"], 1)
        self.assertEqual(manifest["counts"]["statutes_in_case_law"], 1)
        self.assertEqual(manifest["counts"]["statutes_count"], 2)
        st_index = json.loads((self.tmp / "statutes" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(st_index["count"], 2)
        self.assertEqual(st_index["top_level_count"], 1)
        self.assertEqual(st_index["case_law_statutes_count"], 1)
        # Stale JSON sidecar of newly quarantined case-law entry must be removed
        self.assertFalse((self.tmp / "case-law" / "echr" / "quarantined-echr.json").exists())

        jur_ids = [j["id"] for j in manifest["jurisdictions"]]
        self.assertEqual(jur_ids, ["active-jur"])

        # Rule 3: playbooks/, evidence/, statutes/, clinical/, templates/ indexed cleanly
        playbook_ids = [p["id"] for p in manifest["playbooks"]]
        self.assertEqual(playbook_ids, ["reunification-two-parents-playbook"])
        evidence_ids = [e["id"] for e in manifest["evidence"]]
        self.assertEqual(evidence_ids, ["uk-fjc-parliament-alienating-behaviours-2026"])
        self.assertEqual([s["id"] for s in manifest["statutes"]], ["example-statute"])
        self.assertEqual([c["id"] for c in manifest["clinical"]], ["example-clinical"])
        self.assertEqual([t["id"] for t in manifest["templates"]], ["example-template"])

        # Ensure zero mentions of quarantine or review-queue items anywhere in manifest.json
        raw_manifest = (self.tmp / "manifest.json").read_text(encoding="utf-8")
        for forbidden in ("quarantined-case-2026", "dir-quarantined", "unverified-farmer", "quarantined-echr", "farmer-draft", "quarantined-playbook", "quarantined-evidence", "quarantined-jur"):
            self.assertNotIn(forbidden, raw_manifest)

    def test_placeholder_check_warns_by_default_and_fails_strict(self) -> None:
        cs_path = self.tmp / "case-studies" / "active-case-2025.json"
        data = json.loads(cs_path.read_text(encoding="utf-8"))
        data["verbatim_quotes"][0]["text"] = "Quote text to be confirmed from official PDF."
        cs_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        res_warn = run_build(self.tmp, "check-placeholders")
        self.assertEqual(res_warn.returncode, 0)
        self.assertIn("1 hit(s)", res_warn.stdout)

        res_strict = run_build(self.tmp, "check-placeholders", "--strict")
        self.assertEqual(res_strict.returncode, 1)
        self.assertIn("FAIL", res_strict.stdout)

        # Step 3 guard: bin/aa-build validate must also fail on active placeholder verbatim_quotes
        res_val_fail = run_build(self.tmp, "validate")
        self.assertEqual(res_val_fail.returncode, 1)
        self.assertIn("placeholder text in active verbatim_quotes", res_val_fail.stderr)

        # Quarantining the entry clears the active validate gate
        data["status"] = "quarantined"
        cs_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        res_val_ok = run_build(self.tmp, "validate")
        self.assertEqual(res_val_ok.returncode, 0, res_val_ok.stderr + res_val_ok.stdout)

    def test_statute_schema_enforces_official_primary_url_and_required_fields(self) -> None:
        valid_statute = {
            "schema_version": "1.0",
            "entry_type": "statute",
            "slug": "children-act-1989-s1",
            "title": "Children Act 1989, Section 1",
            "citation": "Children Act 1989 (c. 41), s. 1",
            "jurisdiction_code": "UK-EWS",
            "effective_date": "1991-10-14",
            "last_amended": "2014-10-22",
            "repeal_status": "repeal_pending",
            "primary_url": "https://www.legislation.gov.uk/ukpga/1989/41/section/1",
            "license": "CC-BY-4.0",
        }
        st_path = self.tmp / "statutes" / "children-act-1989-s1.json"
        st_path.write_text(json.dumps(valid_statute, indent=2), encoding="utf-8")
        res_ok = run_build(self.tmp, "validate")
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr + res_ok.stdout)

        # Reject private blog primary_url
        bad_statute = dict(valid_statute, primary_url="https://randomlawblog.com/children-act")
        st_path.write_text(json.dumps(bad_statute, indent=2), encoding="utf-8")
        res_bad = run_build(self.tmp, "validate")
        self.assertEqual(res_bad.returncode, 1)
        self.assertIn("FAIL", res_bad.stderr)


class TestLiveRepoCanonicalContract(unittest.TestCase):
    """Verify the actual antialienated/knowledge repository satisfies Step 2 invariants."""

    def test_manifest_includes_dec_2026_packs_and_extended_sections(self) -> None:
        manifest_path = REPO_ROOT / "manifest.json"
        self.assertTrue(manifest_path.exists(), "manifest.json must exist")
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(m["repository"], "antialienated/knowledge")

        playbook_ids = {p["id"] for p in m.get("playbooks", [])}
        evidence_ids = {e["id"] for e in m.get("evidence", [])}
        self.assertIn("reunification-two-parents-playbook", playbook_ids)
        self.assertIn("uk-fjc-parliament-alienating-behaviours-2026", evidence_ids)

        for key in ("playbooks", "evidence", "statutes", "clinical", "templates", "jurisdictions"):
            self.assertGreater(len(m.get(key, [])), 0, f"manifest.{key} must be non-empty")

        # Verify 3 a84863b case studies are indexed
        cs_index = json.loads((REPO_ROOT / "case-studies" / "index.json").read_text(encoding="utf-8"))
        cs_slugs = {c["slug"] for c in cs_index["cases"]}
        for slug in (
            "cass-p-23-0945-f-2023-belgium",
            "ewm-v-vs-2024-kemc-82-kenya",
            "saikosai-reiwa-2-kyo-4-2021-japan",
        ):
            self.assertIn(slug, cs_slugs)

        # Verify quarantined a-v-b-2026-scc-online-del-276 is excluded from live index & manifest
        self.assertNotIn("a-v-b-2026-scc-online-del-276", cs_slugs)
        self.assertNotIn("a-v-b-2026-scc-online-del-276", manifest_path.read_text(encoding="utf-8"))

        # Verify case-law count matches index.json and ECHR consolidation (81 jurisdictions)
        cl_index = json.loads((REPO_ROOT / "case-law" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(m["counts"]["case_law"], cl_index["count"])
        self.assertEqual(len(cl_index["jurisdictions"]), 81)
        self.assertEqual(m["counts"]["judicial_opinions_count"], cl_index["judicial_opinions_count"])
        self.assertEqual(m["counts"]["statutes_in_case_law"], cl_index["statutes_count"])
        self.assertEqual(cl_index["judicial_opinions_count"], 29)
        self.assertEqual(cl_index["statutes_count"], 245)
        self.assertEqual(cl_index["comparative_count"], 20)
        self.assertEqual(cl_index["guidance_count"], 1)
        st_index = json.loads((REPO_ROOT / "statutes" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(m["counts"]["statutes_count"], st_index["count"])
        self.assertEqual(st_index["count"], 251)
        st_top_ids = {e.get("id") or e.get("slug") for e in st_index.get("top_level", [])}
        self.assertIn("us-kaydens-law-vawa-2022-state-tracker", st_top_ids)

        # Verify quarantined non-jurisdictions are absent from manifest.json
        jur_ids = {j["id"] for j in m["jurisdictions"]}
        for non_jur in ("antarctica", "bouvet-island", "sealand", "aksai-chin", "heard-island-and-mcdonald-islands", "south-georgia-and-south-sandwich-islands"):
            self.assertNotIn(non_jur, jur_ids)
        echr_slugs = {e["slug"] for e in cl_index["jurisdictions"]["echr"]}
        self.assertIn("pisica-v-moldova-2019", echr_slugs)
        self.assertIn("zj-v-lithuania-2014", echr_slugs)
        self.assertIn("pedersen-and-others-v-norway-2020", echr_slugs)
        self.assertNotIn("pisica-v-moldova-2024", echr_slugs)
        self.assertNotIn("zj-v-lithuania-2022", echr_slugs)
        self.assertNotIn("european-court-of-human-rights", cl_index["jurisdictions"])

    def test_tier1_assets_and_zero_bloat(self) -> None:
        for req in ("LICENSE", "LICENSE-DATA", "ARCHITECTURE.md", "CONTRIBUTING.md", "mkdocs.yml"):
            self.assertTrue((REPO_ROOT / req).is_file(), f"Missing {req}")
        pngs = list((REPO_ROOT / "infographics").glob("*.png"))
        self.assertEqual(len(pngs), 38, "Expected exactly 38 CC-BY-4.0 infographic PNGs")
        self.assertFalse((REPO_ROOT / "videos").exists())
        self.assertFalse((REPO_ROOT / "infographics" / "heros").exists())
        self.assertFalse((REPO_ROOT / "bin" / "aa-sync").exists())
        self.assertFalse((REPO_ROOT / "knowledge").exists(), "Legacy nested knowledge/ must be flattened")
        self.assertTrue((REPO_ROOT / "case-law" / "2024-2026-rulings.md").is_file())


if __name__ == "__main__":
    unittest.main()
