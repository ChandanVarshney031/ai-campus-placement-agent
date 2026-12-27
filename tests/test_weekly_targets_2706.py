import ast
from datetime import date, timedelta
import os
import sqlite3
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

from utils.weekly_targets_service import (
    WeeklyTargetsError,
    clear_weekly_targets,
    evaluate_and_send_midweek_reminder,
    get_week_bounds,
    get_weekly_momentum_state,
    log_networking_message,
    save_weekly_targets,
)


def _init_tracker_and_notification_tables(db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS job_applications (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Applied',
            application_date TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS email_notification_preferences (
            student_id TEXT PRIMARY KEY,
            email TEXT,
            email_enabled INTEGER NOT NULL DEFAULT 1,
            notify_deadline_reminder INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    conn.commit()
    conn.close()


class WeeklyTargetsServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "weekly_targets_test.db")
        _init_tracker_and_notification_tables(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def _insert_app(self, student_id: str, app_date: date, idx: int) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            INSERT INTO job_applications (id, student_id, company_name, role_title, application_date)
            VALUES (?, ?, ?, ?, ?)
            """,
            (f"app_{app_date.isoformat()}_{idx}", student_id, "Acme", "SDE", app_date.isoformat()),
        )
        conn.commit()
        conn.close()

    def _set_notif_prefs(
        self, student_id: str, email: str, email_enabled: int, notify_deadline_reminder: int
    ) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            INSERT OR REPLACE INTO email_notification_preferences
            (student_id, email, email_enabled, notify_deadline_reminder)
            VALUES (?, ?, ?, ?)
            """,
            (student_id, email, email_enabled, notify_deadline_reminder),
        )
        conn.commit()
        conn.close()

    def test_set_change_and_clear_targets_and_count_tracker_applications(self):
        wednesday = date(2026, 6, 17)  # Wednesday of 2026-W25
        monday, _ = get_week_bounds(wednesday)

        # Log 3 applications in tracker BEFORE setting a target
        for i in range(3):
            self._insert_app("stu_1", monday + timedelta(days=i % 2), i)

        state = save_weekly_targets(
            "stu_1",
            applications_target=5,
            networking_target=2,
            midweek_reminder_enabled=True,
            reference_date=wednesday,
            db_path=self.db_path,
        )
        self.assertTrue(state["targets_configured"])
        self.assertEqual(state["applications_target"], 5)
        self.assertEqual(state["networking_target"], 2)
        self.assertEqual(state["applications_this_week"], 3)
        self.assertEqual(state["applications_pct"], 60.0)
        self.assertTrue(state["is_behind"])

        # Change target to 3 applications and log 2 networking messages -> met
        log_networking_message(
            "stu_1", recipient_name="Riya", company="Beta", sent_date=monday.isoformat(), reference_date=wednesday, db_path=self.db_path
        )
        log_networking_message(
            "stu_1", recipient_name="Karan", company="Gamma", sent_date=wednesday.isoformat(), reference_date=wednesday, db_path=self.db_path
        )
        updated = save_weekly_targets(
            "stu_1",
            applications_target=3,
            networking_target=2,
            reference_date=wednesday,
            db_path=self.db_path,
        )
        self.assertTrue(updated["current_week_met"])
        self.assertEqual(updated["streak_weeks"], 1)

        # Clear targets cleanly while logged activity counts remain
        cleared = clear_weekly_targets("stu_1", reference_date=wednesday, db_path=self.db_path)
        self.assertFalse(cleared["targets_configured"])
        self.assertIsNone(cleared["applications_target"])
        self.assertIsNone(cleared["networking_target"])
        self.assertEqual(cleared["applications_this_week"], 3)
        self.assertEqual(cleared["networking_this_week"], 2)
        self.assertEqual(cleared["streak_weeks"], 0)

        with self.assertRaises(WeeklyTargetsError):
            save_weekly_targets("stu_1", applications_target=0, networking_target=0, db_path=self.db_path)

    def test_streak_resets_only_after_a_missed_completed_week(self):
        # Current week: Wednesday 2026-06-17
        wednesday = date(2026, 6, 17)
        this_monday, _ = get_week_bounds(wednesday)
        prev_monday_1 = this_monday - timedelta(days=7)
        prev_monday_2 = this_monday - timedelta(days=14)

        save_weekly_targets(
            "stu_streak",
            applications_target=2,
            networking_target=1,
            reference_date=wednesday,
            db_path=self.db_path,
        )

        # Week -2 and Week -1 met target; current week has 0 so far (midweek)
        for wk_mon in (prev_monday_2, prev_monday_1):
            self._insert_app("stu_streak", wk_mon, 1)
            self._insert_app("stu_streak", wk_mon + timedelta(days=1), 2)
            log_networking_message(
                "stu_streak",
                recipient_name="Alumnus",
                sent_date=wk_mon.isoformat(),
                reference_date=wednesday,
                db_path=self.db_path,
            )

        midweek_state = get_weekly_momentum_state(
            "stu_streak", reference_date=wednesday, db_path=self.db_path
        )
        # Current unfinished week does NOT wipe out the 2-week completed streak
        self.assertEqual(midweek_state["streak_weeks"], 2)
        self.assertFalse(midweek_state["current_week_met"])

        # Now move forward 7 days WITHOUT finishing that week -> it became a missed completed week -> streak resets to 0
        next_tuesday = wednesday + timedelta(days=6)  # 2026-06-23 (next week)
        after_miss = get_weekly_momentum_state(
            "stu_streak", reference_date=next_tuesday, db_path=self.db_path
        )
        self.assertEqual(after_miss["streak_weeks"], 0)

    def test_midweek_reminder_respects_notification_settings(self):
        wednesday = date(2026, 6, 17)
        tuesday = date(2026, 6, 16)
        sent_log = []

        def fake_sender(email: str, subject: str, body: str) -> bool:
            sent_log.append((email, subject, body))
            return True

        save_weekly_targets(
            "stu_notif",
            applications_target=3,
            networking_target=None,
            midweek_reminder_enabled=True,
            reference_date=wednesday,
            db_path=self.db_path,
        )

        # Master email switch OFF -> blocked
        self._set_notif_prefs("stu_notif", "stu@example.com", email_enabled=0, notify_deadline_reminder=1)
        r1 = evaluate_and_send_midweek_reminder(
            "stu_notif", reference_date=wednesday, email_sender=fake_sender, db_path=self.db_path
        )
        self.assertFalse(r1["sent"])
        self.assertEqual(r1["reason"], "blocked_by_notification_settings")
        self.assertEqual(sent_log, [])

        # Reminder switch OFF -> blocked
        self._set_notif_prefs("stu_notif", "stu@example.com", email_enabled=1, notify_deadline_reminder=0)
        r2 = evaluate_and_send_midweek_reminder(
            "stu_notif", reference_date=wednesday, email_sender=fake_sender, db_path=self.db_path
        )
        self.assertFalse(r2["sent"])
        self.assertEqual(r2["reason"], "blocked_by_notification_settings")

        # Both enabled, but Tuesday (not midweek yet) -> wait
        self._set_notif_prefs("stu_notif", "stu@example.com", email_enabled=1, notify_deadline_reminder=1)
        r3 = evaluate_and_send_midweek_reminder(
            "stu_notif", reference_date=tuesday, email_sender=fake_sender, db_path=self.db_path
        )
        self.assertFalse(r3["sent"])
        self.assertEqual(r3["reason"], "not_midweek_yet")

        # Wednesday while behind & notification settings enabled -> sends once
        r4 = evaluate_and_send_midweek_reminder(
            "stu_notif", reference_date=wednesday, email_sender=fake_sender, db_path=self.db_path
        )
        self.assertTrue(r4["sent"])
        self.assertEqual(len(sent_log), 1)
        self.assertEqual(sent_log[0][0], "stu@example.com")

        # Repeated run same week -> idempotent skip
        r5 = evaluate_and_send_midweek_reminder(
            "stu_notif", reference_date=wednesday, email_sender=fake_sender, db_path=self.db_path
        )
        self.assertFalse(r5["sent"])
        self.assertEqual(r5["reason"], "already_sent_this_week")


class WeeklyTargetsWiringAndTemplateTests(unittest.TestCase):
    def test_blueprint_registered_and_template_elements_present(self):
        routes_init = os.path.join(ROOT, "routes", "__init__.py")
        with open(routes_init, "r", encoding="utf-8") as fh:
            src = fh.read()
        tree = ast.parse(src, filename=routes_init)
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        self.assertIn("blueprints.weekly_targets", imported)
        self.assertIn("app.register_blueprint(weekly_targets_bp)", src)

        tpl_path = os.path.join(ROOT, "templates", "weekly_targets.html")
        with open(tpl_path, "r", encoding="utf-8") as fh:
            soup = BeautifulSoup(fh.read(), "html.parser")
        self.assertIsNone(soup.find("main"), "base.html already provides main landmark")
        for el_id in (
            "weeklyTargetsForm",
            "wtAppsTarget",
            "wtNetTarget",
            "wtMidweekReminder",
            "btnClearWeeklyTargets",
            "wtStreakValue",
            "wtNetworkingLogForm",
        ):
            self.assertIsNotNone(soup.find(id=el_id), msg=f"Missing #{el_id}")

        for rel_path in (
            os.path.join("templates", "index.html"),
            os.path.join("templates", "applications.html"),
        ):
            with open(os.path.join(ROOT, rel_path), "r", encoding="utf-8") as fh:
                self.assertIn('href="/weekly-targets"', fh.read(), msg=f"Missing link in {rel_path}")


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class WeeklyTargetsRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_weekly_targets_endpoints(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "stu_route_2706"

        page = self.client.get("/weekly-targets")
        self.assertEqual(page.status_code, 200)
        self.assertIn("no-store", page.headers.get("Cache-Control", ""))

        post_res = self.client.post(
            "/api/weekly-targets/targets",
            json={"applications_target": 4, "networking_target": 2, "midweek_reminder_enabled": True},
        )
        self.assertEqual(post_res.status_code, 200)
        self.assertEqual(post_res.get_json()["state"]["applications_target"], 4)

        clr_res = self.client.post("/api/weekly-targets/clear")
        self.assertEqual(clr_res.status_code, 200)
        self.assertFalse(clr_res.get_json()["state"]["targets_configured"])


if __name__ == "__main__":
    unittest.main()
