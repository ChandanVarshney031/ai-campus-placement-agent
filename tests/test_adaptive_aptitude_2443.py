import json
import os
import tempfile
import unittest
from pathlib import Path

from utils.adaptive_aptitude_service import (
    AdaptiveAptitudeError,
    DIFFICULTY_ORDER,
    compute_next_difficulty_state,
    get_adaptive_session_state,
    load_adaptive_question_bank,
    start_adaptive_aptitude_session,
    submit_adaptive_answer,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

try:
    from routes import create_app  # type: ignore

    _HAS_FLASK_APP = True
except Exception:
    create_app = None
    _HAS_FLASK_APP = False

try:
    import jinja2  # type: ignore

    _HAS_JINJA2 = True
except Exception:
    jinja2 = None
    _HAS_JINJA2 = False


class TestAdaptiveAptitude2443(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db_path = self._tmp.name
        self.bank = load_adaptive_question_bank()
        self.by_id = {q["id"]: q for q in self.bank}

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)

    def test_curated_bank_has_balanced_difficulties_and_valid_answers(self):
        self.assertGreaterEqual(len(self.bank), 36)
        seen_ids = set()
        counts = {d: 0 for d in DIFFICULTY_ORDER}
        for q in self.bank:
            qid = q["id"]
            self.assertNotIn(qid, seen_ids)
            seen_ids.add(qid)
            diff = q["difficulty"]
            self.assertIn(diff, DIFFICULTY_ORDER)
            counts[diff] += 1
            opts = q["options"]
            self.assertGreaterEqual(len(opts), 4)
            self.assertEqual(len({o.lower() for o in opts}), len(opts))
            self.assertIn(q["answer"], opts)
            self.assertTrue(str(q["explanation"]).strip())
        for d in DIFFICULTY_ORDER:
            self.assertGreaterEqual(counts[d], 12, f"Expected >= 12 {d} questions")

    def test_difficulty_increases_after_consecutive_correct_and_decreases_after_misses(self):
        # Step up: medium -> hard after 2 consecutive correct answers
        d1, cs1, ms1, _ = compute_next_difficulty_state("medium", True, 0, 0)
        self.assertEqual((d1, cs1, ms1), ("medium", 1, 0))
        d2, cs2, ms2, _ = compute_next_difficulty_state(d1, True, cs1, ms1)
        self.assertEqual((d2, cs2, ms2), ("hard", 0, 0))

        # Capped at hard
        d3, _, _, _ = compute_next_difficulty_state("hard", True, 1, 0)
        self.assertEqual(d3, "hard")

        # Step down: hard -> medium after 2 consecutive misses
        m1, c_m1, w_m1, _ = compute_next_difficulty_state("hard", False, 0, 0)
        self.assertEqual((m1, c_m1, w_m1), ("hard", 0, 1))
        m2, c_m2, w_m2, _ = compute_next_difficulty_state(m1, False, c_m1, w_m1)
        self.assertEqual((m2, c_m2, w_m2), ("medium", 0, 0))

        # Miss interrupts correct streak before promotion
        s1, cs, ms, _ = compute_next_difficulty_state("easy", True, 0, 0)
        self.assertEqual((s1, cs, ms), ("easy", 1, 0))
        s2, cs, ms, _ = compute_next_difficulty_state(s1, False, cs, ms)
        self.assertEqual((s2, cs, ms), ("easy", 0, 1))
        s3, cs, ms, _ = compute_next_difficulty_state(s2, True, cs, ms)
        self.assertEqual((s3, cs, ms), ("easy", 1, 0))

    def test_fixed_length_test_never_repeats_and_reports_level_and_topic_accuracy(self):
        session = start_adaptive_aptitude_session(
            "stu_adapt_up",
            category="all",
            num_questions=10,
            initial_difficulty="medium",
            seed=42,
            db_path=self.db_path,
        )
        self.assertEqual(session["total_questions"], 10)
        self.assertFalse(session["completed"])
        first_q = session["current_question"]
        self.assertEqual(first_q["difficulty"], "medium")
        self.assertNotIn("answer", first_q)
        self.assertNotIn("explanation", first_q)

        asked_ids = []
        curr = first_q
        final_res = None
        for idx in range(10):
            asked_ids.append(curr["id"])
            correct_ans = self.by_id[curr["id"]]["answer"]
            res = submit_adaptive_answer(
                "stu_adapt_up",
                session["session_id"],
                question_id=curr["id"],
                selected_answer=correct_ans,
                seed=42 + idx,
                db_path=self.db_path,
            )
            if idx < 9:
                self.assertFalse(res["completed"])
                if idx == 1:
                    self.assertEqual(res["current_difficulty"], "hard")
                curr = res["current_question"]
            else:
                self.assertTrue(res["completed"])
                final_res = res

        # All 10 questions were distinct
        self.assertEqual(len(asked_ids), 10)
        self.assertEqual(len(set(asked_ids)), 10)

        report = final_res["report"]
        self.assertEqual(report["total_questions"], 10)
        self.assertEqual(report["correct_count"], 10)
        self.assertEqual(report["accuracy_percentage"], 100.0)
        self.assertEqual(report["highest_difficulty_reached"], "hard")
        self.assertIn("Advanced", report["estimated_level"])
        self.assertTrue(len(report["topic_accuracy"]) >= 4)
        for topic_row in report["topic_accuracy"]:
            self.assertEqual(topic_row["accuracy_percentage"], 100.0)
            self.assertFalse(topic_row["is_weak"])

        # Re-reading completed session returns exact final report
        fetched = get_adaptive_session_state(
            "stu_adapt_up",
            session["session_id"],
            db_path=self.db_path,
        )
        self.assertTrue(fetched["completed"])
        self.assertEqual(fetched["report"]["estimated_level"], report["estimated_level"])

    def test_consecutive_misses_lower_difficulty_and_flag_weak_topics(self):
        session = start_adaptive_aptitude_session(
            "stu_adapt_down",
            category="all",
            num_questions=6,
            initial_difficulty="medium",
            seed=7,
            db_path=self.db_path,
        )
        curr = session["current_question"]
        asked = []
        last_res = None
        for idx in range(6):
            asked.append(curr["id"])
            # Miss first 3 questions, answer last 3 correctly
            q_master = self.by_id[curr["id"]]
            chosen = (
                [o for o in q_master["options"] if o != q_master["answer"]][0]
                if idx < 3
                else q_master["answer"]
            )
            last_res = submit_adaptive_answer(
                "stu_adapt_down",
                session["session_id"],
                question_id=curr["id"],
                selected_answer=chosen,
                seed=7 + idx,
                db_path=self.db_path,
            )
            if idx == 1:
                self.assertEqual(last_res["current_difficulty"], "easy")
            if not last_res["completed"]:
                curr = last_res["current_question"]

        self.assertEqual(len(set(asked)), 6)
        report = last_res["report"]
        self.assertEqual(report["correct_count"], 3)
        self.assertEqual(report["accuracy_percentage"], 50.0)
        self.assertTrue(len(report["weak_topics"]) >= 1)
        self.assertTrue(report["estimated_level"])

    def test_fixed_aptitude_tests_and_templates_remain_intact(self):
        fixed_tpl = (REPO_ROOT / "templates" / "aptitude.html").read_text(encoding="utf-8")
        self.assertIn("/api/aptitude/start", fixed_tpl)
        self.assertIn("/api/aptitude/submit", fixed_tpl)
        self.assertIn("/aptitude/adaptive", fixed_tpl)

        adaptive_tpl = (REPO_ROOT / "templates" / "adaptive_aptitude.html").read_text(encoding="utf-8")
        self.assertIn("/api/aptitude/adaptive/start", adaptive_tpl)
        self.assertIn("Estimated Level", adaptive_tpl)
        self.assertIn("Topic-Wise Accuracy", adaptive_tpl)

        if _HAS_JINJA2:
            env = jinja2.Environment()
            env.parse(fixed_tpl, filename="templates/aptitude.html")
            env.parse(adaptive_tpl, filename="templates/adaptive_aptitude.html")

    def test_session_ownership_enforced(self):
        session = start_adaptive_aptitude_session(
            "owner_student",
            num_questions=5,
            db_path=self.db_path,
        )
        with self.assertRaises(AdaptiveAptitudeError) as ctx:
            get_adaptive_session_state("other_student", session["session_id"], db_path=self.db_path)
        self.assertEqual(ctx.exception.status_code, 404)


@unittest.skipUnless(_HAS_FLASK_APP, "Flask app dependencies not installed")
class TestAdaptiveAptitudeRoutes2443(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.app = create_app(
            {"TESTING": True, "DATABASE_PATH": self._tmp.name, "WTF_CSRF_ENABLED": False}
        )
        self.client = self.app.test_client()
        self.by_id = {q["id"]: q for q in load_adaptive_question_bank()}

    def tearDown(self):
        if os.path.exists(self._tmp.name):
            os.unlink(self._tmp.name)

    def test_adaptive_page_and_api_end_to_end(self):
        page = self.client.get("/aptitude/adaptive")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Adaptive Aptitude Assessment", page.data)

        start = self.client.post(
            "/api/aptitude/adaptive/start",
            json={"category": "all", "num_questions": 4, "initial_difficulty": "medium"},
        )
        self.assertEqual(start.status_code, 201)
        data = start.get_json()
        sid = data["session_id"]
        q = data["current_question"]

        for _ in range(4):
            ans_resp = self.client.post(
                f"/api/aptitude/adaptive/{sid}/answer",
                json={
                    "question_id": q["id"],
                    "selected_answer": self.by_id[q["id"]]["answer"],
                },
            )
            self.assertEqual(ans_resp.status_code, 200)
            payload = ans_resp.get_json()
            if payload["completed"]:
                self.assertIn("estimated_level", payload["report"])
                self.assertIn("topic_accuracy", payload["report"])
                break
            q = payload["current_question"]


if __name__ == "__main__":
    unittest.main()
