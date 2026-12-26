"""Unit & integration tests for Campus Founder Path vs. Placements Guide (#2714)."""

import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

import config
from utils.founder_path_service import (
    DATA_FILE_PATH,
    FounderPathDataError,
    get_founder_path_state,
    load_founder_path_guide,
    save_founder_path_checklist_progress,
)

try:
    from app import app

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestFounderPathGuide2714(unittest.TestCase):
    def test_guide_data_file_covers_required_topics_date_resources_and_outcomes_vary(self):
        guide = load_founder_path_guide(DATA_FILE_PATH)
        self.assertRegex(guide["last_reviewed"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIn("vary", guide["outcomes_disclaimer"].lower())

        sec_ids = {s["id"] for s in guide["overview_sections"]}
        self.assertEqual(sec_ids, {"idea_validation", "campus_incubators", "early_funding"})
        for sec in guide["overview_sections"]:
            self.assertGreaterEqual(len(sec["steps"]), 3)
            self.assertTrue(sec["watchout"])

        self.assertGreaterEqual(len(guide["path_comparison"]), 3)
        self.assertGreaterEqual(len(guide["decision_checklist"]), 6)
        self.assertGreaterEqual(len(guide["campus_resources"]), 4)
        for res in guide["campus_resources"]:
            self.assertTrue(res["url"].startswith("https://") or res["url"].startswith("/"))

        # Reject missing last_reviewed or missing outcomes_disclaimer
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad_founder.json"
            bad_payload = dict(guide)
            bad_payload["outcomes_disclaimer"] = "Guaranteed startup success."
            bad.write_text(json.dumps(bad_payload))
            with self.assertRaises(FounderPathDataError):
                load_founder_path_guide(bad)

    def test_decision_checklist_can_be_ticked_and_saved_per_student_or_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "founder_checklist.db")

            initial = get_founder_path_state(student_id="stu_fp_1", db_path=db_path)
            self.assertEqual(initial["checked_count"], 0)
            self.assertEqual(initial["preferred_path"], "undecided")

            saved = save_founder_path_checklist_progress(
                ["val_interviews", "campus_policy_checked", "unknown_ignored"],
                preferred_path="hybrid",
                student_id="stu_fp_1",
                db_path=db_path,
            )
            self.assertEqual(saved["checked_ids"], ["campus_policy_checked", "val_interviews"])
            self.assertEqual(saved["checked_count"], 2)
            self.assertEqual(saved["preferred_path"], "hybrid")

            reloaded = get_founder_path_state(student_id="stu_fp_1", db_path=db_path)
            self.assertEqual(reloaded["checked_ids"], ["campus_policy_checked", "val_interviews"])
            self.assertEqual(reloaded["preferred_path"], "hybrid")

            # Session fallback for anonymous users
            sess = {}
            sess_saved = save_founder_path_checklist_progress(
                ["funding_runway"],
                preferred_path="placement",
                session_store=sess,
            )
            self.assertEqual(sess_saved["checked_ids"], ["funding_runway"])
            self.assertEqual(get_founder_path_state(session_store=sess)["preferred_path"], "placement")

    def test_template_blueprint_and_navigation_wiring(self):
        html = (REPO_ROOT / "templates" / "founder_path.html").read_text(encoding="utf-8")
        soup = BeautifulSoup(html, "html.parser")
        self.assertIsNotNone(soup.find(id="founderLastReviewedBadge"))
        self.assertIsNotNone(soup.find(id="outcomesVaryNotice"))
        self.assertIsNotNone(soup.find(id="founderDecisionChecklistCard"))
        self.assertIsNotNone(soup.find(id="campusResourcesCard"))
        self.assertIsNotNone(soup.find(id="founderPlacementComparisonTable"))
        self.assertIn("/api/founder-path/checklist", html)

        bp_src = (REPO_ROOT / "blueprints" / "founder_path.py").read_text(encoding="utf-8")
        ast.parse(bp_src)
        routes_init = (REPO_ROOT / "routes" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("founder_path_bp", routes_init)
        index_html = (REPO_ROOT / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertIn("/founder-path", index_html)

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_founder_path_routes_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "flask_founder.db")
            with patch.object(config.Config, "DATABASE_PATH", db_path, create=True):
                app.config["TESTING"] = True
                client = app.test_client()

                r_page = client.get("/founder-path")
                self.assertEqual(r_page.status_code, 200)
                body = r_page.get_data(as_text=True)
                self.assertIn("Outcomes vary", body)
                self.assertIn("Last reviewed:", body)

                r_save = client.post(
                    "/api/founder-path/checklist",
                    json={"checked_ids": ["val_interviews", "funding_runway"], "preferred_path": "hybrid"},
                )
                self.assertEqual(r_save.status_code, 200)
                st = json.loads(r_save.data)["checklist_state"]
                self.assertEqual(st["checked_count"], 2)
                self.assertEqual(st["preferred_path"], "hybrid")


if __name__ == "__main__":
    unittest.main()
