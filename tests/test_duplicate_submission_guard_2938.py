"""
Tests for Double-Submit Prevention, Visible Busy States & One-Time Form Tokens (#2938).
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path
import sys
import threading
import time
import types
import unittest
from unittest import mock

# Provide minimal dotenv stub only when stripped system Python lacks python-dotenv
if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
    _dotenv_stub = types.ModuleType("dotenv")
    _dotenv_stub.__spec__ = importlib.machinery.ModuleSpec("dotenv", None)
    _dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = _dotenv_stub

HAS_FLASK = importlib.util.find_spec("flask") is not None

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from utils.submission_guard import (  # noqa: E402
    SubmissionTokenGuard,
    clear_submission_tokens,
    extract_submission_token,
    generate_submission_token,
)


class TestSubmissionTokenGuardUnit(unittest.TestCase):
    def setUp(self) -> None:
        clear_submission_tokens()

    def tearDown(self) -> None:
        clear_submission_tokens()

    def test_generate_submission_token_produces_unique_values(self):
        tokens = {generate_submission_token() for _ in range(50)}
        self.assertEqual(len(tokens), 50)
        self.assertTrue(all(len(tok) >= 16 for tok in tokens))

    def test_extract_submission_token_checks_json_form_headers_args(self):
        req_form = types.SimpleNamespace(form={"submission_token": " form-tok "}, headers={}, args={})
        self.assertEqual(extract_submission_token(req_form), "form-tok")

        req_hdr = types.SimpleNamespace(form={}, headers={"X-Submission-Token": "hdr-tok"}, args={})
        self.assertEqual(extract_submission_token(req_hdr), "hdr-tok")

        req_json = types.SimpleNamespace(form={}, headers={}, args={})
        self.assertEqual(
            extract_submission_token(req_json, json_body={"submission_token": "json-tok"}),
            "json-tok",
        )

        req_empty = types.SimpleNamespace(form={"submission_token": "   "}, headers={}, args={})
        self.assertEqual(extract_submission_token(req_empty), "")

    def test_duplicate_sequential_post_with_same_token_returns_single_cached_result(self):
        guard = SubmissionTokenGuard(default_window_seconds=60.0)
        tok = generate_submission_token()
        calls = 0

        first = guard.claim(tok, scope="analyze", owner_id="stu-1")
        self.assertTrue(first.acquired)
        self.assertFalse(first.is_duplicate)
        calls += 1

        guard.complete(
            tok,
            scope="analyze",
            owner_id="stu-1",
            result_payload={"success": True, "analysis_id": "ana-single-1", "ats_score": 84},
            status_code=200,
            redirect_url="/dashboard/ana-single-1",
            analysis_id="ana-single-1",
        )

        second = guard.claim(tok, scope="analyze", owner_id="stu-1")
        self.assertFalse(second.acquired)
        self.assertTrue(second.is_duplicate)
        self.assertEqual(second.status, "completed")
        self.assertEqual(second.analysis_id, "ana-single-1")
        self.assertEqual(second.redirect_url, "/dashboard/ana-single-1")
        self.assertEqual(second.result_payload["analysis_id"], "ana-single-1")
        self.assertEqual(calls, 1)

    def test_concurrent_double_click_threads_execute_once_and_share_single_result(self):
        guard = SubmissionTokenGuard(default_window_seconds=60.0)
        tok = generate_submission_token()
        barrier = threading.Barrier(2)
        exec_count = 0
        count_lock = threading.Lock()
        results: list[dict] = []

        def worker():
            nonlocal exec_count
            barrier.wait()
            claim = guard.claim(tok, scope="analyze", owner_id="stu-concurrent", wait_seconds=5.0)
            if claim.is_duplicate:
                results.append(claim.result_payload or {})
                return
            with count_lock:
                exec_count += 1
            time.sleep(0.05)
            payload = {"success": True, "analysis_id": "ana-shared-42"}
            guard.complete(
                tok,
                scope="analyze",
                owner_id="stu-concurrent",
                result_payload=payload,
                status_code=200,
                analysis_id="ana-shared-42",
            )
            results.append(payload)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        self.assertEqual(exec_count, 1)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["analysis_id"], "ana-shared-42")
        self.assertEqual(results[1]["analysis_id"], "ana-shared-42")

    def test_release_unlocks_failed_attempt_and_window_expiry_allows_later_submit(self):
        guard = SubmissionTokenGuard(default_window_seconds=60.0)
        tok = "retry-tok-1"

        c1 = guard.claim(tok, scope="analyze", owner_id="stu-2")
        self.assertTrue(c1.acquired)
        guard.release(tok, scope="analyze", owner_id="stu-2")

        # After failure release, token can be claimed again
        c2 = guard.claim(tok, scope="analyze", owner_id="stu-2")
        self.assertTrue(c2.acquired)
        guard.complete(
            tok,
            scope="analyze",
            owner_id="stu-2",
            result_payload={"analysis_id": "ana-2"},
            window_seconds=1.0,
        )
        # Immediately blocked
        self.assertTrue(guard.claim(tok, scope="analyze", owner_id="stu-2").is_duplicate)
        # Scoped per owner & route scope
        self.assertTrue(guard.claim(tok, scope="analyze", owner_id="other-stu").acquired)
        self.assertTrue(guard.claim(tok, scope="interview_submit:ana-2", owner_id="stu-2").acquired)


class TestFrontendAndTemplateBusyStateContract(unittest.TestCase):
    def test_forms_embed_submission_token_hidden_inputs(self):
        index_html = (REPO_ROOT / "templates" / "index.html").read_text(encoding="utf-8")
        interview_html = (REPO_ROOT / "templates" / "interview.html").read_text(encoding="utf-8")

        self.assertIn('name="submission_token"', index_html)
        self.assertIn("submission_token()", index_html)
        self.assertIn('name="submission_token"', interview_html)
        self.assertIn("submission_token()", interview_html)

    def test_js_handlers_disable_submit_buttons_with_visible_busy_state(self):
        analysis_js = (REPO_ROOT / "static" / "js" / "modules" / "analysis.js").read_text(encoding="utf-8")
        interview_js = (REPO_ROOT / "static" / "js" / "modules" / "interview.js").read_text(encoding="utf-8")
        legacy_js = (REPO_ROOT / "static" / "js" / "script.js").read_text(encoding="utf-8")

        self.assertIn("Analyzing...", analysis_js)
        self.assertIn('btnSubmitAnalysis.disabled = true', analysis_js)
        self.assertIn('aria-busy', analysis_js)

        self.assertIn("isSubmittingAnswer", interview_js)
        self.assertIn("Evaluating...", interview_js)
        self.assertIn("submitBtn.disabled = true", interview_js)
        self.assertIn("X-Submission-Token", interview_js)

        self.assertIn("Evaluating...", legacy_js)
        self.assertIn("X-Submission-Token", legacy_js)


@unittest.skipUnless(HAS_FLASK, "Flask runtime required for route duplicate-POST integration tests")
class TestRouteDuplicateSubmissionIntegration(unittest.TestCase):
    def setUp(self):
        clear_submission_tokens()

    def tearDown(self):
        clear_submission_tokens()

    def test_analyze_route_posts_same_token_twice_creates_single_record(self):
        import tempfile
        import config
        from routes import create_app
        from db.migrations import init_db
        from db.analyses import get_analysis

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test_dup_analyze.db")
            with mock.patch.object(config, "DATABASE_PATH", db_path), \
                 mock.patch.object(config, "UPLOAD_FOLDER", Path(tmp) / "uploads"), \
                 mock.patch.object(config, "REPORT_FOLDER", Path(tmp) / "reports"):
                (Path(tmp) / "uploads").mkdir(parents=True, exist_ok=True)
                (Path(tmp) / "reports").mkdir(parents=True, exist_ok=True)
                init_db(db_path)
                app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "ENFORCE_LOGIN_IN_TESTS": False})

                sample_payload = {
                    "ats_score": 82,
                    "missing_skills": ["Docker"],
                    "suggestions": ["Add Docker projects"],
                }
                token = generate_submission_token()
                sample_resume = "Jordan Lee\njordan@example.com\nPython Flask SQL Developer with 3 years experience building APIs."

                with mock.patch("routes.analysis.coordinator_agent.analyze", return_value=dict(sample_payload)) as mock_analyze:
                    with app.test_client() as client:
                        with client.session_transaction() as sess:
                            sess["user_id"] = "stu_dup_analyze"

                        data = {
                            "resume_text": sample_resume,
                            "company": "General",
                            "privacy_consent": "true",
                            "force_refresh": "true",
                            "submission_token": token,
                        }
                        res1 = client.post("/analyze", data=data)
                        res2 = client.post("/analyze", data=data)

                        self.assertEqual(res1.status_code, 302)
                        self.assertEqual(res2.status_code, 302)
                        self.assertEqual(res1.headers["Location"], res2.headers["Location"])
                        self.assertEqual(mock_analyze.call_count, 1)

                        analysis_id = res1.headers["Location"].rstrip("/").split("/")[-1].split("?")[0]
                        self.assertIsNotNone(get_analysis(analysis_id))

                        from db.connection import get_connection
                        with get_connection(db_path) as conn:
                            count = conn.execute("SELECT COUNT(*) FROM analyses WHERE student_id = ?", ("stu_dup_analyze",)).fetchone()[0]
                        self.assertEqual(count, 1)

    def test_interview_submit_posts_same_token_twice_evaluates_once(self):
        import tempfile
        import config
        from routes import create_app
        from db.migrations import init_db
        from utils.database import save_analysis, create_interview_session, get_interview_session

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test_dup_interview.db")
            with mock.patch.object(config, "DATABASE_PATH", db_path), \
                 mock.patch.object(config, "UPLOAD_FOLDER", Path(tmp) / "uploads"), \
                 mock.patch.object(config, "REPORT_FOLDER", Path(tmp) / "reports"):
                (Path(tmp) / "uploads").mkdir(parents=True, exist_ok=True)
                (Path(tmp) / "reports").mkdir(parents=True, exist_ok=True)
                init_db(db_path)
                app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "ENFORCE_LOGIN_IN_TESTS": False})

                save_analysis(
                    analysis_id="ana_dup_iv_1",
                    resume_filename="cv.pdf",
                    company_name="Acme",
                    job_description="Backend SWE",
                    results_dict={"ats_score": 80, "interview_questions": {"technical": ["Explain REST APIs."]}},
                    student_id="stu_dup_iv",
                )
                create_interview_session(
                    analysis_id="ana_dup_iv_1",
                    questions_list=[{"type": "Technical", "question": "Explain REST APIs."}],
                )

                fake_eval = {
                    "confidence_score": 85,
                    "communication_score": 84,
                    "technical_accuracy": 88,
                    "verbal_clarity_score": 85,
                    "feedback": "Clear explanation.",
                    "suggestions": ["Mention idempotency keys."],
                }
                token = generate_submission_token()

                with mock.patch("routes.interview.live_interview_agent.evaluate_answer", return_value=dict(fake_eval)) as mock_eval:
                    with app.test_client() as client:
                        with client.session_transaction() as sess:
                            sess["user_id"] = "stu_dup_iv"

                        payload = {
                            "session_id": "ana_dup_iv_1",
                            "question_index": 0,
                            "answer": "REST uses stateless HTTP methods and resource URIs.",
                            "submission_token": token,
                        }
                        r1 = client.post("/interview/ana_dup_iv_1/submit", json=payload)
                        r2 = client.post("/interview/ana_dup_iv_1/submit", json=payload)

                        self.assertEqual(r1.status_code, 200)
                        self.assertEqual(r2.status_code, 200)
                        self.assertEqual(mock_eval.call_count, 1)

                        d1 = r1.get_json()
                        d2 = r2.get_json()
                        self.assertFalse(d1.get("duplicate_ignored", False))
                        self.assertTrue(d2.get("duplicate_ignored", False))
                        self.assertEqual(d1["attempt_number"], d2["attempt_number"])

                        session_row = get_interview_session("ana_dup_iv_1")
                        self.assertEqual(len(session_row["answers"]), 1)


if __name__ == "__main__":
    unittest.main()
