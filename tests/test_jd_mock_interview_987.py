"""
Tests for Issue #987: Job-Description-Targeted Mock Interview Mode.
Uses a mocked AI model to verify JD requirement mapping, technical + behavioral
question mix (8-10 questions), length limits, and PII removal before the AI call.
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

from utils.jd_mock_interview_service import (
    MAX_JD_LENGTH,
    MIN_JD_LENGTH,
    JDInterviewError,
    extract_jd_requirements,
    generate_jd_interview_questions,
    strip_jd_personal_details,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)

SAMPLE_JD_WITH_PII = """
Backend Software Engineer — FinScale Labs

Responsibilities:
- Design REST APIs and idempotent payment webhook processors in Python and Flask
- Optimize PostgreSQL queries and manage Redis caching layers
- Collaborate across product teams during incident postmortems and sprint planning

Required Skills:
- Strong proficiency in Python, SQL indexing, and Docker deployments
- Experience mentoring peers and communicating tradeoffs clearly

Recruiter: Priya Sharma
Contact Email: priya.recruiter@finscale.example
Phone: +91 98765 43210
Office Address: 42 MG Road, Koramangala Layout, Bengaluru 560034
LinkedIn: https://www.linkedin.com/in/priya-sharma-recruiter
"""


class TestJDMockInterview987(unittest.TestCase):
    def test_questions_reference_jd_requirements_with_mocked_model(self):
        captured_prompts: list[str] = []

        def fake_model(prompt: str):
            captured_prompts.append(prompt)
            return {
                "questions": [
                    {
                        "type": "Technical",
                        "target_requirement": "Design REST APIs and idempotent payment webhook processors",
                        "requirement_category": "Responsibility",
                        "question": "How would you design an idempotent payment webhook endpoint in Python and Flask so duplicate retries do not double-charge?",
                    },
                    {
                        "type": "Technical",
                        "target_requirement": "Optimize PostgreSQL queries and manage Redis caching layers",
                        "requirement_category": "Responsibility",
                        "question": "When caching PostgreSQL query results in Redis, how do you avoid stale reads and choose an eviction strategy?",
                    },
                    {
                        "type": "Behavioral",
                        "target_requirement": "Collaborate across product teams during incident postmortems",
                        "requirement_category": "Responsibility",
                        "question": "Tell me about a time a bug or outage occurred under deadline pressure and how you communicated with teammates.",
                    },
                    {
                        "type": "Technical",
                        "target_requirement": "Strong proficiency in Python, SQL indexing, and Docker deployments",
                        "requirement_category": "Required Skill",
                        "question": "How do you diagnose a slow multi-table SQL query and decide which composite index to add?",
                    },
                    {
                        "type": "Behavioral",
                        "target_requirement": "Experience mentoring peers and communicating tradeoffs clearly",
                        "requirement_category": "Required Skill",
                        "question": "Describe a situation where you explained a technical tradeoff to peers who preferred a different approach.",
                    },
                    {
                        "type": "Technical",
                        "target_requirement": "Docker deployments",
                        "requirement_category": "Required Skill",
                        "question": "How do you structure a multi-stage Dockerfile for a Python service to keep image sizes small and reproducible?",
                    },
                    {
                        "type": "Technical",
                        "target_requirement": "REST APIs in Python and Flask",
                        "requirement_category": "Responsibility",
                        "question": "What validation, status codes, and rate limiting checks belong at the Flask API boundary?",
                    },
                    {
                        "type": "Behavioral",
                        "target_requirement": "Sprint planning and prioritization",
                        "requirement_category": "Responsibility",
                        "question": "Share an example of reprioritizing tasks mid-sprint when requirements changed.",
                    },
                ]
            }

        res = generate_jd_interview_questions(
            job_description=SAMPLE_JD_WITH_PII,
            role_title="Backend Software Engineer",
            company_name="FinScale Labs",
            question_count=8,
            ai_generator=fake_model,
        )

        self.assertEqual(len(captured_prompts), 1)
        prompt_sent = captured_prompts[0]

        # Personal data patterns MUST be stripped BEFORE calling the AI model
        for pii_val in (
            "priya.recruiter@finscale.example",
            "98765 43210",
            "42 MG Road",
            "560034",
            "linkedin.com/in/priya-sharma-recruiter",
            "Priya Sharma",
        ):
            self.assertNotIn(pii_val, prompt_sent)
        self.assertGreater(res["redaction_summary"]["total_redactions"], 0)

        # Returned questions: 8-10 total, mixed Technical + Behavioral, each targeting a JD requirement
        questions = res["questions"]
        self.assertEqual(len(questions), 8)
        types = {q["type"] for q in questions}
        self.assertEqual(types, {"Technical", "Behavioral"})
        for idx, q in enumerate(questions):
            self.assertEqual(q["index"], idx)
            self.assertTrue(q["jd_mode"])
            self.assertTrue(q["target_requirement"])
            self.assertIn(q["requirement_category"], {"Responsibility", "Required Skill"})

    def test_deterministic_fallback_when_mocked_model_fails_produces_eight_to_ten(self):
        def failing_model(_prompt: str):
            raise RuntimeError("Simulated provider outage")

        res = generate_jd_interview_questions(
            job_description=SAMPLE_JD_WITH_PII,
            role_title="Backend Engineer",
            company_name="FinScale",
            question_count=10,
            ai_generator=failing_model,
        )
        self.assertTrue(res["used_fallback"])
        self.assertEqual(len(res["questions"]), 10)
        tech = [q for q in res["questions"] if q["type"] == "Technical"]
        behav = [q for q in res["questions"] if q["type"] == "Behavioral"]
        self.assertGreaterEqual(len(tech), 5)
        self.assertGreaterEqual(len(behav), 3)
        for q in res["questions"]:
            self.assertTrue(q["target_requirement"])

    def test_very_long_and_short_inputs_rejected_before_ai_call(self):
        ai_called = False

        def guard_model(_prompt: str):
            nonlocal ai_called
            ai_called = True
            return {"questions": []}

        too_long = "Design scalable distributed systems and SQL schemas. " * 200
        self.assertGreater(len(too_long), MAX_JD_LENGTH)

        with self.assertRaises(JDInterviewError) as long_ctx:
            generate_jd_interview_questions(
                job_description=too_long,
                ai_generator=guard_model,
            )
        self.assertEqual(long_ctx.exception.status_code, 400)
        self.assertIn(str(MAX_JD_LENGTH), long_ctx.exception.message)
        self.assertFalse(ai_called)

        with self.assertRaises(JDInterviewError) as short_ctx:
            generate_jd_interview_questions(
                job_description="Short JD",
                ai_generator=guard_model,
            )
        self.assertEqual(short_ctx.exception.status_code, 400)
        self.assertIn(str(MIN_JD_LENGTH), short_ctx.exception.message)
        self.assertFalse(ai_called)

        with self.assertRaises(JDInterviewError) as cnt_ctx:
            generate_jd_interview_questions(
                job_description=SAMPLE_JD_WITH_PII,
                question_count=15,
                ai_generator=guard_model,
            )
        self.assertEqual(cnt_ctx.exception.status_code, 400)

    def test_pii_stripping_and_requirement_extraction_and_ui_wiring(self):
        sanitized, summary = strip_jd_personal_details(SAMPLE_JD_WITH_PII)
        self.assertNotIn("priya.recruiter@finscale.example", sanitized)
        self.assertNotIn("98765 43210", sanitized)
        self.assertNotIn("linkedin.com/in/priya-sharma-recruiter", sanitized)
        self.assertGreaterEqual(summary["total_redactions"], 3)

        reqs = extract_jd_requirements(sanitized)
        self.assertGreaterEqual(len(reqs), 4)
        self.assertTrue(any("REST APIs" in r["requirement"] for r in reqs))

        tpl_src = (REPO_ROOT / "templates" / "interview.html").read_text(encoding="utf-8")
        self.assertIn("jdModeStartCard", tpl_src)
        self.assertIn("jdSavedSelect", tpl_src)
        self.assertIn("jdPasteInput", tpl_src)
        self.assertIn("currentQuestionJdTarget", tpl_src)

        js_mod = (REPO_ROOT / "static" / "js" / "modules" / "interview.js").read_text(encoding="utf-8")
        self.assertIn("target_requirement", js_mod)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_jd_mode_endpoint_with_mocked_generator(self):
        from routes import create_app

        app = create_app()
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
        with app.test_client() as client:
            resp = client.post(
                "/api/interview/missing_analysis/jd-mode",
                json={"job_description": SAMPLE_JD_WITH_PII},
            )
            self.assertEqual(resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
