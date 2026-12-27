"""Unit & integration tests for LinkedIn Photo & Banner Guidelines (#2721)."""

import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

import config
from utils.linkedin_visual_guide_service import (
    DATA_FILE_PATH,
    LinkedInVisualGuideDataError,
    get_linkedin_visual_checklist_state,
    load_linkedin_visual_guide,
    save_linkedin_visual_checklist_progress,
)

try:
    from app import app

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestLinkedInVisualGuide2721(unittest.TestCase):
    def test_data_file_has_last_reviewed_date_guidelines_examples_and_no_upload(self):
        guide = load_linkedin_visual_guide(DATA_FILE_PATH)
        self.assertRegex(guide["last_reviewed"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertFalse(guide["requires_image_upload"])

        section_ids = {s["id"] for s in guide["sections"]}
        self.assertEqual(section_ids, {"framing", "background", "attire", "banner"})

        for sec in guide["sections"]:
            self.assertGreaterEqual(len(sec["guidelines"]), 3)
            self.assertTrue(sec["good_example"])
            self.assertTrue(sec["poor_example"])

        self.assertGreaterEqual(len(guide["checklist"]), 8)

        # Validation rejects missing last_reviewed
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_path = Path(tmpdir) / "bad_guide.json"
            bad_path.write_text(json.dumps({"sections": guide["sections"], "checklist": guide["checklist"]}))
            with self.assertRaises(LinkedInVisualGuideDataError):
                load_linkedin_visual_guide(bad_path)

    def test_checklist_tick_and_persistence_in_sqlite_and_session(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "linkedin_guide.db")

            initial = get_linkedin_visual_checklist_state(student_id="stu_2721", db_path=db_path)
            self.assertEqual(initial["checked_count"], 0)

            saved = save_linkedin_visual_checklist_progress(
                ["frame_head_shoulders", "banner_safe_zone", "unknown_ignored_id"],
                student_id="stu_2721",
                db_path=db_path,
            )
            self.assertEqual(saved["checked_ids"], ["banner_safe_zone", "frame_head_shoulders"])
            self.assertEqual(saved["checked_count"], 2)

            # Re-read in a fresh call confirms persistence
            reloaded = get_linkedin_visual_checklist_state(student_id="stu_2721", db_path=db_path)
            self.assertEqual(reloaded["checked_ids"], ["banner_safe_zone", "frame_head_shoulders"])

            # Anonymous session store fallback also persists
            sess = {}
            sess_saved = save_linkedin_visual_checklist_progress(
                ["attire_role_fit"],
                session_store=sess,
            )
            self.assertEqual(sess_saved["checked_ids"], ["attire_role_fit"])
            sess_reloaded = get_linkedin_visual_checklist_state(session_store=sess)
            self.assertEqual(sess_reloaded["checked_ids"], ["attire_role_fit"])

    def test_templates_avoid_image_upload_and_analyzer_links_to_guide(self):
        analyzer_html = (REPO_ROOT / "templates" / "linkedin_analyzer.html").read_text(encoding="utf-8")
        analyzer_soup = BeautifulSoup(analyzer_html, "html.parser")
        links = [a.get("href") for a in analyzer_soup.find_all("a")]
        self.assertIn("/linkedin-visual-guide", links)

        guide_html = (REPO_ROOT / "templates" / "linkedin_visual_guide.html").read_text(encoding="utf-8")
        guide_soup = BeautifulSoup(guide_html, "html.parser")
        # Strictly zero file upload inputs
        file_inputs = guide_soup.find_all("input", attrs={"type": "file"})
        self.assertEqual(file_inputs, [])
        self.assertIn("last_reviewed", guide_html)
        self.assertIn("/api/linkedin-visual-guide/checklist", guide_html)
        self.assertIsNotNone(guide_soup.find(id="linkedinVisualChecklistCard"))

        bp_src = (REPO_ROOT / "blueprints" / "linkedin_visual_guide.py").read_text(encoding="utf-8")
        ast.parse(bp_src)
        routes_init = (REPO_ROOT / "routes" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("linkedin_visual_guide_bp", routes_init)

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_routes_and_checklist_save_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "app_visual_guide.db")
            with patch.object(config.Config, "DATABASE_PATH", db_path, create=True):
                app.config["TESTING"] = True
                client = app.test_client()

                r_analyzer = client.get("/linkedin-analyzer")
                self.assertEqual(r_analyzer.status_code, 200)
                self.assertIn("/linkedin-visual-guide", r_analyzer.get_data(as_text=True))

                r_guide = client.get("/linkedin-visual-guide")
                self.assertEqual(r_guide.status_code, 200)
                html = r_guide.get_data(as_text=True)
                self.assertIn("Last reviewed:", html)
                self.assertNotIn('type="file"', html)

                r_save = client.post(
                    "/api/linkedin-visual-guide/checklist",
                    json={"checked_ids": ["frame_head_shoulders", "attire_no_logos"]},
                )
                self.assertEqual(r_save.status_code, 200)
                st = json.loads(r_save.data)["checklist_state"]
                self.assertEqual(st["checked_count"], 2)


if __name__ == "__main__":
    unittest.main()
