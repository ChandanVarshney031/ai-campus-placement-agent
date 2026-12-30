"""
Tests for Issue #2316: AI Limitations Page, Result/Report Advisory Notices,
Accessible Layout, and Zero-Resume-PII GitHub Problem Reporting Links.
"""

import re
import sys
import types
import unittest
import urllib.parse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

if "dotenv" not in sys.modules:
    try:
        import dotenv  # noqa: F401
    except ImportError:
        _mod = types.ModuleType("dotenv")
        _mod.load_dotenv = lambda *a, **k: False
        sys.modules["dotenv"] = _mod

from utils.ai_disclaimer_service import (  # noqa: E402
    LIMITATIONS_SHORT_NOTICE,
    build_report_problem_issue_url,
    get_limitations_content,
)
from utils.analysis_export_service import export_analysis_to_markdown  # noqa: E402

try:
    import flask as _flask  # noqa: F401
    from app import app as flask_app

    _HAS_FLASK_APP = True
except (ImportError, SyntaxError):
    flask_app = None
    _HAS_FLASK_APP = False


class TestAiLimitationsAdvisory2316(unittest.TestCase):
    def test_limitations_content_explains_scores_failures_and_variability(self) -> None:
        content = get_limitations_content()
        self.assertEqual(content["short_notice"], LIMITATIONS_SHORT_NOTICE)

        score_names = " ".join(item["name"] for item in content["score_meanings"])
        score_desc = " ".join(item["description"] for item in content["score_meanings"]).lower()
        self.assertIn("ATS", score_names)
        self.assertIn("Role Match", score_names)
        self.assertIn("practice indicator", score_desc)

        failures_text = " ".join(content["failure_cases"]).lower()
        self.assertIn("multi-column", failures_text)
        self.assertIn("image-only", failures_text)

        variability_text = " ".join(content["variability_reasons"]).lower()
        self.assertIn("vary", variability_text)

    def test_report_problem_url_uses_bug_template_and_excludes_resume_content(self) -> None:
        url = build_report_problem_issue_url(
            page_name="dashboard",
            company_name="Acme Corp",
            target_role="Software Engineer",
            analysis_id="ana_12345",
        )
        parsed = urllib.parse.urlparse(url)
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "github.com")
        self.assertTrue(parsed.path.endswith("/issues/new"))

        qs = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(qs.get("template"), ["bug_report.md"])
        self.assertEqual(qs.get("labels"), ["bug"])
        self.assertIn("Feedback", qs["title"][0])
        body = qs["body"][0]
        self.assertIn("## Bug Description", body)
        self.assertIn("ana_12345", body)
        self.assertIn("Do not paste private resume text", body)

        # Even if caller accidentally passes PII/API key inside optional params, it must be scrubbed
        leaky_url = build_report_problem_issue_url(
            page_name="dashboard",
            company_name="student.private@college.edu AIzaSySecretKey1234567890ABCDEFGHI",
            target_role="+91 9876543210",
            analysis_id="ana_99",
        )
        self.assertNotIn("student.private@college.edu", leaky_url)
        self.assertNotIn("AIzaSySecretKey", leaky_url)
        self.assertNotIn("9876543210", leaky_url)

    def test_result_templates_and_partial_include_accessible_non_obscuring_notice(self) -> None:
        partial = (REPO_ROOT / "templates" / "_ai_advisory_notice.html").read_text(encoding="utf-8")
        self.assertIn('role="note"', partial)
        self.assertIn('href="/limitations"', partial)
        self.assertIn("Report a problem", partial)
        self.assertIn('rel="noopener noreferrer"', partial)
        # Must remain inline in flow, never a fixed/blocking overlay
        self.assertNotIn("position: fixed", partial)
        self.assertNotIn("fixed-top", partial)
        self.assertNotIn("fixed-bottom", partial)

        for tpl_name in ("dashboard.html", "shared_report_view.html", "compare_analyses.html"):
            tpl = (REPO_ROOT / "templates" / tpl_name).read_text(encoding="utf-8")
            self.assertIn("_ai_advisory_notice.html", tpl, f"Missing advisory notice include in {tpl_name}")

        placement_report = (REPO_ROOT / "templates" / "placement_report.html").read_text(encoding="utf-8")
        self.assertIn('role="note"', placement_report)
        self.assertIn('href="/limitations"', placement_report)
        self.assertIn("Report a problem", placement_report)

        base_html = (REPO_ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('href="/limitations"', base_html)

    def test_limitations_template_and_route_wiring(self) -> None:
        lim_html = (REPO_ROOT / "templates" / "limitations.html").read_text(encoding="utf-8")
        base_html = (REPO_ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        combined_lim_html = lim_html + ("\n" + base_html if '{% extends "base.html" %}' in lim_html else "")
        self.assertIn('href="#main-content"', combined_lim_html)
        self.assertIn("<h1", lim_html)
        self.assertIn("What the Scores Mean", lim_html)
        self.assertIn("Common Failure Cases", lim_html)
        self.assertIn("Why Results Can Vary", lim_html)
        self.assertIn("Report a problem", lim_html)
        self.assertIn('integrity="sha384-', combined_lim_html)

        routes_analysis = (REPO_ROOT / "routes" / "analysis.py").read_text(encoding="utf-8")
        self.assertIn('@analysis_bp.route("/limitations"', routes_analysis)

        routes_init = (REPO_ROOT / "routes" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn('"limitations_page"', routes_init)
        self.assertIn("build_report_problem_url", routes_init)

    def test_markdown_report_export_includes_advisory_and_sanitized_issue_link(self) -> None:
        secret_resume = "PRIVATE_CANDIDATE_RESUME_TEXT_NEVER_IN_ISSUE_LINK"
        sample_record = {
            "id": "ana_export_2316",
            "analysis_id": "ana_export_2316",
            "company_name": "ExampleTech",
            "resume_filename": "resume.pdf",
            "resume_text": secret_resume,
            "created_at": "2026-12-20T09:00:00Z",
            "results": {
                "resume_analysis": {"ats_score": 82, "summary": "Solid backend resume."},
                "job_match": {"match_percentage": 76, "matched_skills": ["Python"], "missing_skills": []},
                "skill_gap": [],
                "learning_roadmap": [],
            },
        }
        md = export_analysis_to_markdown(sample_record)
        self.assertIn(LIMITATIONS_SHORT_NOTICE, md)
        self.assertIn("/limitations", md)
        self.assertIn("Report a problem", md)
        self.assertIn("template=bug_report.md", md)

        # Ensure the GitHub URL itself never leaks resume_text
        urls = re.findall(r"https://github\.com/[^\s)]+", md)
        self.assertEqual(len(urls), 1)
        self.assertNotIn(secret_resume, urls[0])

    @unittest.skipUnless(_HAS_FLASK_APP, "Flask runtime not installed in system Python")
    def test_limitations_route_renders_200(self) -> None:
        flask_app.config["TESTING"] = True
        with flask_app.test_client() as client:
            resp = client.get("/limitations")
            self.assertEqual(resp.status_code, 200)
            html_body = resp.get_data(as_text=True)
            self.assertIn("What the Scores Mean", html_body)
            self.assertIn("Report a problem", html_body)


if __name__ == "__main__":
    unittest.main()
