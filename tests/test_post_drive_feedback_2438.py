import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from utils.post_drive_feedback_service import (
    DEFAULT_MIN_RESPONSES,
    PostDriveFeedbackError,
    create_placement_drive,
    get_drive_feedback_summary,
    list_drives_for_student,
    send_post_drive_feedback_invites,
    set_drive_feedback_enabled,
    submit_anonymous_drive_feedback,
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


class TestPostDriveFeedback2438(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db_path = self._tmp.name
        self.drive = create_placement_drive(
            company_name="Stripe Campus Drive",
            role_title="SDE Intern",
            drive_date="2026-12-20",
            feedback_enabled=True,
            registered_student_ids=["stu_1", "stu_2", "stu_3", "stu_4"],
            db_path=self.db_path,
        )

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)

    def test_minimum_threshold_hides_aggregates_until_met_then_shows_averages_and_themes(self):
        self.assertEqual(DEFAULT_MIN_RESPONSES, 3)

        # Send invites to registered students
        invites = send_post_drive_feedback_invites(self.drive["id"], db_path=self.db_path)
        self.assertEqual(invites["invites_sent"], 4)

        # 2 responses -> below threshold (3): aggregates & themes must remain hidden
        submit_anonymous_drive_feedback(
            drive_id=self.drive["id"],
            student_id="stu_1",
            payload={
                "process_rating": 4,
                "communication_rating": 3,
                "difficulty_rating": 4,
                "timing_rating": 2,
                "comment": "Interview schedule had a long delay and unclear waiting slots.",
            },
            db_path=self.db_path,
        )
        submit_anonymous_drive_feedback(
            drive_id=self.drive["id"],
            student_id="stu_2",
            payload={
                "process_rating": 5,
                "communication_rating": 4,
                "difficulty_rating": 4,
                "timing_rating": 3,
                "comment": "Clear communication overall, though timing had a slight delay.",
            },
            db_path=self.db_path,
        )

        below = get_drive_feedback_summary(self.drive["id"], db_path=self.db_path)
        self.assertFalse(below["threshold_met"])
        self.assertEqual(below["response_count"], 2)
        self.assertIsNone(below["averages"])
        self.assertEqual(below["themes"], [])

        # 3rd response reaches threshold -> coordinator sees averages + themes
        submit_anonymous_drive_feedback(
            drive_id=self.drive["id"],
            student_id="stu_3",
            payload={
                "process_rating": 3,
                "communication_rating": 2,
                "difficulty_rating": 5,
                "timing_rating": 4,
                "comment": "Technical DSA round was very tough and instructions were unclear.",
            },
            db_path=self.db_path,
        )

        above = get_drive_feedback_summary(self.drive["id"], db_path=self.db_path)
        self.assertTrue(above["threshold_met"])
        self.assertEqual(above["response_count"], 3)
        self.assertAlmostEqual(above["averages"]["process_rating"], 4.0)
        self.assertAlmostEqual(above["averages"]["communication_rating"], 3.0)
        self.assertAlmostEqual(above["averages"]["difficulty_rating"], 4.33)
        self.assertAlmostEqual(above["averages"]["timing_rating"], 3.0)
        theme_names = {t["theme"] for t in above["themes"]}
        self.assertIn("Schedule Delays & Waiting Time", theme_names)
        self.assertIn("Communication & Instructions", theme_names)

        # Stored anonymous response rows carry no student identifier
        with sqlite3.connect(self.db_path) as conn:
            cols = [row[1] for row in conn.execute("PRAGMA table_info(post_drive_feedback_responses)")]
            self.assertNotIn("student_id", cols)
            self.assertNotIn("responder_token", cols)

    def test_students_can_submit_only_once_per_drive_and_must_be_registered(self):
        submit_anonymous_drive_feedback(
            drive_id=self.drive["id"],
            student_id="stu_1",
            payload={
                "process_rating": 5,
                "communication_rating": 5,
                "difficulty_rating": 4,
                "timing_rating": 5,
                "comment": "Smooth process!",
            },
            db_path=self.db_path,
        )

        # Duplicate attempt by same student rejected with 409
        with self.assertRaises(PostDriveFeedbackError) as dup_ctx:
            submit_anonymous_drive_feedback(
                drive_id=self.drive["id"],
                student_id="stu_1",
                payload={
                    "process_rating": 1,
                    "communication_rating": 1,
                    "difficulty_rating": 1,
                    "timing_rating": 1,
                },
                db_path=self.db_path,
            )
        self.assertEqual(dup_ctx.exception.status_code, 409)

        # Unregistered student blocked with 403
        with self.assertRaises(PostDriveFeedbackError) as unreg_ctx:
            submit_anonymous_drive_feedback(
                drive_id=self.drive["id"],
                student_id="unregistered_stu",
                payload={
                    "process_rating": 4,
                    "communication_rating": 4,
                    "difficulty_rating": 3,
                    "timing_rating": 4,
                },
                db_path=self.db_path,
            )
        self.assertEqual(unreg_ctx.exception.status_code, 403)

        # Drive status reflects `already_submitted` for stu_1 and `is_registered=False` for outsider
        for_stu1 = {d["id"]: d for d in list_drives_for_student("stu_1", db_path=self.db_path)}
        self.assertTrue(for_stu1[self.drive["id"]]["already_submitted"])
        for_outsider = {
            d["id"]: d for d in list_drives_for_student("unregistered_stu", db_path=self.db_path)
        }
        self.assertFalse(for_outsider[self.drive["id"]]["is_registered"])

    def test_form_can_be_disabled_and_reenabled_per_drive(self):
        other_drive = create_placement_drive(
            company_name="OpenDrive Tech",
            role_title="Analyst",
            feedback_enabled=True,
            db_path=self.db_path,
        )

        updated = set_drive_feedback_enabled(self.drive["id"], False, db_path=self.db_path)
        self.assertFalse(updated["feedback_enabled"])

        # Disabled drive blocks submissions & invites
        with self.assertRaises(PostDriveFeedbackError) as dis_ctx:
            submit_anonymous_drive_feedback(
                drive_id=self.drive["id"],
                student_id="stu_2",
                payload={
                    "process_rating": 4,
                    "communication_rating": 4,
                    "difficulty_rating": 4,
                    "timing_rating": 4,
                },
                db_path=self.db_path,
            )
        self.assertEqual(dis_ctx.exception.status_code, 403)

        with self.assertRaises(PostDriveFeedbackError):
            send_post_drive_feedback_invites(self.drive["id"], db_path=self.db_path)

        # Other drive stays enabled and unaffected
        res = submit_anonymous_drive_feedback(
            drive_id=other_drive["id"],
            student_id="stu_2",
            payload={
                "process_rating": 5,
                "communication_rating": 4,
                "difficulty_rating": 3,
                "timing_rating": 5,
            },
            db_path=self.db_path,
        )
        self.assertTrue(res["submitted"])

    def test_template_and_nav_wiring(self):
        tpl = (REPO_ROOT / "templates" / "post_drive_feedback.html").read_text(encoding="utf-8")
        for marker in (
            "drive-feedback-form",
            "coordinatorSummarySection",
            "btn-toggle-drive-feedback",
            "btn-send-drive-invites",
            "Free-Text Themes",
        ):
            self.assertIn(marker, tpl)

        base_tpl = (REPO_ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('href="/post-drive-feedback"', base_tpl)

        if _HAS_JINJA2:
            env = jinja2.Environment()
            env.parse(tpl, filename="templates/post_drive_feedback.html")


@unittest.skipUnless(_HAS_FLASK_APP, "Flask app dependencies not installed")
class TestPostDriveFeedbackRoutes2438(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.app = create_app(
            {"TESTING": True, "DATABASE_PATH": self._tmp.name, "WTF_CSRF_ENABLED": False}
        )
        self.client = self.app.test_client()

    def tearDown(self):
        if os.path.exists(self._tmp.name):
            os.unlink(self._tmp.name)

    def test_student_submission_and_coordinator_authorization(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "stu_route_1"
            sess["is_admin"] = False

        # Non-admin student cannot access coordinator endpoints
        unauth = self.client.post(
            "/api/admin/post-drive-feedback/drives",
            json={"company_name": "X Corp", "role_title": "SDE"},
        )
        self.assertEqual(unauth.status_code, 403)


if __name__ == "__main__":
    unittest.main()
