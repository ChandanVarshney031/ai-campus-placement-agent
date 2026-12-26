"""Tests for Issue #2947: Per-user notification categories & timezone-aware quiet hours."""

from datetime import datetime, time, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config
from db.migrations import run_migrations
from utils.notification_policy_service import (
    evaluate_notification_delivery,
    flush_deferred_notifications,
    get_quiet_hours_settings,
    is_category_channel_enabled,
    is_time_in_quiet_window,
    list_deferred_notifications,
    normalize_notification_category,
    set_category_preference,
    update_quiet_hours_settings,
)
from utils.sms_reminder_service import (
    send_sms_reminder,
    start_sms_verification,
    verify_sms_otp,
)


class TestNotificationCategoriesAndQuietHours2947(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "test_notif_policy.db")
        self._orig_db = config.DATABASE_PATH
        config.DATABASE_PATH = self.db_path
        run_migrations(self.db_path)

    def tearDown(self):
        config.DATABASE_PATH = self._orig_db
        self._tmpdir.cleanup()

    def test_individual_category_toggles_are_isolated_per_user(self):
        alice = "alice-cat"
        bob = "bob-cat"

        self.assertEqual(normalize_notification_category("deadline_reminder"), "deadlines")
        self.assertEqual(normalize_notification_category("streak_reminder"), "streak_reminders")
        self.assertEqual(normalize_notification_category("system_alert"), "system_messages")

        # Disable streak_reminders and system_messages for Alice while keeping deadlines on
        set_category_preference(alice, "deadlines", enabled=True, email_enabled=True, in_app_enabled=True, db_path=self.db_path)
        set_category_preference(alice, "streak_reminders", enabled=False, db_path=self.db_path)
        set_category_preference(alice, "system_messages", enabled=True, email_enabled=False, in_app_enabled=True, db_path=self.db_path)

        self.assertTrue(is_category_channel_enabled(alice, "deadlines", "email", db_path=self.db_path))
        self.assertFalse(is_category_channel_enabled(alice, "streak_reminders", "email", db_path=self.db_path))
        self.assertFalse(is_category_channel_enabled(alice, "streak_reminders", "in_app", db_path=self.db_path))
        self.assertFalse(is_category_channel_enabled(alice, "system_messages", "email", db_path=self.db_path))
        self.assertTrue(is_category_channel_enabled(alice, "system_messages", "in_app", db_path=self.db_path))

        # Bob remains completely independent with default categories enabled
        self.assertTrue(is_category_channel_enabled(bob, "streak_reminders", "email", db_path=self.db_path))
        self.assertTrue(is_category_channel_enabled(bob, "system_messages", "email", db_path=self.db_path))

    def test_quiet_hour_boundaries_in_student_timezone_and_dst(self):
        # 1. Pure clock window boundary [22:00, 07:00) (start inclusive, end exclusive)
        self.assertFalse(is_time_in_quiet_window(time(21, 59), "22:00", "07:00"))
        self.assertTrue(is_time_in_quiet_window(time(22, 0), "22:00", "07:00"))
        self.assertTrue(is_time_in_quiet_window(time(2, 30), "22:00", "07:00"))
        self.assertTrue(is_time_in_quiet_window(time(6, 59), "22:00", "07:00"))
        self.assertFalse(is_time_in_quiet_window(time(7, 0), "22:00", "07:00"))

        # Daytime quiet window [13:00, 15:00)
        self.assertFalse(is_time_in_quiet_window(time(12, 59), "13:00", "15:00"))
        self.assertTrue(is_time_in_quiet_window(time(13, 0), "13:00", "15:00"))
        self.assertFalse(is_time_in_quiet_window(time(15, 0), "13:00", "15:00"))

        # 2. Student in Asia/Kolkata (+05:30): 22:00 IST == 16:30 UTC; 07:00 IST == 01:30 UTC
        student = "student-ist-qh"
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS student_timezone_settings (user_id TEXT PRIMARY KEY, timezone_id TEXT NOT NULL DEFAULT 'UTC')"
            )
            conn.execute(
                "INSERT OR REPLACE INTO student_timezone_settings (user_id, timezone_id) VALUES (?, ?)",
                (student, "Asia/Kolkata"),
            )
            conn.commit()
        update_quiet_hours_settings(
            student,
            quiet_hours_enabled=True,
            quiet_start="22:00",
            quiet_end="07:00",
            db_path=self.db_path,
        )

        # 16:29 UTC -> 21:59 IST (allowed); 16:30 UTC -> 22:00 IST (suppressed/deferred)
        before_quiet = datetime(2026, 4, 10, 16, 29, tzinfo=timezone.utc)
        at_quiet_start = datetime(2026, 4, 10, 16, 30, tzinfo=timezone.utc)
        at_quiet_end = datetime(2026, 4, 11, 1, 30, tzinfo=timezone.utc)

        res_before = evaluate_notification_delivery(
            student, "deadlines", "email", now_dt=before_quiet, queue_on_defer=False, db_path=self.db_path
        )
        res_start = evaluate_notification_delivery(
            student, "deadlines", "email", now_dt=at_quiet_start, queue_on_defer=False, db_path=self.db_path
        )
        res_end = evaluate_notification_delivery(
            student, "deadlines", "email", now_dt=at_quiet_end, queue_on_defer=False, db_path=self.db_path
        )

        self.assertTrue(res_before["allowed"])
        self.assertFalse(res_start["allowed"])
        self.assertEqual(res_start["action"], "deferred")
        self.assertEqual(res_start["timezone_id"], "Asia/Kolkata")
        self.assertEqual(res_start["deliver_after_utc"], "2026-04-11T01:30:00+00:00")
        self.assertTrue(res_end["allowed"])

        # 3. DST boundary in America/New_York on Fall Back day (2026-11-01):
        # Quiet start 22:00 EDT (2026-11-01 02:00 UTC on Nov 1 vs evening Nov 1 2026-11-02T03:00Z = 22:00 EST!)
        # 2026-11-01T11:59Z is 06:59 EST? No, before 02:00 Nov 1 it's EDT (-04:00), after 02:00 Nov 1 it's EST (-05:00):
        # 2026-11-01T11:59Z == 06:59 EST (quiet!); 2026-11-01T12:00Z == 07:00 EST (quiet ends!).
        us_student = "student-us-dst"
        update_quiet_hours_settings(
            us_student,
            quiet_hours_enabled=True,
            quiet_start="22:00",
            quiet_end="07:00",
            timezone_id="America/New_York",
            db_path=self.db_path,
        )
        still_quiet_est = datetime(2026, 11, 1, 11, 59, tzinfo=timezone.utc)
        ended_est = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
        self.assertFalse(
            evaluate_notification_delivery(
                us_student, "deadlines", "email", now_dt=still_quiet_est, queue_on_defer=False, db_path=self.db_path
            )["allowed"]
        )
        self.assertTrue(
            evaluate_notification_delivery(
                us_student, "deadlines", "email", now_dt=ended_est, queue_on_defer=False, db_path=self.db_path
            )["allowed"]
        )

    def test_defer_vs_drop_rules_and_flush_after_quiet_hours(self):
        student = "student-rules"
        update_quiet_hours_settings(
            student,
            quiet_hours_enabled=True,
            quiet_start="22:00",
            quiet_end="07:00",
            timezone_id="Asia/Kolkata",
            db_path=self.db_path,
        )

        during_night = datetime(2026, 4, 10, 17, 30, tzinfo=timezone.utc)  # 23:00 IST (crosses midnight to 07:00 IST)

        # 1. Deadlines -> deferred until 07:00 IST (01:30 UTC next day)
        d_res = evaluate_notification_delivery(
            student,
            "deadlines",
            "email",
            now_dt=during_night,
            defer_payload={"title": "Google OA Deadline"},
            db_path=self.db_path,
        )
        self.assertEqual(d_res["action"], "deferred")
        self.assertIsNotNone(d_res["deferred_id"])
        self.assertEqual(d_res["deliver_after_utc"], "2026-04-11T01:30:00+00:00")

        # 2. Streak reminder crossing midnight -> dropped (stale after midnight)
        st_drop = evaluate_notification_delivery(
            student, "streak_reminders", "push", now_dt=during_night, db_path=self.db_path
        )
        self.assertEqual(st_drop["action"], "dropped")
        self.assertEqual(st_drop["reason"], "quiet_hours_dropped_stale_after_midnight")

        # 3. Same-day quiet window for streak reminder [14:00, 16:00) IST -> deferred until 16:00 IST
        update_quiet_hours_settings(
            student, quiet_start="14:00", quiet_end="16:00", db_path=self.db_path
        )
        afternoon_ist = datetime(2026, 4, 11, 9, 0, tzinfo=timezone.utc)  # 14:30 IST
        st_defer = evaluate_notification_delivery(
            student,
            "streak_reminders",
            "push",
            now_dt=afternoon_ist,
            defer_payload={"title": "Keep your streak"},
            db_path=self.db_path,
        )
        self.assertEqual(st_defer["action"], "deferred")
        self.assertEqual(st_defer["deliver_after_utc"], "2026-04-11T10:30:00+00:00")  # 16:00 IST

        # 4. System messages: routine dropped, critical bypasses quiet hours
        sys_routine = evaluate_notification_delivery(
            student, "system_messages", "in_app", priority="normal", now_dt=afternoon_ist, db_path=self.db_path
        )
        sys_critical = evaluate_notification_delivery(
            student, "system_messages", "email", priority="critical", now_dt=afternoon_ist, db_path=self.db_path
        )
        self.assertEqual(sys_routine["action"], "dropped")
        self.assertTrue(sys_critical["allowed"])
        self.assertEqual(sys_critical["reason"], "critical_priority_bypass")

        # 5. Flush deferred notifications once quiet hours end (both queued messages deliver)
        dispatched = []
        pending_before = list_deferred_notifications(student, status="pending", db_path=self.db_path)
        self.assertEqual(len(pending_before), 2)

        after_quiet = datetime(2026, 4, 11, 10, 31, tzinfo=timezone.utc)  # Past 16:00 IST & 07:00 IST
        flush_res = flush_deferred_notifications(
            lambda item: dispatched.append(item) is None,
            now_dt=after_quiet,
            user_id=student,
            db_path=self.db_path,
        )
        self.assertEqual(flush_res["sent"], 2)
        self.assertEqual(len(dispatched), 2)
        self.assertEqual(list_deferred_notifications(student, status="pending", db_path=self.db_path), [])

    def test_sms_sender_respects_category_and_quiet_hours(self):
        student = "student-sms-policy"
        start_sms_verification(
            student_id=student,
            phone_number="+919876543210",
            db_path=self.db_path,
            provider_sender=lambda phone, msg: {"provider": "test"},
            fixed_otp_for_test="123456",
        )
        verify_sms_otp(
            student_id=student,
            code="123456",
            db_path=self.db_path,
            provider_sender=lambda phone, msg: {"provider": "test"},
        )

        update_quiet_hours_settings(
            student,
            quiet_hours_enabled=True,
            quiet_start="22:00",
            quiet_end="07:00",
            timezone_id="Asia/Kolkata",
            db_path=self.db_path,
        )
        sent_messages = []

        # During quiet hours (23:00 IST -> 17:30 UTC) -> suppressed & deferred
        night_res = send_sms_reminder(
            student_id=student,
            reminder_type="deadline",
            message_text="TCS cutoff tomorrow",
            now_dt=datetime(2026, 4, 10, 17, 30, tzinfo=timezone.utc),
            db_path=self.db_path,
            provider_sender=lambda phone, msg: sent_messages.append(msg) or {"provider": "test"},
        )
        self.assertFalse(night_res["sent"])
        self.assertEqual(night_res["action"], "deferred")
        self.assertEqual(sent_messages, [])

        # Disable deadlines category -> blocked even in daytime
        set_category_preference(student, "deadlines", enabled=False, db_path=self.db_path)
        day_disabled = send_sms_reminder(
            student_id=student,
            reminder_type="deadline",
            message_text="TCS cutoff tomorrow",
            now_dt=datetime(2026, 4, 11, 5, 0, tzinfo=timezone.utc),  # 10:30 IST
            db_path=self.db_path,
            provider_sender=lambda phone, msg: sent_messages.append(msg) or {"provider": "test"},
        )
        self.assertFalse(day_disabled["sent"])
        self.assertEqual(day_disabled["reason"], "category_deadlines_disabled")

        # Re-enable deadlines in daytime -> sends normally
        set_category_preference(student, "deadlines", enabled=True, db_path=self.db_path)
        day_ok = send_sms_reminder(
            student_id=student,
            reminder_type="deadline",
            message_text="TCS cutoff tomorrow",
            now_dt=datetime(2026, 4, 11, 5, 0, tzinfo=timezone.utc),
            db_path=self.db_path,
            provider_sender=lambda phone, msg: sent_messages.append(msg) or {"provider": "test"},
        )
        self.assertTrue(day_ok["sent"])
        self.assertEqual(len(sent_messages), 1)

    def test_ui_and_route_wiring_present(self):
        tpl = (PROJECT_ROOT / "templates" / "notification_preferences.html").read_text(encoding="utf-8")
        self.assertIn('id="quietTimezoneSelect"', tpl)
        self.assertIn('id="deadlinesQuietAction"', tpl)
        self.assertIn('id="streakQuietAction"', tpl)
        self.assertIn('id="systemQuietAction"', tpl)
        self.assertIn("/api/notifications/quiet-hours", tpl)

        auth_py = (PROJECT_ROOT / "routes" / "auth.py").read_text(encoding="utf-8")
        self.assertIn("/api/notifications/quiet-hours", auth_py)
        self.assertEqual(get_quiet_hours_settings("unconfigured", db_path=self.db_path)["timezone_id"], "UTC")


if __name__ == "__main__":
    unittest.main()
