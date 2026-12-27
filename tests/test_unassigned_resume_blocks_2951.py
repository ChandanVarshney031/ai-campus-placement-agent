"""Tests for Issue #2951: Collect and safely display unassigned / unrecognised resume text blocks."""

import ast
import html as html_lib
import importlib.util
from pathlib import Path
import re
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.unassigned_blocks_service import (
    UNASSIGNED_EXPLANATION,
    extract_unassigned_resume_blocks,
)

JINJA2_AVAILABLE = importlib.util.find_spec("jinja2") is not None


class TestUnassignedResumeBlocksExtraction(unittest.TestCase):
    def test_collects_unrecognised_headings_into_unassigned_blocks(self):
        resume_with_unusual_headings = """
Jane Doe
jane@example.com | +91 9876543210

EDUCATION
B.Tech Computer Science, NIT Trichy (2022 - 2026)

OPEN SOURCE & COMMUNITY WORK
Maintained a Python CLI utility with 400+ GitHub stars.
Organized Campus Hack 2025 for 300 student builders.

TECHNICAL SKILLS
Python, Flask, PostgreSQL, Docker

## Side Quests & Experiments
- Built an offline markdown quiz runner in Rust.
"""
        result = extract_unassigned_resume_blocks(resume_with_unusual_headings)
        self.assertTrue(result["has_unassigned"])
        self.assertEqual(result["count"], 2)
        self.assertTrue(result["deterministic_only"])
        self.assertFalse(result["ai_reused"])
        self.assertEqual(result["explanation"], UNASSIGNED_EXPLANATION)

        headings = [b["heading"] for b in result["blocks"]]
        self.assertEqual(headings, ["OPEN SOURCE & COMMUNITY WORK", "Side Quests & Experiments"])
        self.assertIn("400+ GitHub stars", result["blocks"][0]["text"])
        self.assertIn("offline markdown quiz runner", result["blocks"][1]["text"])
        self.assertNotIn("Python, Flask", result["blocks"][0]["text"])
        self.assertNotIn("NIT Trichy", result["blocks"][0]["text"])

    def test_returns_empty_when_all_headings_are_recognised(self):
        standard_resume = """
Samira Patel
samira.patel@example.com

Summary
Backend engineering graduate focusing on Python APIs and distributed caches.

Academic Credentials
B.Tech Computer Science, State University (2026)

Work History
Software Engineering Intern at FinGrid Labs (2025)
- Built REST endpoints in Flask and PostgreSQL.

Selected Projects
Distributed Queue Monitor
- Tracked background worker retries across nodes.

Technical Skills
Python, Flask, SQL, Redis, Docker

Certifications
AWS Certified Cloud Practitioner, 2025
"""
        result = extract_unassigned_resume_blocks(standard_resume)
        self.assertFalse(result["has_unassigned"])
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["blocks"], [])
        self.assertEqual(result["explanation"], "")

    def test_handles_two_column_pipe_layout_with_unrecognised_sidebar_section(self):
        two_col_resume = """
Alex Verma              | L A N G U A G E S
alex@example.com        | English (C2), Hindi (Native)
EDUCATION               | I N T E R E S T S
B.Tech IT, Pune (2026)  | Chess Club Coordinator
""".strip()
        result = extract_unassigned_resume_blocks(two_col_resume)
        self.assertTrue(result["has_unassigned"])
        combined_text = " ".join(b["raw_block"] for b in result["blocks"])
        self.assertIn("English (C2)", combined_text)
        self.assertIn("Chess Club Coordinator", combined_text)

    def test_does_not_flag_project_titles_or_role_sublabels(self):
        resume_with_cards = """
Work Experience
Backend Intern at Acme Corp (2025)
Tech Stack: Python, FastAPI, Redis
- Reduced endpoint latency by 35%.

Key Projects
Distributed Queue Monitor
- Built retry scheduler and dead-letter queue dashboard.
"""
        result = extract_unassigned_resume_blocks(resume_with_cards)
        self.assertFalse(result["has_unassigned"])
        self.assertEqual(result["blocks"], [])

    def test_preserves_script_content_unescaped_for_template_autoescape(self):
        malicious_resume = """
Education
B.Sc Computer Science, 2025

## <script>alert("xss")</script>
- Built <img src=x onerror=alert(1)> detector.
"""
        result = extract_unassigned_resume_blocks(malicious_resume)
        self.assertTrue(result["has_unassigned"])
        self.assertEqual(result["count"], 1)
        self.assertIn("<script>alert", result["blocks"][0]["heading"])
        self.assertIn("<img src=x", result["blocks"][0]["text"])


class TestNotRecognisedUiAndSingleAiCall(unittest.TestCase):
    def _extract_dashboard_not_recognised_snippet(self) -> str:
        dashboard_html = (PROJECT_ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
        match = re.search(
            r"<!-- Collapsible Not Recognised / Unassigned Text Blocks Area.*?<!-- ATS-Style Resume Score",
            dashboard_html,
            re.DOTALL,
        )
        self.assertIsNotNone(match, "Could not locate #notRecognisedCard block in templates/dashboard.html")
        return match.group(0)

    def test_templates_render_collapsible_not_recognised_section_without_safe_filter(self):
        for rel_path in ("templates/dashboard.html", "templates/resume_review.html"):
            content = (PROJECT_ROOT / rel_path).read_text(encoding="utf-8")
            self.assertIn('id="notRecognisedCard"', content)
            self.assertIn('id="notRecognisedCollapse"', content)
            self.assertIn('data-bs-toggle="collapse"', content)
            self.assertIn("Not recognised", content)
            self.assertNotIn("block.text|safe", content)
            self.assertNotIn("block.heading|safe", content)

        snippet = self._extract_dashboard_not_recognised_snippet()
        self.assertIn("not_recognised.has_unassigned", snippet)
        self.assertIn("not_recognised.blocks", snippet)

    def test_jinja_rendering_hides_when_empty_and_escapes_html_when_present(self):
        snippet = self._extract_dashboard_not_recognised_snippet()
        # Strip leading/trailing HTML comments cleanly
        template_body = snippet.replace("<!-- ATS-Style Resume Score", "")

        if JINJA2_AVAILABLE:
            from jinja2 import Environment

            env = Environment(autoescape=True)
            tmpl = env.from_string(template_body)

            empty_html = tmpl.render(
                unassigned_blocks={"has_unassigned": False, "blocks": [], "explanation": ""},
                analysis=None,
            )
            self.assertNotIn("notRecognisedCard", empty_html)
            self.assertNotIn("Not recognised", empty_html)

            unassigned_payload = extract_unassigned_resume_blocks(
                'Education\nB.Tech 2026\n\n## <script>alert("xss")</script>\n- Details <img onerror=alert(1)>'
            )
            populated_html = tmpl.render(
                unassigned_blocks=unassigned_payload,
                analysis=None,
            )
            self.assertIn('id="notRecognisedCard"', populated_html)
            self.assertIn("Not recognised", populated_html)
            self.assertIn('id="notRecognisedCollapse"', populated_html)
            self.assertIn(unassigned_payload["explanation"], populated_html)
            self.assertNotIn("<script>", populated_html)
            self.assertNotIn("<img ", populated_html)
            self.assertIn("&lt;script&gt;", populated_html)
            self.assertIn("&lt;img ", populated_html)
        else:
            # Verify escape behavior cleanly with stdlib html.escape
            payload = extract_unassigned_resume_blocks(
                'Education\nB.Tech 2026\n\n## <script>alert("xss")</script>\n- Item'
            )
            escaped = html_lib.escape(payload["blocks"][0]["heading"])
            self.assertNotIn("<script>", escaped)
            self.assertIn("&lt;script&gt;", escaped)

    def test_unassigned_blocks_never_trigger_ai_or_second_prompt(self):
        # 1. unassigned_blocks_service must never import AI clients or genai
        service_src = (PROJECT_ROOT / "utils" / "unassigned_blocks_service.py").read_text(encoding="utf-8")
        tree = ast.parse(service_src)
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_modules.add(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertFalse(any("ai_client" in m or "genai" in m for m in imported_modules))

        # 2. CoordinatorAgent must not re-send unassigned blocks in a second prompt
        coord_src = (PROJECT_ROOT / "agents" / "coordinator.py").read_text(encoding="utf-8")
        self.assertNotIn("extract_unassigned_resume_blocks", coord_src)
        self.assertNotIn("unassigned_blocks", coord_src)

    def test_parse_resume_sections_exposes_unassigned_blocks(self):
        from utils.resume_section_parser import parse_resume_sections

        parsed = parse_resume_sections(
            "Jane Doe\nEducation\nB.Tech CS 2026\n\nVOLUNTEERING\nLed coding club for 50 students."
        )
        self.assertIn("unassigned_blocks", parsed)
        self.assertTrue(parsed["unassigned_blocks"]["has_unassigned"])
        self.assertEqual(parsed["unassigned_blocks"]["blocks"][0]["heading"], "VOLUNTEERING")


if __name__ == "__main__":
    unittest.main()
