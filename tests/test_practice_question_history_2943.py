"""Tests for non-repeating practice question selection, per-student history, and settings reset (#2943)."""

import importlib.util
import random
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Lightweight fallback stubs when running core unit tests without optional runtime deps installed.
if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
    dotenv_stub = types.ModuleType("dotenv")
    dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = dotenv_stub

HAS_FLASK = importlib.util.find_spec("flask") is not None

if not HAS_FLASK and "flask" not in sys.modules:
    flask_stub = types.ModuleType("flask")
    flask_stub.request = types.SimpleNamespace(remote_addr="127.0.0.1", path="/")
    flask_stub.jsonify = lambda *a, **kw: (a, kw)
    flask_stub.flash = lambda *a, **kw: None
    flask_stub.redirect = lambda *a, **kw: None
    flask_stub.url_for = lambda *a, **kw: "/"
    flask_stub.make_response = lambda *a, **kw: None
    flask_stub.render_template = lambda *a, **kw: ""
    flask_stub.session = {}
    flask_stub.current_app = types.SimpleNamespace(config={})
    sys.modules["flask"] = flask_stub

if not HAS_FLASK and "utils.database" not in sys.modules:
    db_stub = types.ModuleType("utils.database")
    db_stub.get_db_connection = lambda: sqlite3.connect(":memory:")
    sys.modules["utils.database"] = db_stub

from db.migrations import run_migrations  # noqa: E402
from utils.aptitude_service import generate_aptitude_test_set  # noqa: E402
from utils.extempore_practice_service import get_random_extempore_topic  # noqa: E402
from utils.practice_question_history_service import (  # noqa: E402
    get_student_practice_exclude_window,
    get_student_practice_question_history_summary,
    reset_student_practice_question_history,
    select_non_repeating_questions,
    set_student_practice_exclude_window,
)
from utils.topic_practice_service import generate_topic_interview_question  # noqa: E402


class TestPracticeQuestionHistorySelection2943(unittest.TestCase):
    """Verify N-session exclusion, least-recently-asked fallback, per-student isolation, and reset."""

    def test_excludes_last_n_sessions_when_pool_has_enough_alternatives(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "history_2943.db")
            run_migrations(db_path=db_path)

            pool = [{"id": f"q{i}", "text": f"Question {i}"} for i in range(1, 7)]
            rng = random.Random(42)

            s1 = select_non_repeating_questions(
                "alice", "dsa", pool, count=2, exclude_recent_sessions=2, rng=rng, db_path=db_path
            )
            s2 = select_non_repeating_questions(
                "alice", "dsa", pool, count=2, exclude_recent_sessions=2, rng=rng, db_path=db_path
            )
            s3 = select_non_repeating_questions(
                "alice", "dsa", pool, count=2, exclude_recent_sessions=2, rng=rng, db_path=db_path
            )

            ids1 = {q["id"] for q in s1}
            ids2 = {q["id"] for q in s2}
            ids3 = {q["id"] for q in s3}

            self.assertEqual(len(ids1), 2)
            self.assertEqual(len(ids2), 2)
            self.assertEqual(len(ids3), 2)
            self.assertTrue(ids1.isdisjoint(ids2))
            self.assertTrue(ids2.isdisjoint(ids3))
            self.assertTrue(ids1.isdisjoint(ids3))
            self.assertEqual(ids1 | ids2 | ids3, {f"q{i}" for i in range(1, 7)})

    def test_small_pool_picks_least_recently_asked_questions_first(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "small_pool_2943.db")
            run_migrations(db_path=db_path)

            pool = [{"id": f"q{i}"} for i in range(1, 5)]  # 4 items, 2 per session, N=3
            rng = random.Random(7)

            s1 = select_non_repeating_questions(
                "alice", "system_design", pool, count=2, exclude_recent_sessions=3, rng=rng, db_path=db_path
            )
            s2 = select_non_repeating_questions(
                "alice", "system_design", pool, count=2, exclude_recent_sessions=3, rng=rng, db_path=db_path
            )
            ids1 = {q["id"] for q in s1}
            ids2 = {q["id"] for q in s2}
            self.assertTrue(ids1.isdisjoint(ids2))

            # Pool exhausted inside N=3 window; session 3 must pick session 1's questions (oldest)
            s3 = select_non_repeating_questions(
                "alice", "system_design", pool, count=2, exclude_recent_sessions=3, rng=rng, db_path=db_path
            )
            ids3 = {q["id"] for q in s3}
            self.assertEqual(ids3, ids1)

            # Session 4 must now pick session 2's questions (least recently asked relative to session 3)
            s4 = select_non_repeating_questions(
                "alice", "system_design", pool, count=2, exclude_recent_sessions=3, rng=rng, db_path=db_path
            )
            ids4 = {q["id"] for q in s4}
            self.assertEqual(ids4, ids2)

    def test_history_is_isolated_per_student_and_resettable(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "isolation_2943.db")
            run_migrations(db_path=db_path)

            pool = [{"id": f"q{i}"} for i in range(1, 5)]
            alice_1 = select_non_repeating_questions(
                "alice", "db", pool, count=2, exclude_recent_sessions=2, db_path=db_path
            )
            # Bob has independent history; can receive full pool fresh
            bob_1 = select_non_repeating_questions(
                "bob", "db", pool, count=4, exclude_recent_sessions=2, db_path=db_path
            )
            self.assertEqual(len({q["id"] for q in bob_1}), 4)

            summary_before = get_student_practice_question_history_summary("alice", db_path=db_path)
            self.assertEqual(summary_before["total_exposures"], 2)
            self.assertEqual(summary_before["unique_questions"], 2)

            # Configure N window and validate persistence & bounds
            self.assertEqual(get_student_practice_exclude_window("alice", db_path=db_path), 3)
            set_student_practice_exclude_window("alice", 5, db_path=db_path)
            self.assertEqual(get_student_practice_exclude_window("alice", db_path=db_path), 5)
            with self.assertRaises(ValueError):
                set_student_practice_exclude_window("alice", -1, db_path=db_path)

            # Reset Alice's history -> Alice cleared, Bob intact
            reset_res = reset_student_practice_question_history("alice", db_path=db_path)
            self.assertTrue(reset_res["success"])
            self.assertEqual(reset_res["cleared_count"], 2)
            self.assertEqual(reset_res["summary"]["total_exposures"], 0)

            bob_summary = get_student_practice_question_history_summary("bob", db_path=db_path)
            self.assertEqual(bob_summary["total_exposures"], 4)
            alice_ids = {q["id"] for q in alice_1}
            alice_after = select_non_repeating_questions(
                "alice", "db", pool, count=4, exclude_recent_sessions=2, db_path=db_path
            )
            self.assertTrue(alice_ids.issubset({q["id"] for q in alice_after}))

    def test_integration_with_aptitude_topic_and_extempore_generators(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "generators_2943.db")
            run_migrations(db_path=db_path)

            # 1. Topic practice (DSA easy has 2 items: dsa-e1, dsa-e2)
            t1 = generate_topic_interview_question(
                topic="dsa", difficulty="easy", student_id="stu_gen", exclude_recent_sessions=1, db_path=db_path
            )
            t2 = generate_topic_interview_question(
                topic="dsa", difficulty="easy", student_id="stu_gen", exclude_recent_sessions=1, db_path=db_path
            )
            self.assertNotEqual(t1["question_id"], t2["question_id"])
            self.assertEqual({t1["question_id"], t2["question_id"]}, {"dsa-e1", "dsa-e2"})

            # 2. Aptitude practice with sufficient pool (8 quantitative items, 3 per test, N=2)
            fake_apt_questions = [
                {
                    "id": f"q_apt_{i}",
                    "category": "quantitative",
                    "topic": "Percentages",
                    "difficulty": "medium",
                    "question": f"Quant question {i}",
                    "options": ["10", "20", "30", "40"],
                    "answer": "20",
                    "explanation": f"Explanation {i}",
                }
                for i in range(1, 9)
            ]
            with patch("utils.aptitude_service.load_aptitude_questions", return_value=fake_apt_questions):
                a1 = generate_aptitude_test_set(
                    category="quantitative",
                    num_questions=3,
                    student_id="stu_gen",
                    exclude_recent_sessions=2,
                    db_path=db_path,
                )
                a2 = generate_aptitude_test_set(
                    category="quantitative",
                    num_questions=3,
                    student_id="stu_gen",
                    exclude_recent_sessions=2,
                    db_path=db_path,
                )
                a3 = generate_aptitude_test_set(
                    category="quantitative",
                    num_questions=3,
                    student_id="stu_gen",
                    exclude_recent_sessions=2,
                    db_path=db_path,
                )
            self.assertEqual(len(a1["question_ids"]), 3)
            self.assertEqual(len(a2["question_ids"]), 3)
            self.assertTrue(set(a1["question_ids"]).isdisjoint(set(a2["question_ids"])))
            # Only 2 unseen remain before session 3; session 3 takes both unseen + 1 least recent from session 1
            remaining_unseen = set(q["id"] for q in fake_apt_questions) - set(a1["question_ids"]) - set(a2["question_ids"])
            self.assertTrue(remaining_unseen.issubset(set(a3["question_ids"])))
            overlap_with_a1 = set(a3["question_ids"]) & set(a1["question_ids"])
            overlap_with_a2 = set(a3["question_ids"]) & set(a2["question_ids"])
            self.assertEqual(len(overlap_with_a1), 1)
            self.assertEqual(len(overlap_with_a2), 0)

            # 3. Extempore topic selection
            e1 = get_random_extempore_topic(
                student_id="stu_gen", exclude_recent_sessions=2, db_path=db_path
            )
            e2 = get_random_extempore_topic(
                student_id="stu_gen", exclude_recent_sessions=2, db_path=db_path
            )
            self.assertNotEqual(e1["id"], e2["id"])

    def test_settings_templates_include_reset_practice_history_controls(self):
        profile_html = (REPO_ROOT / "templates" / "profile.html").read_text(encoding="utf-8")
        self.assertIn("practiceHistorySettingsSection", profile_html)
        self.assertIn("/api/settings/practice-history/reset", profile_html)
        self.assertIn("/settings/practice-history/reset", profile_html)
        self.assertIn("btnResetPracticeHistory", profile_html)

        notif_html = (REPO_ROOT / "templates" / "notification_settings.html").read_text(encoding="utf-8")
        self.assertIn("practiceHistorySettingsCard", notif_html)
        self.assertIn("/settings/practice-history/reset", notif_html)

    @unittest.skipUnless(HAS_FLASK, "Flask not installed in current Python environment")
    def test_settings_api_endpoints_get_update_and_reset_history(self):
        from app import create_app

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "routes_2943.db")
            run_migrations(db_path=db_path)
            app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "DATABASE_PATH": db_path})

            # Unauthenticated requests must be rejected
            with app.test_client() as anon:
                self.assertEqual(anon.get("/api/settings/practice-history").status_code, 401)
                self.assertEqual(anon.post("/api/settings/practice-history/reset").status_code, 401)

            select_non_repeating_questions(
                "stu_route_2943",
                "aptitude",
                [{"id": "q1"}, {"id": "q2"}],
                count=2,
                db_path=db_path,
            )

            with app.test_client() as client:
                with client.session_transaction() as sess:
                    sess["user_id"] = "stu_route_2943"

                status_res = client.get("/api/settings/practice-history")
                self.assertEqual(status_res.status_code, 200)
                status_data = status_res.get_json()
                self.assertEqual(status_data["total_exposures"], 2)

                upd_res = client.post(
                    "/api/settings/practice-history",
                    json={"exclude_recent_sessions": 4},
                )
                self.assertEqual(upd_res.status_code, 200)
                self.assertEqual(upd_res.get_json()["exclude_recent_sessions"], 4)

                reset_res = client.post("/api/settings/practice-history/reset", json={})
                self.assertEqual(reset_res.status_code, 200)
                reset_data = reset_res.get_json()
                self.assertTrue(reset_data["success"])
                self.assertEqual(reset_data["cleared_count"], 2)
                self.assertEqual(reset_data["summary"]["total_exposures"], 0)


if __name__ == "__main__":
    unittest.main()
