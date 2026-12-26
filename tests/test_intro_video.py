"""
Tests for Issue #2428: 30-60s Intro Video Script & Teleprompter Rehearsal.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.intro_video_service import (
    ALLOWED_DURATIONS,
    DELIVERY_CHECKLIST,
    IntroVideoError,
    generate_intro_video_outline,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestIntroVideo2428(unittest.TestCase):
    def test_script_outline_generated_from_saved_resume_with_four_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "intro_saved.db")
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE student_profiles (
                    student_id TEXT PRIMARY KEY,
                    full_name TEXT,
                    department TEXT,
                    grad_year INTEGER,
                    target_role TEXT,
                    target_company TEXT,
                    skills_json TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE analyses (
                    id TEXT PRIMARY KEY,
                    company_name TEXT,
                    target_role TEXT,
                    results_json TEXT,
                    student_id TEXT,
                    created_at TEXT
                )
                """
            )
            conn.execute(
                """
                INSERT INTO student_profiles VALUES (
                    'stu_1', 'Meera Rao', 'Computer Science', 2026,
                    'Backend Engineer', 'Razorpay', '["Python", "Flask", "PostgreSQL"]'
                )
                """
            )
            conn.execute(
                """
                INSERT INTO analyses VALUES (
                    'an_1', 'Razorpay', 'Backend Engineer', ?, 'stu_1', '2026-12-01T10:00:00+00:00'
                )
                """,
                (
                    json.dumps(
                        {
                            "extracted_resume_text": (
                                "Meera Rao\nB.Tech Computer Science\nProjects\n"
                                "- Built an idempotent campus payment simulator in Flask handling 500 req/s."
                            )
                        }
                    ),
                ),
            )
            conn.commit()
            conn.close()

            outline = generate_intro_video_outline(
                student_id="stu_1",
                duration_seconds=60,
                db_path=db_path,
            )
            self.assertEqual(outline["source"], "saved_resume")
            self.assertTrue(outline["has_saved_resume"])
            self.assertEqual(outline["duration_seconds"], 60)

            sections = outline["sections"]
            self.assertEqual(set(sections.keys()), {"name", "background", "strength", "goal"})
            self.assertIn("Meera Rao", sections["name"])
            self.assertIn("Computer Science", sections["background"])
            self.assertIn("Python", sections["strength"])
            self.assertIn("Razorpay", sections["goal"])
            self.assertIn("Backend Engineer", sections["goal"])
            self.assertGreater(outline["word_count"], 25)

    def test_duration_validation_and_delivery_checklist_categories(self):
        for sec in ALLOWED_DURATIONS:
            res = generate_intro_video_outline(duration_seconds=sec)
            self.assertEqual(res["duration_seconds"], sec)

        for invalid in (15, 29, 61, 120, "abc"):
            with self.assertRaises(IntroVideoError) as ctx:
                generate_intro_video_outline(duration_seconds=invalid)
            self.assertEqual(ctx.exception.status_code, 400)

        categories = {item["category"].lower() for item in DELIVERY_CHECKLIST}
        self.assertEqual(categories, {"framing", "lighting", "audio"})

    def test_template_has_editable_sections_timer_controls_no_upload_and_camera_fallback(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "intro_video.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        bp_src = (REPO_ROOT / "blueprints" / "intro_video.py").read_text(encoding="utf-8")
        self.assertNotIn("request.files", bp_src)
        self.assertNotIn('"/api/intro-video/upload"', bp_src)
        self.assertNotIn(".save(", bp_src)

        tpl_src = (REPO_ROOT / "templates" / "intro_video.html").read_text(encoding="utf-8")
        self.assertIn("btnTimerStart", tpl_src)
        self.assertIn("btnTimerPause", tpl_src)
        self.assertIn("btnTimerReset", tpl_src)
        self.assertIn("videoDurationSelect", tpl_src)
        self.assertIn("cameraFallbackNotice", tpl_src)
        self.assertIn("URL.createObjectURL", tpl_src)
        self.assertNotIn("FormData", tpl_src)

        outline = generate_intro_video_outline(duration_seconds=45)
        env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")), autoescape=True)
        env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
        env.globals["csrf_token"] = lambda: "test-csrf"
        rendered = env.get_template("intro_video.html").render(
            outline=outline,
            allowed_durations=ALLOWED_DURATIONS,
            delivery_checklist=DELIVERY_CHECKLIST,
            request=type("Req", (), {"path": "/intro-video"})(),
            session={},
        )
        self.assertIn("00:45", rendered)
        self.assertIn("secNameInput", rendered)
        self.assertIn("secBackgroundInput", rendered)
        self.assertIn("secStrengthInput", rendered)
        self.assertIn("secGoalInput", rendered)
        self.assertIn("Framing, Lighting &amp; Audio Checklist", rendered)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_work_when_flask_installed(self):
        from routes import create_app

        app = create_app()
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
        with app.test_client() as client:
            self.assertEqual(client.get("/intro-video?duration=30").status_code, 200)
            r_gen = client.post(
                "/api/intro-video/generate",
                json={"duration_seconds": 30, "full_name": "Kiran", "target_role": "SDE"},
            )
            self.assertEqual(r_gen.status_code, 200)
            self.assertEqual(r_gen.get_json()["duration_seconds"], 30)


if __name__ == "__main__":
    unittest.main()
