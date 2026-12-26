"""
Tests for Issue #2436: Campus Drive Registration & Live Coordinator Roster.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.drive_registration_service import (
    DriveRegistrationError,
    evaluate_student_eligibility,
    get_coordinator_drive_roster,
    list_drives_for_student,
    open_drive_registration,
    register_for_drive,
    set_drive_registration_open,
    withdraw_from_drive,
)
from utils.utc_datetime import parse_utc_datetime

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestDriveRegistration2436(unittest.TestCase):
    def _open_sample_drive(self, db_path: str) -> dict:
        return open_drive_registration(
            company_name="NovaTech",
            role_title="Backend Engineer",
            drive_date="2026-10-20",
            registration_deadline="2026-10-15T18:00:00+00:00",
            min_cgpa=7.5,
            allowed_departments=["CSE", "IT"],
            allowed_grad_year=2026,
            max_backlogs=0,
            actor_id="coord_1",
            actor_role="coordinator",
            now="2026-10-01T09:00:00+00:00",
            db_path=db_path,
        )

    def test_only_eligible_students_can_register_and_rule_is_explained(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "reg_elig.db")
            drive = self._open_sample_drive(db_path)

            # Failing CGPA, branch, grad year, and backlogs all yield clear rule explanations
            ineligible_profile = {
                "full_name": "Karan Mehta",
                "department": "MECH",
                "grad_year": 2027,
                "cgpa": 6.8,
                "active_backlogs": 1,
            }
            ev = evaluate_student_eligibility(drive, ineligible_profile)
            self.assertFalse(ev["eligible"])
            joined = " ".join(ev["reasons"])
            self.assertIn("7.50", joined)
            self.assertIn("6.80", joined)
            self.assertIn("CSE, IT", joined)
            self.assertIn("MECH", joined)
            self.assertIn("2026", joined)
            self.assertIn("backlog", joined.lower())

            with self.assertRaises(DriveRegistrationError) as ctx:
                register_for_drive(
                    drive_id=drive["id"],
                    student_id="stu_bad",
                    student_profile=ineligible_profile,
                    now="2026-10-02T10:00:00+00:00",
                    db_path=db_path,
                )
            self.assertEqual(ctx.exception.status_code, 403)
            self.assertGreaterEqual(len(ctx.exception.reasons), 4)

            # Student listing also surfaces the explanation and disables can_register
            listed = list_drives_for_student(
                student_id="stu_bad",
                student_profile=ineligible_profile,
                now="2026-10-02T10:00:00+00:00",
                db_path=db_path,
            )
            self.assertFalse(listed[0]["can_register"])
            self.assertFalse(listed[0]["eligibility"]["eligible"])

            # Eligible student registers cleanly
            eligible_profile = {
                "full_name": "Diya Nair",
                "roll_number": "22CSE011",
                "department": "Computer Science",
                "grad_year": 2026,
                "cgpa": 8.4,
                "active_backlogs": 0,
            }
            reg = register_for_drive(
                drive_id=drive["id"],
                student_id="stu_ok",
                student_profile=eligible_profile,
                now="2026-10-02T10:00:00+00:00",
                db_path=db_path,
            )
            self.assertEqual(reg["registration"]["status"], "registered")
            self.assertEqual(reg["drive"]["registered_count"], 1)

    def test_registration_and_withdrawal_close_automatically_at_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "reg_deadline.db")
            drive = self._open_sample_drive(db_path)

            eligible_profile = {
                "full_name": "Aarav Rao",
                "department": "CSE",
                "grad_year": 2026,
                "cgpa": 8.1,
                "active_backlogs": 0,
            }
            # Register 1 minute before deadline succeeds
            register_for_drive(
                drive_id=drive["id"],
                student_id="stu_early",
                student_profile=eligible_profile,
                now="2026-10-15T17:59:00+00:00",
                db_path=db_path,
            )

            # Exactly at deadline: drive automatically closes
            listed_at_deadline = list_drives_for_student(
                student_id="stu_late",
                student_profile=eligible_profile,
                now="2026-10-15T18:00:00+00:00",
                db_path=db_path,
            )[0]
            self.assertFalse(listed_at_deadline["effective_open"])
            self.assertTrue(listed_at_deadline["deadline_passed"])
            self.assertEqual(listed_at_deadline["status"], "closed")
            self.assertEqual(listed_at_deadline["closed_reason"], "deadline_passed")
            self.assertFalse(listed_at_deadline["can_register"])

            with self.assertRaises(DriveRegistrationError) as late_ctx:
                register_for_drive(
                    drive_id=drive["id"],
                    student_id="stu_late",
                    student_profile=eligible_profile,
                    now="2026-10-15T18:00:01+00:00",
                    db_path=db_path,
                )
            self.assertEqual(late_ctx.exception.status_code, 400)
            self.assertIn("deadline", late_ctx.exception.message.lower())

            # Withdrawal after deadline is also blocked
            with self.assertRaises(DriveRegistrationError) as late_w_ctx:
                withdraw_from_drive(
                    drive_id=drive["id"],
                    student_id="stu_early",
                    reason="Exam clash",
                    now="2026-10-15T18:05:00+00:00",
                    db_path=db_path,
                )
            self.assertEqual(late_w_ctx.exception.status_code, 400)

    def test_withdraw_before_deadline_records_timestamp_and_updates_live_coordinator_roster(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "reg_live.db")
            drive = self._open_sample_drive(db_path)

            s1 = {"full_name": "Sneha Iyer", "roll_number": "22CSE005", "department": "CSE", "grad_year": 2026, "cgpa": 8.6, "active_backlogs": 0}
            s2 = {"full_name": "Vikash Singh", "roll_number": "22IT019", "department": "IT", "grad_year": 2026, "cgpa": 7.9, "active_backlogs": 0}

            register_for_drive(
                drive_id=drive["id"],
                student_id="stu_1",
                student_profile=s1,
                now="2026-10-03T10:00:00+00:00",
                db_path=db_path,
            )
            register_for_drive(
                drive_id=drive["id"],
                student_id="stu_2",
                student_profile=s2,
                now="2026-10-03T11:00:00+00:00",
                db_path=db_path,
            )

            roster_before = get_coordinator_drive_roster(
                drive_id=drive["id"],
                actor_role="coordinator",
                now="2026-10-03T12:00:00+00:00",
                db_path=db_path,
            )
            self.assertEqual(roster_before["registered_count"], 2)
            self.assertEqual(roster_before["withdrawn_count"], 0)
            self.assertEqual({p["student_id"] for p in roster_before["participants"]}, {"stu_1", "stu_2"})

            # Withdraw stu_1 before deadline
            withdraw_res = withdraw_from_drive(
                drive_id=drive["id"],
                student_id="stu_1",
                reason="Accepted another offer",
                now="2026-10-04T09:30:00+00:00",
                db_path=db_path,
            )
            w_ts = withdraw_res["registration"]["withdrawn_at"]
            self.assertEqual(w_ts, "2026-10-04T09:30:00+00:00")
            parsed_ts, has_time = parse_utc_datetime(w_ts)
            self.assertIsNotNone(parsed_ts)
            self.assertTrue(has_time)

            # Coordinator sees updated live count (1) and withdrawal with timestamp
            roster_after = get_coordinator_drive_roster(
                drive_id=drive["id"],
                actor_role="admin",
                now="2026-10-04T10:00:00+00:00",
                db_path=db_path,
            )
            self.assertEqual(roster_after["registered_count"], 1)
            self.assertEqual(roster_after["withdrawn_count"], 1)
            self.assertEqual([p["student_id"] for p in roster_after["participants"]], ["stu_2"])
            self.assertEqual(roster_after["withdrawals"][0]["student_id"], "stu_1")
            self.assertEqual(roster_after["withdrawals"][0]["withdrawn_at"], "2026-10-04T09:30:00+00:00")
            self.assertEqual(roster_after["withdrawals"][0]["withdrawal_reason"], "Accepted another offer")

            # Student can re-register before deadline
            re_reg = register_for_drive(
                drive_id=drive["id"],
                student_id="stu_1",
                student_profile=s1,
                now="2026-10-05T08:00:00+00:00",
                db_path=db_path,
            )
            self.assertEqual(re_reg["drive"]["registered_count"], 2)
            self.assertIsNone(re_reg["registration"]["withdrawn_at"])

    def test_manual_close_and_coordinator_only_guard_and_profile_db_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "reg_guard.db")
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE student_profiles (
                    student_id TEXT PRIMARY KEY,
                    full_name TEXT,
                    department TEXT,
                    grad_year INTEGER,
                    cgpa REAL
                )
                """
            )
            conn.execute(
                "INSERT INTO student_profiles VALUES ('stu_db', 'Riya Sen', 'CSE', 2026, 8.8)"
            )
            conn.commit()
            conn.close()

            with self.assertRaises(DriveRegistrationError) as ctx:
                open_drive_registration(
                    company_name="BetaCorp",
                    role_title="SDE",
                    drive_date="2026-10-25",
                    registration_deadline="2026-10-20T18:00:00+00:00",
                    actor_id="stu_db",
                    actor_role="student",
                    db_path=db_path,
                )
            self.assertEqual(ctx.exception.status_code, 403)

            drive = self._open_sample_drive(db_path)
            # Register using stored student_profiles record
            reg = register_for_drive(
                drive_id=drive["id"],
                student_id="stu_db",
                student_profile={"active_backlogs": 0},
                now="2026-10-02T10:00:00+00:00",
                db_path=db_path,
            )
            self.assertEqual(reg["registration"]["full_name"], "Riya Sen")

            # Student cannot fetch coordinator roster
            with self.assertRaises(DriveRegistrationError) as r_ctx:
                get_coordinator_drive_roster(
                    drive_id=drive["id"],
                    actor_role="student",
                    db_path=db_path,
                )
            self.assertEqual(r_ctx.exception.status_code, 403)

            # Coordinator closes registration manually
            closed = set_drive_registration_open(
                drive_id=drive["id"],
                is_open=False,
                actor_role="coordinator",
                now="2026-10-03T10:00:00+00:00",
                db_path=db_path,
            )
            self.assertFalse(closed["effective_open"])
            self.assertEqual(closed["closed_reason"], "manually_closed")

    def test_template_renders_and_passes_wiring_audit(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "drive_registration.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")))
        env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
        env.globals["csrf_token"] = lambda: "test-csrf"
        rendered = env.get_template("drive_registration.html").render(
            drives=[],
            student_id="stu_demo",
            is_coordinator=True,
            actor_role="coordinator",
            request=type("Req", (), {"path": "/drive-registration"})(),
            session={"user_id": "stu_demo", "user_role": "coordinator"},
        )
        self.assertIn("Campus Drive Registration", rendered)
        self.assertIn("Live Coordinator Participant Roster", rendered)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_flow_when_flask_installed(self):
        import config
        from routes import create_app

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "flask_reg.db")
            orig_db = config.Config.DATABASE_PATH
            config.Config.DATABASE_PATH = db_path
            try:
                app = create_app()
                app.config["TESTING"] = True
                app.config["WTF_CSRF_ENABLED"] = False

                with app.test_client() as stu:
                    r_forbidden = stu.post(
                        "/api/admin/drive-registration/drives",
                        json={"company_name": "X", "role_title": "Y", "drive_date": "2026-11-01", "registration_deadline": "2026-10-30T12:00:00Z"},
                    )
                    self.assertEqual(r_forbidden.status_code, 403)
            finally:
                config.Config.DATABASE_PATH = orig_db


if __name__ == "__main__":
    unittest.main()
