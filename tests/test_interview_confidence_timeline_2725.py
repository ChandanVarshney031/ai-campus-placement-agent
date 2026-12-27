"""Unit & integration tests for Interview Confidence, Tone & Clarity Timeline (#2725)."""

import ast
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

from agents.interview_agent import InterviewAgent
from utils.interview_confidence_timeline import (
    MIN_TIMELINE_ANSWERS,
    analyze_answer_indicators,
    build_confidence_clarity_timeline,
)
from utils.interview_feedback_report import build_interview_feedback_report
from utils.interview_performance_breakdown import calculate_competency_breakdown

try:
    import config  # noqa: F401
    from app import app
    from utils.database import create_interview_session, init_db, save_analysis, update_interview_session

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestInterviewConfidenceTimeline2725(unittest.TestCase):
    def test_deterministic_only_vs_labeled_ai_derived_signals(self):
        strong_det = analyze_answer_indicators(
            {
                "question_index": 0,
                "type": "Technical",
                "question": "Describe a system optimization you led.",
                "answer": (
                    "I designed and implemented an async Redis caching layer for our placement portal. "
                    "First, I profiled slow SQL queries; therefore, we reduced p95 latency by 45% across "
                    "1200 requests per minute and deployed full integration tests."
                ),
                "elapsed_seconds": 45,
            },
            sequence_pos=0,
        )
        self.assertEqual(strong_det["signal_source"], "deterministic")
        self.assertFalse(strong_det["ai_signals_used"])
        self.assertEqual(strong_det["signal_source_label"], "Deterministic only")
        self.assertIn(strong_det["tone_label"], {"Assertive", "Clear & Composed"})
        self.assertGreaterEqual(strong_det["confidence"], 70)
        self.assertTrue(all(s["source"] == "deterministic" for s in strong_det["signals"]))

        hybrid = analyze_answer_indicators(
            {
                "question_index": 1,
                "type": "Behavioral",
                "question": "Tell me about a time you disagreed with a teammate.",
                "answer": "Um, maybe I guess we sort of talked about it and basically fixed it eventually.",
                "elapsed_seconds": 40,
                "evaluation": {
                    "confidence_score": 52,
                    "verbal_clarity_score": 48,
                    "communication_score": 50,
                },
            },
            sequence_pos=1,
        )
        self.assertEqual(hybrid["signal_source"], "hybrid")
        self.assertTrue(hybrid["ai_signals_used"])
        self.assertEqual(hybrid["signal_source_label"], "Deterministic + AI-derived")
        self.assertEqual(hybrid["tone_label"], "Tentative")
        sources = {s["key"]: s["source"] for s in hybrid["signals"]}
        self.assertEqual(sources["det_confidence"], "deterministic")
        self.assertEqual(sources["det_energy"], "deterministic")
        self.assertEqual(sources["ai_confidence"], "ai_derived")
        self.assertEqual(sources["ai_clarity"], "ai_derived")

    def test_fewer_than_three_answers_shows_message_instead_of_timeline(self):
        for count in (0, 1, 2):
            sample = [
                {"question_index": i, "type": "HR", "question": f"Q{i+1}", "answer": "I built a Flask API with tests."}
                for i in range(count)
            ]
            with self.subTest(answer_count=count):
                tl = build_confidence_clarity_timeline(sample)
                self.assertFalse(tl["has_sufficient_data"])
                self.assertEqual(tl["min_answers_required"], MIN_TIMELINE_ANSWERS)
                self.assertEqual(tl["total_answers"], count)
                self.assertIn("at least 3", tl["insufficient_data_message"])
                self.assertIsNone(tl["strongest_answer"])
                self.assertIsNone(tl["weakest_answer"])
                self.assertEqual(tl["text_alternative"]["rows"], [])

    def test_three_or_more_answers_highlights_strongest_weakest_and_energy_drop(self):
        answers = [
            {
                "question_index": 0,
                "type": "HR",
                "question": "Introduce yourself.",
                "answer": (
                    "I built and deployed two production Flask services during my internship. "
                    "I led database indexing improvements and improved throughput by 30 percent."
                ),
                "elapsed_seconds": 30,
                "evaluation": {"confidence_score": 84, "verbal_clarity_score": 82, "technical_accuracy": 80},
            },
            {
                "question_index": 1,
                "type": "Technical",
                "question": "Explain how you tuned SQL queries.",
                "answer": (
                    "I implemented composite indexes, benchmarked EXPLAIN ANALYZE plans, and verified zero "
                    "regressions. Specifically, we reduced query latency from 420ms to 38ms across 50 tables."
                ),
                "elapsed_seconds": 36,
                "evaluation": {"confidence_score": 92, "verbal_clarity_score": 90, "technical_accuracy": 94},
            },
            {
                "question_index": 2,
                "type": "Behavioral",
                "question": "Describe a difficult failure.",
                "answer": "Um I guess maybe it was kind of slow so not sure.",
                "elapsed_seconds": 5,
                "evaluation": {"confidence_score": 40, "verbal_clarity_score": 44, "technical_accuracy": 45},
            },
        ]
        tl = build_confidence_clarity_timeline(answers)
        self.assertTrue(tl["has_sufficient_data"])
        self.assertEqual(len(tl["points"]), 3)
        self.assertEqual(tl["strongest_answer"]["label"], "Q2")
        self.assertEqual(tl["weakest_answer"]["label"], "Q3")
        self.assertTrue(tl["points"][1]["is_strongest"])
        self.assertTrue(tl["points"][2]["is_weakest"])
        self.assertTrue(tl["points"][2]["is_energy_drop"])
        self.assertEqual(tl["primary_energy_drop"]["label"], "Q3")
        self.assertGreaterEqual(tl["primary_energy_drop"]["drop_amount"], 12)
        self.assertIn("Strongest answer: Q2", tl["text_alternative"]["summary"])
        self.assertIn("Weakest answer: Q3", tl["text_alternative"]["summary"])
        self.assertEqual(len(tl["text_alternative"]["rows"]), 3)

    def test_existing_score_reports_remain_unchanged(self):
        rep = build_interview_feedback_report(
            "iv-2725",
            "Software Engineer",
            [{"question": "Q1", "score": 8}, {"question": "Q2", "score": 9}],
        )
        self.assertEqual(
            set(rep.keys()),
            {"session_id", "role", "total_questions", "average_score", "questions"},
        )
        self.assertEqual(rep["average_score"], 8.5)

        answers = [
            {
                "question_index": 0,
                "type": "Technical",
                "question": "Explain HTTP.",
                "answer": "HTTP is a stateless request-response protocol with status codes.",
                "evaluation": {"technical_accuracy": 85, "communication_score": 80, "confidence_score": 82, "verbal_clarity_score": 81},
            },
            {
                "question_index": 1,
                "type": "Behavioral",
                "question": "Tell me about teamwork.",
                "answer": "We collaborated via PR reviews and finished the milestone early.",
                "evaluation": {"technical_accuracy": 78, "communication_score": 86, "confidence_score": 84, "verbal_clarity_score": 85},
            },
            {
                "question_index": 2,
                "type": "HR",
                "question": "Why this company?",
                "answer": "Your engineering blog shows strong ownership and learning culture.",
                "evaluation": {"technical_accuracy": 80, "communication_score": 84, "confidence_score": 83, "verbal_clarity_score": 82},
            },
        ]
        summary = InterviewAgent().calculate_session_summary(answers)
        self.assertNotIn("confidence_timeline", summary)
        self.assertEqual(summary["total_answered"], 3)
        breakdown = calculate_competency_breakdown(answers)
        self.assertNotIn("confidence_timeline", breakdown)

    def test_template_routes_and_client_module_wiring(self):
        template_text = (REPO_ROOT / "templates" / "interview.html").read_text(encoding="utf-8")
        soup = BeautifulSoup(template_text, "html.parser")
        section = soup.find(id="confidenceTimelineCard")
        self.assertIsNotNone(section)
        self.assertIsNotNone(soup.find(id="confidenceTimelineContainer"))
        self.assertIsNotNone(soup.find(id="confidenceTimelineData"))

        # Check routes/interview.py parses cleanly and defines confidence-timeline endpoint
        route_src = (REPO_ROOT / "routes" / "interview.py").read_text(encoding="utf-8")
        ast.parse(route_src)
        self.assertIn("/api/interview/<session_id>/confidence-timeline", route_src)
        self.assertIn("build_confidence_clarity_timeline", route_src)

        # Check client JS module has tooltip, text alternative, and <3 message support
        js_src = (REPO_ROOT / "static" / "js" / "modules" / "confidence_timeline.js").read_text(encoding="utf-8")
        self.assertIn("confidenceTimelineTooltip", js_src)
        self.assertIn("confidenceTimelineSummary", js_src)
        self.assertIn("confidenceTimelineTextTable", js_src)
        self.assertIn("confidenceTimelineEmptyState", js_src)
        self.assertIn("MIN_TIMELINE_ANSWERS = 3", js_src)

        interview_js_src = (REPO_ROOT / "static" / "js" / "modules" / "interview.js").read_text(encoding="utf-8")
        self.assertIn("renderConfidenceTimeline", interview_js_src)
        self.assertIn("initConfidenceTimelineFromDom", interview_js_src)

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_endpoints_and_ssr_render_timeline(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "timeline_test.db")
            with patch.object(config, "DATABASE_PATH", db_path), patch.object(config, "BASE_DIR", tmpdir):
                init_db()
                save_analysis(
                    analysis_id="an_tl_2725",
                    resume_filename="resume.pdf",
                    company_name="Acme Corp",
                    job_description="Backend Engineer",
                    results_dict={"match_score": 82},
                    student_id="default_student",
                )
                questions = [
                    {"index": i, "type": "Technical", "question": f"Question {i+1}?", "is_behavioral": False}
                    for i in range(5)
                ]
                create_interview_session("an_tl_2725", "an_tl_2725", questions)

                app.config["TESTING"] = True
                app.config["ENFORCE_LOGIN_IN_TESTS"] = False
                client = app.test_client()

                two_answers = [
                    {
                        "question_index": 0,
                        "type": "Technical",
                        "question": "Question 1?",
                        "answer": "I built REST APIs cleanly with tests.",
                        "evaluation": {"technical_accuracy": 80, "communication_score": 80, "confidence_score": 80},
                    },
                    {
                        "question_index": 1,
                        "type": "Technical",
                        "question": "Question 2?",
                        "answer": "I designed SQL schemas cleanly.",
                        "evaluation": {"technical_accuracy": 82, "communication_score": 78, "confidence_score": 79},
                    },
                ]
                update_interview_session("an_tl_2725", 2, two_answers, False)

                resp_short = client.get("/api/interview/an_tl_2725/confidence-timeline")
                self.assertEqual(resp_short.status_code, 200)
                data_short = json.loads(resp_short.data)
                self.assertFalse(data_short["has_sufficient_data"])
                self.assertIn("at least 3", data_short["insufficient_data_message"])

                three_answers = two_answers + [
                    {
                        "question_index": 2,
                        "type": "Technical",
                        "question": "Question 3?",
                        "answer": "Maybe I guess it sort of works.",
                        "evaluation": {"technical_accuracy": 50, "communication_score": 48, "confidence_score": 45},
                    }
                ]
                update_interview_session("an_tl_2725", 3, three_answers, False)

                resp_full = client.get("/api/interview/an_tl_2725/confidence-timeline")
                self.assertEqual(resp_full.status_code, 200)
                data_full = json.loads(resp_full.data)
                self.assertTrue(data_full["has_sufficient_data"])
                self.assertEqual(len(data_full["points"]), 3)
                self.assertEqual(data_full["weakest_answer"]["label"], "Q3")

                resp_bd = client.get("/api/interview/an_tl_2725/breakdown")
                self.assertEqual(resp_bd.status_code, 200)
                bd_data = json.loads(resp_bd.data)
                self.assertIn("competency_breakdown", bd_data)
                self.assertNotIn("confidence_timeline", bd_data)

                page = client.get("/interview/an_tl_2725")
                self.assertEqual(page.status_code, 200)
                html = page.get_data(as_text=True)
                self.assertIn("confidenceTimelineCard", html)
                self.assertIn("confidenceTimelineData", html)


if __name__ == "__main__":
    unittest.main()
