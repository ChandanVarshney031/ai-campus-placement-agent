import ast
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    import flask  # noqa: F401
    from app import create_app  # noqa: F401

    FLASK_AVAILABLE = True
except Exception:
    FLASK_AVAILABLE = False

from utils.roadmap_checkpoint_service import (
    QUESTIONS_PER_CHECKPOINT,
    RoadmapCheckpointError,
    attach_checkpoints_to_roadmap,
    build_week_checkpoint_quiz,
    get_stored_checkpoints,
    grade_and_save_checkpoint_submission,
    load_checkpoint_question_pool,
)


class RoadmapCheckpointServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "roadmap_checkpoints_test.db")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_week_without_topics_has_no_checkpoint_and_week_with_topics_has_five_questions(self):
        empty_week = {"week": "Week 0", "skills": ["Python"], "topics": []}
        self.assertIsNone(build_week_checkpoint_quiz(empty_week))

        for skills, topics in (
            (["Python"], ["Mutable defaults, generators, sets, context managers"]),
            (["SQL"], ["Joins, indexing, transactions, normalization"]),
            (["React", "JavaScript"], ["React list keys, hooks cleanup, async closures"]),
            (["AWS", "Docker"], ["Cloud models, containers, VPC networking"]),
            (["System Design"], ["Caching, rate limiting, load balancing, sharding"]),
        ):
            quiz = build_week_checkpoint_quiz(
                {"week": "Week 1", "skills": skills, "topics": topics}
            )
            self.assertIsNotNone(quiz)
            self.assertFalse(quiz["uses_ai"])
            self.assertEqual(quiz["total_questions"], QUESTIONS_PER_CHECKPOINT)
            self.assertEqual(len(quiz["questions"]), 5)
            for q in quiz["questions"]:
                self.assertNotIn("correct_index", q)
                self.assertGreaterEqual(len(q["options"]), 2)
                self.assertGreaterEqual(len(q["resources"]), 1)

    def test_grading_suggests_move_on_or_repeat_and_links_missed_questions_to_resources(self):
        pool_by_id = {q["id"]: q for q in load_checkpoint_question_pool()}
        quiz = build_week_checkpoint_quiz(
            {
                "week": "Week 2",
                "skills": ["Python", "SQL"],
                "topics": ["Python data structures and SQL queries"],
            }
        )
        q_ids = [q["id"] for q in quiz["questions"]]

        # Fail scenario: 2 correct, 3 missed -> repeat_week
        answers_low = {}
        for idx, qid in enumerate(q_ids):
            correct_idx = pool_by_id[qid]["correct_index"]
            answers_low[qid] = correct_idx if idx < 2 else (correct_idx + 1) % len(pool_by_id[qid]["options"])

        res_low = grade_and_save_checkpoint_submission(
            payload={
                "analysis_id": "ana_100",
                "week_id": quiz["week_id"],
                "week_label": quiz["week_label"],
                "skills": ["Python", "SQL"],
                "question_ids": q_ids,
                "answers": answers_low,
            },
            student_id="student_a",
            db_path=self.db_path,
        )
        self.assertEqual(res_low["score"], 2)
        self.assertFalse(res_low["passed"])
        self.assertEqual(res_low["recommendation"], "repeat_week")
        self.assertIn("repeat", res_low["recommendation_message"].lower())
        self.assertEqual(len(res_low["missed_questions"]), 3)
        for mq in res_low["missed_questions"]:
            self.assertGreaterEqual(len(mq["resources"]), 1)
            for link in mq["resources"]:
                self.assertTrue(link["title"])
                self.assertTrue(link["url"])

        # Pass scenario: 5 correct -> move_on
        answers_high = {qid: pool_by_id[qid]["correct_index"] for qid in q_ids}
        res_high = grade_and_save_checkpoint_submission(
            payload={
                "analysis_id": "ana_100",
                "week_id": quiz["week_id"],
                "week_label": quiz["week_label"],
                "skills": ["Python", "SQL"],
                "question_ids": q_ids,
                "answers": answers_high,
            },
            student_id="student_a",
            db_path=self.db_path,
        )
        self.assertEqual(res_high["score"], 5)
        self.assertTrue(res_high["passed"])
        self.assertEqual(res_high["recommendation"], "move_on")
        self.assertIn("move on", res_high["recommendation_message"].lower())
        self.assertEqual(res_high["missed_questions"], [])

    def test_results_persist_and_attach_onto_roadmap_weeks_per_student(self):
        pool_by_id = {q["id"]: q for q in load_checkpoint_question_pool()}
        plan = [
            {
                "week": "Week 1",
                "skills": ["Docker"],
                "topics": ["Containers vs VMs and image layers"],
            },
            {
                "week": "Week 2",
                "skills": ["System Design"],
                "topics": [],  # No topics -> no checkpoint
            },
        ]
        attach_checkpoints_to_roadmap(
            plan,
            analysis_id="ana_55",
            student_id="student_alpha",
            db_path=self.db_path,
        )
        self.assertIsNotNone(plan[0]["checkpoint_quiz"])
        self.assertIsNone(plan[0]["checkpoint_result"])
        self.assertIsNone(plan[1]["checkpoint_quiz"])

        q_ids = [q["id"] for q in plan[0]["checkpoint_quiz"]["questions"]]
        answers = {
            qid: (pool_by_id[qid]["correct_index"] + (1 if idx == 0 else 0))
            % len(pool_by_id[qid]["options"])
            for idx, qid in enumerate(q_ids)
        }
        grade_and_save_checkpoint_submission(
            payload={
                "analysis_id": "ana_55",
                "week_id": "Week_1",
                "week_label": "Week 1",
                "skills": ["Docker"],
                "question_ids": q_ids,
                "answers": answers,
            },
            student_id="student_alpha",
            db_path=self.db_path,
        )

        # Reload onto fresh plan object for same student
        fresh_plan = [
            {
                "week": "Week 1",
                "skills": ["Docker"],
                "topics": ["Containers vs VMs and image layers"],
            }
        ]
        attach_checkpoints_to_roadmap(
            fresh_plan,
            analysis_id="ana_55",
            student_id="student_alpha",
            db_path=self.db_path,
        )
        self.assertEqual(fresh_plan[0]["checkpoint_result"]["score"], 4)
        self.assertTrue(fresh_plan[0]["checkpoint_result"]["passed"])

        # Another student should not see student_alpha's result
        self.assertEqual(
            get_stored_checkpoints(
                analysis_id="ana_55",
                student_id="student_beta",
                db_path=self.db_path,
            ),
            {},
        )

    def test_rejects_incomplete_or_invalid_submission(self):
        with self.assertRaises(RoadmapCheckpointError):
            grade_and_save_checkpoint_submission(
                payload={"week_id": "Week_1", "answers": {}},
                student_id="s1",
                db_path=self.db_path,
            )


class RoadmapCheckpointWiringTests(unittest.TestCase):
    def test_blueprint_and_dashboard_template_wiring(self):
        routes_init_path = os.path.join(ROOT, "routes", "__init__.py")
        with open(routes_init_path, "r", encoding="utf-8") as fh:
            init_src = fh.read()
        tree = ast.parse(init_src, filename=routes_init_path)
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        self.assertIn("blueprints.roadmap_checkpoints", imported)
        self.assertIn("app.register_blueprint(roadmap_checkpoints_bp)", init_src)

        analysis_path = os.path.join(ROOT, "routes", "analysis.py")
        with open(analysis_path, "r", encoding="utf-8") as fh:
            self.assertIn("attach_checkpoints_to_roadmap", fh.read())

        dash_path = os.path.join(ROOT, "templates", "dashboard.html")
        with open(dash_path, "r", encoding="utf-8") as fh:
            dash_html = fh.read()
        self.assertIn("roadmap-checkpoint-panel", dash_html)
        self.assertIn("checkpoint-quiz-form", dash_html)
        self.assertIn("roadmap_checkpoints_ui.js", dash_html)


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class RoadmapCheckpointRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_quiz_submit_and_get_stored_checkpoints(self):
        quiz_resp = self.client.post(
            "/api/roadmap/checkpoints/quiz",
            json={
                "week": "Week 1",
                "skills": ["Python"],
                "topics": ["Python generators and sets"],
            },
        )
        self.assertEqual(quiz_resp.status_code, 200)
        quiz = quiz_resp.get_json()["quiz"]
        self.assertEqual(quiz["total_questions"], 5)

        pool_by_id = {q["id"]: q for q in load_checkpoint_question_pool()}
        q_ids = [q["id"] for q in quiz["questions"]]
        answers = {qid: pool_by_id[qid]["correct_index"] for qid in q_ids}

        sub_resp = self.client.post(
            "/api/roadmap/checkpoints/submit",
            json={
                "analysis_id": "ana_route_1",
                "week_id": quiz["week_id"],
                "week_label": quiz["week_label"],
                "question_ids": q_ids,
                "answers": answers,
            },
        )
        self.assertEqual(sub_resp.status_code, 200)
        self.assertEqual(sub_resp.get_json()["result"]["score"], 5)

        get_resp = self.client.get("/api/roadmap/checkpoints?analysis_id=ana_route_1")
        self.assertEqual(get_resp.status_code, 200)
        self.assertIn("Week_1", get_resp.get_json()["results"])


if __name__ == "__main__":
    unittest.main()
