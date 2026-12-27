"""
Tests for Issue #2429: Language & English Test Proficiency Checker.
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.language_proficiency_checker import (
    RECOMMENDED_FORMAT_GUIDE,
    SAMPLE_VAGUE_RESUME,
    check_language_proficiency,
    extract_languages_section,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestLanguageChecker2429(unittest.TestCase):
    def test_vague_proficiency_claims_produce_flags_with_example_rewrites(self):
        resume = """
Alex Doe
SKILLS
Python, SQL
LANGUAGES
English - Fluent
Hindi - Good
German - Basic working knowledge
"""
        res = check_language_proficiency(resume, reference_year=2026)
        self.assertTrue(res["section_detected"])
        self.assertFalse(res["passed"])
        self.assertEqual(res["flag_count"], 3)
        for flag in res["flags"]:
            self.assertEqual(flag["kind"], "vague_proficiency")
            self.assertTrue(flag["example_rewrite"])
            self.assertIn("CEFR", flag["example_rewrite"])
        self.assertEqual(len(res["copyable_rewrites"]), 3)

        # Bare language list without any scale is also flagged
        bare_resume = "LANGUAGES KNOWN: English, Tamil, Spanish\nEDUCATION\nB.Tech CS"
        bare_res = check_language_proficiency(bare_resume, reference_year=2026)
        self.assertFalse(bare_res["passed"])
        self.assertEqual(bare_res["flag_count"], 3)
        self.assertTrue(all(f["kind"] == "missing_scale" for f in bare_res["flags"]))

    def test_clear_formats_are_not_flagged(self):
        clear_resume = """
Priya Sharma
SKILLS
Java, Spring, PostgreSQL

LANGUAGES
English — CEFR C1 (IELTS 7.5, 2025)
Hindi — Native
German — CEFR B1
Japanese — JLPT N3

CERTIFICATIONS
TOEFL iBT 108 (2025)
Duolingo English Test 135 (2026)
"""
        lines = extract_languages_section(clear_resume)
        self.assertGreaterEqual(len(lines), 5)

        res = check_language_proficiency(clear_resume, reference_year=2026)
        self.assertTrue(res["section_detected"])
        self.assertTrue(res["passed"], f"Unexpected flags: {res['flags']}")
        self.assertEqual(res["flag_count"], 0)
        self.assertEqual(res["flags"], [])

    def test_expired_and_unverifiable_test_claims_are_warned(self):
        test_issues_resume = """
LANGUAGES & TESTS
IELTS 7.5 (2021)
TOEFL iBT qualified
PTE Academic 74
IELTS 11.5 (2025)
"""
        res = check_language_proficiency(test_issues_resume, reference_year=2026)
        self.assertFalse(res["passed"])
        kinds = [f["kind"] for f in res["flags"]]
        self.assertIn("expired_test", kinds)
        self.assertEqual(kinds.count("unverifiable_test"), 3)

        expired = [f for f in res["flags"] if f["kind"] == "expired_test"][0]
        self.assertIn("2021", expired["message"])
        self.assertIn("expired", expired["message"].lower())
        self.assertTrue(expired["example_rewrite"])

    def test_fluent_paired_with_valid_score_and_year_or_empty_resume(self):
        paired = "LANGUAGES\nEnglish — Fluent (IELTS 7.5, 2025)\nHindi — Native\n"
        paired_res = check_language_proficiency(paired, reference_year=2026)
        self.assertTrue(paired_res["passed"])
        self.assertEqual(paired_res["flag_count"], 0)

        no_section = "Aarav\nSKILLS\nPython, Docker\nEDUCATION\nB.Tech CS"
        empty_res = check_language_proficiency(no_section, reference_year=2026)
        self.assertFalse(empty_res["section_detected"])
        self.assertTrue(empty_res["passed"])
        self.assertEqual(empty_res["flag_count"], 0)

    def test_template_renders_copy_buttons_and_passes_wiring_audit(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "language_checker.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        result = check_language_proficiency(SAMPLE_VAGUE_RESUME, reference_year=2026)
        env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")), autoescape=True)
        env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
        env.globals["csrf_token"] = lambda: "test-csrf"
        rendered = env.get_template("language_checker.html").render(
            sample_resume=SAMPLE_VAGUE_RESUME,
            recommended_format=RECOMMENDED_FORMAT_GUIDE,
            result=result,
            request=type("Req", (), {"path": "/language-check"})(),
            session={},
        )
        self.assertIn("Language &amp; English Test Proficiency Checker", rendered)
        self.assertIn("copy-suggestion-btn", rendered)
        self.assertIn("execCommand", rendered)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_work_when_flask_installed(self):
        from routes import create_app

        app = create_app()
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
        with app.test_client() as client:
            self.assertEqual(client.get("/language-check").status_code, 200)
            r_api = client.post(
                "/api/language-check/analyze",
                json={"resume_text": "LANGUAGES\nEnglish - Fluent"},
            )
            self.assertEqual(r_api.status_code, 200)
            self.assertFalse(r_api.get_json()["passed"])


if __name__ == "__main__":
    unittest.main()
