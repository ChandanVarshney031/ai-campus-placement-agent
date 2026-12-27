"""
Tests for Issue #2433: Startup Hiring, Equity & Offer Evaluation Guide.
"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.startup_hiring_service import (
    DATA_FILE_PATH,
    OUTREACH_GENERATOR_URL,
    StartupHiringGuideError,
    get_startup_offer_checklist_state,
    load_startup_hiring_guide,
    save_startup_offer_checklist_progress,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestStartupHiring2433(unittest.TestCase):
    def test_guide_covers_four_topics_with_examples_and_last_reviewed_date(self):
        self.assertTrue(DATA_FILE_PATH.is_file())
        guide = load_startup_hiring_guide()

        parsed_date = date.fromisoformat(guide["last_reviewed"])
        self.assertIsNotNone(parsed_date)

        topic_ids = {t["id"] for t in guide["topics"]}
        self.assertEqual(
            topic_ids,
            {"portfolio_focus", "take_home_tasks", "equity_basics", "cold_outreach"},
        )
        for topic in guide["topics"]:
            self.assertGreaterEqual(len(topic["key_points"]), 3)
            self.assertTrue(topic["example"]["title"])
            self.assertTrue(topic["example"]["good"])

        cold_topic = next(t for t in guide["topics"] if t["id"] == "cold_outreach")
        self.assertEqual(cold_topic["cta_url"], OUTREACH_GENERATOR_URL)
        self.assertEqual(guide["outreach_generator_url"], OUTREACH_GENERATOR_URL)

        categories = {c["category"].lower() for c in guide["offer_checklist"]}
        self.assertTrue({"funding", "team", "runway"}.issubset(categories))

    def test_offer_checklist_can_be_ticked_and_saved_across_sqlite_and_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "startup_chk.db")

            session_store: dict = {}
            sess_state = save_startup_offer_checklist_progress(
                checked_ids=["chk_runway", "chk_funding", "unknown_item"],
                student_id=None,
                session_store=session_store,
                db_path=db_path,
            )
            self.assertEqual(sess_state["completed_count"], 2)
            self.assertEqual(set(sess_state["checked_ids"]), {"chk_runway", "chk_funding"})

            # Persist for signed-in student and reload
            save_startup_offer_checklist_progress(
                checked_ids=["chk_team", "chk_equity_terms", "chk_runway"],
                student_id="stu_90",
                db_path=db_path,
            )
            reloaded = get_startup_offer_checklist_state(student_id="stu_90", db_path=db_path)
            self.assertEqual(reloaded["completed_count"], 3)
            checked_map = {item["id"]: item["checked"] for item in reloaded["offer_checklist"]}
            self.assertTrue(checked_map["chk_runway"])
            self.assertTrue(checked_map["chk_team"])
            self.assertTrue(checked_map["chk_equity_terms"])
            self.assertFalse(checked_map["chk_funding"])

            with self.assertRaises(StartupHiringGuideError) as ctx:
                save_startup_offer_checklist_progress(
                    checked_ids="chk_runway",  # type: ignore[arg-type]
                    student_id="stu_90",
                    db_path=db_path,
                )
            self.assertEqual(ctx.exception.status_code, 400)

    def test_template_renders_outreach_links_and_passes_wiring_audit(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "startup_hiring.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        # Confirm outreach generator blueprint exists for OUTREACH_GENERATOR_URL
        outreach_bp_src = (REPO_ROOT / "blueprints" / "outreach_writer.py").read_text(encoding="utf-8")
        self.assertIn('"/outreach-writer"', outreach_bp_src)

        with tempfile.TemporaryDirectory() as tmp:
            state = get_startup_offer_checklist_state(db_path=str(Path(tmp) / "tpl.db"))
            env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")), autoescape=True)
            env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
            env.globals["csrf_token"] = lambda: "test-csrf"
            rendered = env.get_template("startup_hiring.html").render(
                state=state,
                request=type("Req", (), {"path": "/startup-hiring"})(),
                session={},
            )
            self.assertIn("Last reviewed: " + state["guide"]["last_reviewed"], rendered)
            self.assertIn('href="/outreach-writer"', rendered)
            self.assertIn("Startup Offer Evaluation Checklist", rendered)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_work_when_flask_installed(self):
        import config
        from routes import create_app

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "flask_startup.db")
            orig_db = config.Config.DATABASE_PATH
            config.Config.DATABASE_PATH = db_path
            try:
                app = create_app()
                app.config["TESTING"] = True
                app.config["WTF_CSRF_ENABLED"] = False
                with app.test_client() as client:
                    self.assertEqual(client.get("/startup-hiring").status_code, 200)
                    r_save = client.post(
                        "/api/startup-hiring/checklist",
                        json={"checked_ids": ["chk_runway", "chk_team"]},
                    )
                    self.assertEqual(r_save.status_code, 200)
                    self.assertEqual(r_save.get_json()["completed_count"], 2)
            finally:
                config.Config.DATABASE_PATH = orig_db


if __name__ == "__main__":
    unittest.main()
