"""
Tests for Issue #2434: Freelance & Side-Project Resume Experience Guide.
"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.ats_score_service import score_experience
from utils.freelance_guide_service import (
    DATA_FILE_PATH,
    GUIDE_ROUTE_PATH,
    FreelanceGuideError,
    format_freelance_resume_entry,
    get_safety_checklist_state,
    load_freelance_guide,
    save_safety_checklist_progress,
)
from utils.no_experience_guidance import build_no_experience_guidance

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestFreelanceGuide2434(unittest.TestCase):
    def test_guide_data_file_contains_sections_worked_example_and_safety_checklist(self):
        self.assertTrue(DATA_FILE_PATH.is_file())
        guide = load_freelance_guide()
        date.fromisoformat(guide["last_reviewed"])

        section_ids = {s["id"] for s in guide["guide_sections"]}
        self.assertEqual(
            section_ids,
            {"finding_clients", "pricing", "contracts", "delivery"},
        )
        for sec in guide["guide_sections"]:
            self.assertGreaterEqual(len(sec["action_steps"]), 3)
            self.assertTrue(sec["pitfall_to_avoid"])

        tpl = guide["resume_template"]
        self.assertIn("FREELANCE", tpl["section_heading"].upper())
        self.assertTrue(tpl["entry_header_format"])
        worked = tpl["worked_example"]
        self.assertTrue(worked["scenario"])
        self.assertTrue(worked["role_header"])
        self.assertGreaterEqual(len(worked["before_weak_bullets"]), 1)
        self.assertGreaterEqual(len(worked["after_strong_bullets"]), 2)

        safety = guide["safety_advice"]
        self.assertIn("unpaid", safety["title"].lower())
        self.assertTrue(safety["unpaid_test_work_policy"])
        self.assertGreaterEqual(len(safety["red_flags"]), 4)

        checklist = guide["safety_checklist"]
        self.assertGreaterEqual(len(checklist), 5)
        labels_joined = " ".join(item["label"].lower() for item in checklist)
        self.assertIn("unpaid", labels_joined)

    def test_format_freelance_resume_entry_builds_outcome_bullet(self):
        res = format_freelance_resume_entry(
            role_title="Freelance Web Developer",
            client_context="Campus Dental Clinic",
            duration="Jun 2026 - Jul 2026",
            deliverable="patient slot-booking portal",
            tech_stack="Python, Flask, SQLite",
            outcome="serving 200+ monthly appointments and cutting phone scheduling by 4 hrs/week",
        )
        self.assertIn("Freelance Web Developer (Freelance) | Campus Dental Clinic | Jun 2026 - Jul 2026", res["header"])
        self.assertIn("(Python, Flask, SQLite)", res["bullet"])
        self.assertTrue(res["has_verified_outcome"])
        self.assertIn("- ", res["formatted_block"])

        with self.assertRaises(FreelanceGuideError) as ctx:
            format_freelance_resume_entry(
                role_title="",
                client_context="Clinic",
                duration="2026",
                deliverable="Portal",
            )
        self.assertEqual(ctx.exception.status_code, 400)

    def test_safety_checklist_progress_persists_across_session_and_sqlite(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "freelance_chk.db")

            session_store: dict = {}
            sess_state = save_safety_checklist_progress(
                checked_ids=["sc_written_scope", "sc_bounded_test_task", "invalid_ignored"],
                student_id=None,
                session_store=session_store,
                db_path=db_path,
            )
            self.assertEqual(sess_state["completed_count"], 2)
            self.assertEqual(set(sess_state["checked_ids"]), {"sc_written_scope", "sc_bounded_test_task"})

            # DB persistence for signed-in student
            save_safety_checklist_progress(
                checked_ids=["sc_no_fee_to_work", "sc_upfront_milestone"],
                student_id="stu_42",
                db_path=db_path,
            )
            reloaded = get_safety_checklist_state(student_id="stu_42", db_path=db_path)
            self.assertEqual(reloaded["completed_count"], 2)
            checked_map = {item["id"]: item["checked"] for item in reloaded["safety_checklist"]}
            self.assertTrue(checked_map["sc_no_fee_to_work"])
            self.assertFalse(checked_map["sc_written_scope"])

    def test_existing_resume_suggestions_link_to_freelance_guide(self):
        no_exp_resume = (
            "Priya Student\npriya@example.edu\n\nSkills\nPython, SQL\n\n"
            "Projects\nTracker App - Built Flask tracker\n\nEducation\nB.Tech CS (2026)\n"
        )
        guidance = build_no_experience_guidance(no_exp_resume)
        self.assertEqual(guidance["freelance_guide_url"], GUIDE_ROUTE_PATH)
        self.assertTrue(guidance["freelance_guide_label"])

        exp_eval = score_experience("", no_exp_resume)
        self.assertEqual(exp_eval["guide_url"], GUIDE_ROUTE_PATH)
        self.assertIn("freelance", exp_eval["suggestion"].lower())

        dashboard_html = (REPO_ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("/freelance-guide", dashboard_html)
        self.assertIn("btnNoExpFreelanceGuideLink", dashboard_html)

    def test_template_renders_and_passes_wiring_audit(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "freelance_guide.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        with tempfile.TemporaryDirectory() as tmp:
            state = get_safety_checklist_state(db_path=str(Path(tmp) / "tpl.db"))
            env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")), autoescape=True)
            env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
            env.globals["csrf_token"] = lambda: "test-csrf"
            rendered = env.get_template("freelance_guide.html").render(
                state=state,
                request=type("Req", (), {"path": "/freelance-guide"})(),
                session={},
            )
            self.assertIn("Turn Freelance Work &amp; Side Projects into Resume Experience", rendered)
            self.assertIn("Freelance Full-Stack Developer | Local Test-Prep Coaching Centre", rendered)
            self.assertIn("Client Work Safety Checklist", rendered)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_work_when_flask_installed(self):
        import config
        from routes import create_app

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "flask_fg.db")
            orig_db = config.Config.DATABASE_PATH
            config.Config.DATABASE_PATH = db_path
            try:
                app = create_app()
                app.config["TESTING"] = True
                app.config["WTF_CSRF_ENABLED"] = False
                with app.test_client() as client:
                    self.assertEqual(client.get("/freelance-guide").status_code, 200)
                    r_api = client.get("/api/freelance-guide")
                    self.assertEqual(r_api.status_code, 200)
                    self.assertIn("resume_template", r_api.get_json()["guide"])
            finally:
                config.Config.DATABASE_PATH = orig_db


if __name__ == "__main__":
    unittest.main()
