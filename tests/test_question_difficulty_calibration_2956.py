import ast
from datetime import datetime, timedelta, timezone
import os
import sys
import tempfile
import unittest

from bs4 import BeautifulSoup

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    import flask  # noqa: F401
    from app import create_app  # noqa: F401

    FLASK_AVAILABLE = True
except Exception:
    FLASK_AVAILABLE = False

from utils.question_difficulty_calibration_service import (
    MIN_RATINGS_FOR_ADJUSTMENT,
    DifficultyCalibrationError,
    compute_calibration_summary,
    enrich_questions_with_difficulty,
    get_question_calibration,
    list_disagreement_questions,
    moderate_disagreement_question,
    submit_question_difficulty_vote,
)


class QuestionDifficultyCalibrationServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "q_diff_test.db")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_minimum_ratings_required_before_adjusting_and_shows_confidence(self):
        qid = "wf-html-01"
        # Submit 4 unanimous 'too_hard' ratings (< MIN_RATINGS_FOR_ADJUSTMENT = 5)
        for i in range(4):
            res = submit_question_difficulty_vote(
                question_id=qid,
                student_id=f"stu_{i}",
                rating="too_hard",
                nominal_difficulty="Easy",
                answered=True,
                db_path=self.db_path,
            )
            cal = res["calibration"]
            self.assertEqual(cal["displayed_difficulty"], "Easy")
            self.assertFalse(cal["is_adjusted"])
            self.assertEqual(cal["confidence_level"], "low")
            self.assertLess(cal["confidence_score"], 0.40)
            self.assertIn("confidence", cal["confidence_label"].lower())

        # 5th unique student rating crosses minimum threshold -> shifts Easy -> Medium
        res5 = submit_question_difficulty_vote(
            question_id=qid,
            student_id="stu_4",
            rating="too_hard",
            nominal_difficulty="Easy",
            answered=True,
            db_path=self.db_path,
        )
        cal5 = res5["calibration"]
        self.assertEqual(cal5["total_votes"], MIN_RATINGS_FOR_ADJUSTMENT)
        self.assertEqual(cal5["displayed_difficulty"], "Medium")
        self.assertTrue(cal5["is_adjusted"])
        self.assertGreaterEqual(cal5["confidence_score"], 0.50)
        self.assertIn(cal5["confidence_level"], ("medium", "high"))

        # Up to 10 unanimous votes raises confidence to high
        for i in range(5, 10):
            submit_question_difficulty_vote(
                question_id=qid,
                student_id=f"stu_{i}",
                rating="too_hard",
                nominal_difficulty="Easy",
                answered=True,
                db_path=self.db_path,
            )
        cal10 = get_question_calibration(qid, nominal_difficulty="Easy", db_path=self.db_path)
        self.assertEqual(cal10["confidence_level"], "high")
        self.assertGreaterEqual(cal10["confidence_pct"], 70)

    def test_aggregation_and_shift_down_to_easy(self):
        qid = "cf-mod-01"
        # 5 too_easy + 1 about_right shifts Medium -> Easy
        for i in range(5):
            submit_question_difficulty_vote(
                question_id=qid,
                student_id=f"easy_{i}",
                rating="too_easy",
                nominal_difficulty="Medium",
                answered=True,
                db_path=self.db_path,
            )
        submit_question_difficulty_vote(
            question_id=qid,
            student_id="right_1",
            rating="about_right",
            nominal_difficulty="Medium",
            answered=True,
            db_path=self.db_path,
        )

        cal = get_question_calibration(qid, nominal_difficulty="Medium", db_path=self.db_path)
        self.assertEqual(cal["total_votes"], 6)
        self.assertEqual(cal["counts"], {"too_easy": 5, "about_right": 1, "too_hard": 0})
        self.assertEqual(cal["displayed_difficulty"], "Easy")
        self.assertTrue(cal["is_adjusted"])

        # enrich_questions_with_difficulty updates practice question payload cleanly
        questions = [{"id": qid, "difficulty": "medium", "question": "Sample"}]
        enrich_questions_with_difficulty(questions, db_path=self.db_path)
        self.assertEqual(questions[0]["displayed_difficulty"], "Easy")
        self.assertEqual(questions[0]["difficulty"], "easy")
        self.assertEqual(questions[0]["nominal_difficulty"], "Medium")

    def test_abuse_limits_dedup_edit_cap_burst_limit_and_answered_guard(self):
        qid = "q_abuse_test"
        t0 = datetime(2026, 7, 1, 10, 0, tzinfo=timezone.utc)

        # Must be marked answered=True
        with self.assertRaises(DifficultyCalibrationError):
            submit_question_difficulty_vote(
                question_id=qid,
                student_id="stu_a",
                rating="too_easy",
                answered=False,
                db_path=self.db_path,
            )

        # Invalid rating label rejected
        with self.assertRaises(DifficultyCalibrationError):
            submit_question_difficulty_vote(
                question_id=qid,
                student_id="stu_a",
                rating="impossible",
                answered=True,
                db_path=self.db_path,
            )

        # Same student revising vote does not inflate total_votes and stops after max_edits_per_question=3
        submit_question_difficulty_vote(
            question_id=qid,
            student_id="stu_a",
            rating="too_easy",
            answered=True,
            now_utc=t0,
            db_path=self.db_path,
        )
        for edit_idx, next_rating in enumerate(("about_right", "too_hard", "too_easy"), start=1):
            res = submit_question_difficulty_vote(
                question_id=qid,
                student_id="stu_a",
                rating=next_rating,
                answered=True,
                now_utc=t0 + timedelta(seconds=edit_idx),
                db_path=self.db_path,
            )
            self.assertTrue(res["updated_existing"])
            self.assertEqual(res["calibration"]["total_votes"], 1)

        with self.assertRaises(DifficultyCalibrationError) as flip_err:
            submit_question_difficulty_vote(
                question_id=qid,
                student_id="stu_a",
                rating="about_right",
                answered=True,
                now_utc=t0 + timedelta(seconds=10),
                db_path=self.db_path,
            )
        self.assertEqual(flip_err.exception.status_code, 429)

        # Burst rate limit across multiple questions for one student (max_per_window=4 in test)
        for idx in range(4):
            submit_question_difficulty_vote(
                question_id=f"q_burst_{idx}",
                student_id="stu_burst",
                rating="about_right",
                answered=True,
                now_utc=t0 + timedelta(seconds=idx),
                max_per_window=4,
                db_path=self.db_path,
            )
        with self.assertRaises(DifficultyCalibrationError) as burst_err:
            submit_question_difficulty_vote(
                question_id="q_burst_overflow",
                student_id="stu_burst",
                rating="about_right",
                answered=True,
                now_utc=t0 + timedelta(seconds=20),
                max_per_window=4,
                db_path=self.db_path,
            )
        self.assertEqual(burst_err.exception.status_code, 429)

    def test_large_disagreement_flags_question_for_moderators_and_supports_moderation(self):
        qid = "q_polarized_split"
        # 3 too_easy + 3 too_hard => disagreement_index = 1.0, suppresses auto-adjust, flags moderator
        for i in range(3):
            submit_question_difficulty_vote(
                question_id=qid,
                student_id=f"split_e_{i}",
                rating="too_easy",
                nominal_difficulty="Medium",
                answered=True,
                db_path=self.db_path,
            )
            submit_question_difficulty_vote(
                question_id=qid,
                student_id=f"split_h_{i}",
                rating="too_hard",
                nominal_difficulty="Medium",
                answered=True,
                db_path=self.db_path,
            )

        flagged = list_disagreement_questions(db_path=self.db_path)
        self.assertEqual(len(flagged), 1)
        row = flagged[0]
        self.assertEqual(row["question_id"], qid)
        self.assertEqual(row["disagreement_index"], 1.0)
        self.assertTrue(row["large_disagreement"])
        self.assertFalse(row["is_adjusted"])
        self.assertEqual(row["displayed_difficulty"], "Medium")
        self.assertEqual(row["confidence_level"], "low")

        # Moderator can override difficulty or reset votes
        overridden = moderate_disagreement_question(
            question_id=qid,
            action="override",
            moderator_id="mod_1",
            override_difficulty="Hard",
            note="Clarified prompt edge cases",
            db_path=self.db_path,
        )
        self.assertEqual(overridden["displayed_difficulty"], "Hard")
        self.assertEqual(overridden["moderation_status"], "override")

        dismissed = moderate_disagreement_question(
            question_id=qid,
            action="dismiss",
            moderator_id="mod_1",
            db_path=self.db_path,
        )
        self.assertFalse(dismissed["large_disagreement"])

        reset_cal = moderate_disagreement_question(
            question_id=qid,
            action="reset_votes",
            moderator_id="mod_1",
            db_path=self.db_path,
        )
        self.assertEqual(reset_cal["total_votes"], 0)


class QuestionDifficultyWiringTests(unittest.TestCase):
    def test_blueprint_docs_templates_and_practice_hooks(self):
        self.assertTrue(
            os.path.isfile(os.path.join(ROOT, "docs", "question_difficulty_calibration.md"))
        )

        routes_init = os.path.join(ROOT, "routes", "__init__.py")
        with open(routes_init, "r", encoding="utf-8") as fh:
            src = fh.read()
        tree = ast.parse(src, filename=routes_init)
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        self.assertIn("blueprints.question_difficulty", imported)
        self.assertIn("app.register_blueprint(question_difficulty_bp)", src)

        mod_tpl = os.path.join(ROOT, "templates", "admin_question_disagreements.html")
        with open(mod_tpl, "r", encoding="utf-8") as fh:
            soup = BeautifulSoup(fh.read(), "html.parser")
        self.assertIsNotNone(soup.find(id="modDiffAlert"))

        with open(os.path.join(ROOT, "templates", "admin_moderation.html"), "r", encoding="utf-8") as fh:
            self.assertIn('href="/admin/question-disagreements"', fh.read())

        for tpl_name in ("web_fundamentals.html", "cloud_fundamentals.html"):
            with open(os.path.join(ROOT, "templates", tpl_name), "r", encoding="utf-8") as fh:
                self.assertIn("question_difficulty_widget.js", fh.read())


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class QuestionDifficultyRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_rate_lookup_and_moderator_auth(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "stu_route_2956"

        # Rating before answering returns 400
        bad = self.client.post(
            "/api/question-difficulty/rate",
            json={"question_id": "wf-html-01", "rating": "too_easy", "answered": False},
        )
        self.assertEqual(bad.status_code, 400)

        ok = self.client.post(
            "/api/question-difficulty/rate",
            json={"question_id": "wf-html-01", "rating": "too_hard", "nominal_difficulty": "Easy", "answered": True},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.get_json()["calibration"]["total_votes"], 1)

        # Unprivileged student cannot access moderator disagreements route
        denied = self.client.get("/api/admin/question-disagreements")
        self.assertEqual(denied.status_code, 403)

        # Moderator session succeeds
        with self.client.session_transaction() as sess:
            sess["role"] = "moderator"
        allowed = self.client.get("/api/admin/question-disagreements")
        self.assertEqual(allowed.status_code, 200)


if __name__ == "__main__":
    unittest.main()
