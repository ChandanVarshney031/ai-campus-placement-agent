"""Unit & integration tests for Admin Question Edit, Disable, History & Restore (#2722)."""

import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

import config
from db.connection import get_db_connection
from utils.question_bank_service import QuestionBankService
from utils.question_edit_history_service import (
    disable_question,
    edit_question,
    ensure_question_edit_tables,
    get_question_history,
    restore_question,
)

try:
    from app import app

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestQuestionEditHistory2722(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "question_history_test.db")
        self.json_path = Path(self._tmpdir.name) / "interview_questions.json"
        self.sample_questions = [
            {
                "id": "q_test_001",
                "question": "Original question prompt about REST?",
                "category": "technical",
                "difficulty": "Medium",
                "roles": ["Backend Engineer"],
                "tags": ["REST", "HTTP"],
                "short_answer_outline": ["Stateless", "Uniform interface"],
                "key_takeaway": "Understand idempotency.",
            },
            {
                "id": "q_test_002",
                "question": "Second active question about teamwork?",
                "category": "behavioral",
                "difficulty": "Easy",
                "roles": ["All Roles"],
                "tags": ["Teamwork"],
                "short_answer_outline": ["Use STAR format"],
                "key_takeaway": "Focus on collaboration.",
            },
        ]
        self.json_path.write_text(json.dumps(self.sample_questions), encoding="utf-8")

        self._db_patch = patch.object(config, "DATABASE_PATH", self.db_path)
        self._base_patch = patch.object(config, "BASE_DIR", self._tmpdir.name)
        self._db_patch.start()
        self._base_patch.start()

        with get_db_connection() as conn:
            ensure_question_edit_tables(conn)

        self.svc = QuestionBankService(data_path=str(self.json_path))

    def tearDown(self):
        self._base_patch.stop()
        self._db_patch.stop()
        self._tmpdir.cleanup()

    def test_edit_records_before_and_after_with_admin_and_timestamp(self):
        base_q = self.sample_questions[0]
        res = edit_question(
            question_id="q_test_001",
            updates={"question": "Updated question prompt about REST idempotency?", "difficulty": "Hard"},
            admin_id="admin_alice",
            reason="Clarified phrasing",
            base_question=base_q,
        )
        entry = res["history_entry"]
        self.assertEqual(entry["action"], "edit")
        self.assertEqual(entry["admin_id"], "admin_alice")
        self.assertEqual(entry["before_text"], "Original question prompt about REST?")
        self.assertEqual(entry["after_text"], "Updated question prompt about REST idempotency?")
        self.assertEqual(entry["before"]["difficulty"], "Medium")
        self.assertEqual(entry["after"]["difficulty"], "Hard")
        self.assertTrue(entry["edited_at"])

        live_q = self.svc.get_question_by_id("q_test_001")
        self.assertIsNotNone(live_q)
        self.assertEqual(live_q["question"], "Updated question prompt about REST idempotency?")
        self.assertEqual(live_q["difficulty"], "Hard")

    def test_disable_hides_question_from_practice_but_preserves_history_and_allows_restore(self):
        base_q = self.sample_questions[0]
        edit_question(
            question_id="q_test_001",
            updates={"question": "Faulty edited wording"},
            admin_id="admin_bob",
            reason="Temporary edit",
            base_question=base_q,
        )
        disable_question(
            question_id="q_test_001",
            admin_id="admin_bob",
            reason="Needs review before students practice it",
            base_question=base_q,
        )

        # Disabled question must NOT appear in practice queries
        active_list = self.svc.get_all_questions()
        self.assertEqual([q["id"] for q in active_list], ["q_test_002"])
        self.assertEqual(self.svc.search_and_filter(query="Faulty"), [])
        self.assertIsNone(self.svc.get_question_by_id("q_test_001"))

        # Disabled question STILL remains in admin lookup and edit history
        self.assertIsNotNone(self.svc.get_question_by_id("q_test_001", include_disabled=True))
        hist = get_question_history("q_test_001")
        self.assertGreaterEqual(len(hist), 3)
        self.assertEqual(hist[0]["action"], "disable")
        self.assertFalse(hist[0]["after"]["is_enabled"])
        self.assertTrue(hist[0]["before"]["is_enabled"])

        # Restore baseline v1 -> re-enables and restores original text
        restored = restore_question(
            question_id="q_test_001",
            target_version=1,
            admin_id="admin_carol",
            reason="Restored verified baseline text",
            base_question=base_q,
        )
        self.assertEqual(restored["restored_from_version"], 1)
        self.assertEqual(restored["history_entry"]["action"], "restore")
        self.assertEqual(restored["history_entry"]["before_text"], "Faulty edited wording")
        self.assertEqual(restored["history_entry"]["after_text"], "Original question prompt about REST?")

        live_again = self.svc.get_question_by_id("q_test_001")
        self.assertIsNotNone(live_again)
        self.assertEqual(live_again["question"], "Original question prompt about REST?")

    def test_template_and_routes_expose_history_and_admin_auth_guards(self):
        detail_html = (REPO_ROOT / "templates" / "question_detail.html").read_text(encoding="utf-8")
        soup = BeautifulSoup(detail_html, "html.parser")
        self.assertIsNotNone(soup.find(id="questionHistoryCard"))
        self.assertIn("Previous Text (Before)", detail_html)
        self.assertIn("{% if is_admin %}", detail_html)

        bank_html = (REPO_ROOT / "templates" / "interview_question_bank.html").read_text(encoding="utf-8")
        self.assertIn("/interview/question-bank/{{ q.id }}", bank_html)

        route_src = (REPO_ROOT / "routes" / "interview.py").read_text(encoding="utf-8")
        ast.parse(route_src)
        for marker in (
            "/interview/question-bank/<question_id>",
            "/api/interview/question-bank/<question_id>/history",
            "/api/admin/questions/<question_id>/edit",
            "/api/admin/questions/<question_id>/disable",
            "/api/admin/questions/<question_id>/restore",
        ):
            self.assertIn(marker, route_src)

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_admin_only_edit_disable_restore_and_history_page(self):
        from utils import question_bank_service as qb_mod

        app.config["TESTING"] = True
        with (
            patch.object(config, "ADMIN_SECRET_KEY", "qbank-admin-secret"),
            patch.object(qb_mod, "question_bank_service", self.svc),
        ):
            client = app.test_client()

            # Non-admin attempts MUST fail with 403
            r_unauth_edit = client.post(
                "/api/admin/questions/q_test_001/edit",
                json={"question": "Hacked text"},
            )
            self.assertEqual(r_unauth_edit.status_code, 403)

            r_unauth_disable = client.post(
                "/api/admin/questions/q_test_001/disable",
                json={"reason": "Attempt"},
            )
            self.assertEqual(r_unauth_disable.status_code, 403)

            r_unauth_restore = client.post(
                "/api/admin/questions/q_test_001/restore",
                json={"target_version": 1},
            )
            self.assertEqual(r_unauth_restore.status_code, 403)

            # Admin edits and disables
            admin_headers = {"X-Admin-Key": "qbank-admin-secret", "X-Admin-Actor": "admin_tester"}
            r_edit = client.post(
                "/api/admin/questions/q_test_001/edit",
                headers=admin_headers,
                json={"question": "Admin revised REST prompt", "reason": "Clarity fix"},
            )
            self.assertEqual(r_edit.status_code, 200)

            r_dis = client.post(
                "/api/admin/questions/q_test_001/disable",
                headers=admin_headers,
                json={"reason": "Deprecated syllabus"},
            )
            self.assertEqual(r_dis.status_code, 200)

            # Practice listing hides disabled question
            r_practice = client.get("/api/interview/question-bank")
            self.assertEqual(r_practice.status_code, 200)
            ids = [q["id"] for q in json.loads(r_practice.data)["questions"]]
            self.assertNotIn("q_test_001", ids)

            # Question history page shows edit history even when disabled
            r_page = client.get("/interview/question-bank/q_test_001")
            self.assertEqual(r_page.status_code, 200)
            page_html = r_page.get_data(as_text=True)
            self.assertIn("Admin revised REST prompt", page_html)
            self.assertNotIn("adminEditQuestionForm", page_html)

            # Admin restores v1 -> appears back in practice
            r_res = client.post(
                "/api/admin/questions/q_test_001/restore",
                headers=admin_headers,
                json={"target_version": 1, "reason": "Revert to verified baseline"},
            )
            self.assertEqual(r_res.status_code, 200)
            r_practice2 = client.get("/api/interview/question-bank")
            ids2 = [q["id"] for q in json.loads(r_practice2.data)["questions"]]
            self.assertIn("q_test_001", ids2)


if __name__ == "__main__":
    unittest.main()
