"""Tests for Issue #2949: Per-user timezone storage, streak/reminder boundaries, migration & DST."""

from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config
from db.migrations import get_applied_migrations, run_migrations
from db.streaks import (
    get_streak_reference_date,
    get_student_streak,
    record_preparation_activity,
)
from utils.application_deadline_reminders import get_upcoming_deadline_reminders
from utils.streak_analytics import build_streak_and_weekly_digest, record_daily_checkin
from utils.user_timezone_service import (
    get_user_local_day_window_utc,
    get_user_reference_date,
    get_user_timezone,
    get_user_timezone_metadata,
    is_valid_timezone_name,
    migrate_existing_streak_data,
    set_user_timezone,
    sync_browser_timezone,
)
from utils.vocab_practice_service import load_vocab_bank, record_vocab_quiz_answer


class TestUserTimezoneStreaks2949(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "test_tz_streaks.db")
        self._orig_db = config.DATABASE_PATH
        config.DATABASE_PATH = self.db_path
        run_migrations(self.db_path)

    def tearDown(self):
        config.DATABASE_PATH = self._orig_db
        self._tmpdir.cleanup()

    def test_browser_default_timezone_persisted_and_manual_choice_protected(self):
        u_browser = "student-browser-in"
        u_other = "student-ny"

        # First sync from browser sets default per user
        synced = sync_browser_timezone(u_browser, "Asia/Kolkata", db_path=self.db_path)
        self.assertEqual(synced["timezone_id"], "Asia/Kolkata")
        self.assertTrue(synced["auto_detect"])
        self.assertEqual(synced["source"], "browser")
        self.assertEqual(get_user_timezone(u_browser, db_path=self.db_path), "Asia/Kolkata")

        # Separate user stays isolated and defaults to browser on get_user_timezone hint
        self.assertEqual(
            get_user_timezone(u_other, browser_timezone="America/New_York", db_path=self.db_path),
            "America/New_York",
        )
        self.assertEqual(get_user_timezone(u_browser, db_path=self.db_path), "Asia/Kolkata")

        # Explicit manual override is NOT overwritten by later browser syncs
        manual = set_user_timezone(u_browser, "Europe/London", auto_detect=False, db_path=self.db_path)
        self.assertEqual(manual["timezone_id"], "Europe/London")
        self.assertFalse(manual["auto_detect"])
        self.assertEqual(manual["source"], "manual")

        after_sync = sync_browser_timezone(u_browser, "Asia/Tokyo", db_path=self.db_path)
        self.assertFalse(after_sync["overridden_manual"])
        self.assertEqual(get_user_timezone(u_browser, db_path=self.db_path), "Europe/London")

        self.assertFalse(is_valid_timezone_name("Mars/Olympus"))
        with self.assertRaises(ValueError):
            set_user_timezone(u_browser, "Invalid/Zone", db_path=self.db_path)

    def test_india_midnight_boundary_prevents_530am_ist_streak_break(self):
        student = "student-ist"
        sync_browser_timezone(student, "Asia/Kolkata", db_path=self.db_path)

        # Student practices at 01:00 IST on Apr 10 (= Apr 9 19:30 UTC), then 22:00 IST on Apr 11 (= Apr 11 16:30 UTC)
        # Under UTC rollover this would falsely log Apr 9 and break the streak on Apr 11 at 05:30 IST!
        day1_instant = datetime(2026, 4, 9, 19, 30, tzinfo=timezone.utc)   # 2026-04-10 01:00 IST
        day2_instant = datetime(2026, 4, 11, 16, 30, tzinfo=timezone.utc)  # 2026-04-11 22:00 IST

        res1 = record_preparation_activity(
            student,
            "coding_practice",
            now_utc=day1_instant,
            db_path=self.db_path,
        )
        self.assertEqual(res1["last_activity_date"], "2026-04-10")
        self.assertEqual(res1["current_streak"], 1)
        self.assertEqual(res1["timezone"], "Asia/Kolkata")

        # Check just after 05:30 IST on Apr 11 (00:05 UTC): in IST it is STILL Apr 11 (yesterday = Apr 10)
        morning_after_utc_midnight = datetime(2026, 4, 11, 0, 5, tzinfo=timezone.utc)
        chk = get_student_streak(student, now_utc=morning_after_utc_midnight, db_path=self.db_path)
        self.assertEqual(chk["current_streak"], 1)
        self.assertFalse(chk["active_today"])

        res2 = record_preparation_activity(
            student,
            "coding_practice",
            now_utc=day2_instant,
            db_path=self.db_path,
        )
        self.assertEqual(res2["last_activity_date"], "2026-04-11")
        self.assertEqual(res2["current_streak"], 2)
        self.assertEqual(res2["longest_streak"], 2)
        self.assertEqual(res2["total_active_days"], 2)

        # Just before midnight IST (18:29 UTC -> 23:59 IST Apr 11) vs just after (18:31 UTC -> 00:01 IST Apr 12)
        before_ist_midnight = datetime(2026, 4, 11, 18, 29, tzinfo=timezone.utc)
        after_ist_midnight = datetime(2026, 4, 11, 18, 31, tzinfo=timezone.utc)
        self.assertEqual(
            get_streak_reference_date(now_utc=before_ist_midnight, student_id=student, db_path=self.db_path)[0],
            "2026-04-11",
        )
        self.assertEqual(
            get_streak_reference_date(now_utc=after_ist_midnight, student_id=student, db_path=self.db_path)[0],
            "2026-04-12",
        )

    def test_weekly_digest_vocab_streaks_and_reminders_use_user_timezone(self):
        student = "student-ist-reminders"
        sync_browser_timezone(student, "Asia/Kolkata", db_path=self.db_path)

        # At 2026-04-10T19:00:00Z it is 2026-04-11 00:30 IST (Apr 11 in India, Apr 10 in UTC)
        utc_instant = datetime(2026, 4, 10, 19, 0, tzinfo=timezone.utc)

        # 1. Daily prep checkin & weekly digest
        checkin = record_daily_checkin(
            user_id=student,
            category="dsa_coding",
            minutes_spent=30,
            now_utc=utc_instant,
            db_path=self.db_path,
        )
        self.assertEqual(checkin["checkin_date"], "2026-04-11")
        digest = build_streak_and_weekly_digest(
            user_id=student,
            now_utc=utc_instant,
            db_path=self.db_path,
        )
        self.assertEqual(digest["as_of_date"], "2026-04-11")
        self.assertEqual(digest["timezone"], "Asia/Kolkata")
        self.assertEqual(digest["streaks"]["current_streak_days"], 1)

        # 2. Vocabulary daily streak
        first_word_id = load_vocab_bank()["words"][0]["id"]
        vocab_res = record_vocab_quiz_answer(
            student_id=student,
            word_id=first_word_id,
            selected_index=0,
            now=utc_instant,
            db_path=self.db_path,
        )
        self.assertEqual(vocab_res["student_stats"]["last_practice_date"], "2026-04-11")
        self.assertEqual(vocab_res["student_stats"]["timezone"], "Asia/Kolkata")

        # 3. Deadline reminders day boundary at 2026-04-10T19:00:00Z (= Apr 11 in IST vs Apr 10 in UTC)
        apps = [{"id": "app-1", "company_name": "Acme", "deadline": "2026-04-11"}]
        ist_rem = get_upcoming_deadline_reminders(
            apps, within_days=3, student_id=student, timezone_name="Asia/Kolkata", now_utc=utc_instant
        )
        utc_rem = get_upcoming_deadline_reminders(
            apps, within_days=3, student_id="student-utc", timezone_name="UTC", now_utc=utc_instant
        )
        self.assertEqual(ist_rem[0]["days_left"], 0)
        self.assertEqual(utc_rem[0]["days_left"], 1)

    def test_existing_streak_data_migrated_without_losing_days(self):
        # Build a legacy database WITHOUT 025_user_timezone_and_streak_migration
        legacy_db = str(Path(self._tmpdir.name) / "legacy_streaks.db")
        conn = sqlite3.connect(legacy_db)
        conn.execute(
            """
            CREATE TABLE preparation_activity_log (
                id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                activity_date TEXT NOT NULL,
                activity_type TEXT NOT NULL,
                metadata_json TEXT DEFAULT '{}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(student_id, activity_date, activity_type)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE student_streaks (
                student_id TEXT PRIMARY KEY,
                current_streak INTEGER NOT NULL DEFAULT 0,
                longest_streak INTEGER NOT NULL DEFAULT 0,
                last_activity_date TEXT,
                total_active_days INTEGER NOT NULL DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        # Student 1 has 4 granular days; Student 2 has legacy summary-only 5-day streak missing 3 log rows
        for idx, d in enumerate(["2026-04-07", "2026-04-08", "2026-04-09", "2026-04-10"]):
            conn.execute(
                "INSERT INTO preparation_activity_log (id, student_id, activity_date, activity_type) VALUES (?, ?, ?, ?)",
                (f"legacy-1-{idx}", "legacy-s1", d, "coding_practice"),
            )
        conn.execute(
            "INSERT INTO student_streaks VALUES ('legacy-s1', 4, 4, '2026-04-10', 4, CURRENT_TIMESTAMP)"
        )
        for idx, d in enumerate(["2026-04-09", "2026-04-10"]):
            conn.execute(
                "INSERT INTO preparation_activity_log (id, student_id, activity_date, activity_type) VALUES (?, ?, ?, ?)",
                (f"legacy-2-{idx}", "legacy-s2", d, "resume_analysis"),
            )
        conn.execute(
            "INSERT INTO student_streaks VALUES ('legacy-s2', 5, 6, '2026-04-10', 6, CURRENT_TIMESTAMP)"
        )
        conn.commit()
        conn.close()

        # Run migration twice to prove zero data loss and idempotency
        res_first = migrate_existing_streak_data(db_path=legacy_db, default_timezone="UTC")
        res_second = migrate_existing_streak_data(db_path=legacy_db, default_timezone="UTC")
        self.assertEqual(res_second["tagged_activity_rows"], 0)
        self.assertEqual(res_second["backfilled_legacy_days"], 0)

        # Assign browser timezone Asia/Kolkata and inspect streaks at Apr 11 05:35 IST (Apr 11 00:05 UTC)
        sync_browser_timezone("legacy-s1", "Asia/Kolkata", db_path=legacy_db)
        sync_browser_timezone("legacy-s2", "Asia/Kolkata", db_path=legacy_db)
        check_now = datetime(2026, 4, 11, 0, 5, tzinfo=timezone.utc)

        s1 = get_student_streak("legacy-s1", now_utc=check_now, db_path=legacy_db)
        self.assertEqual(s1["total_active_days"], 4)
        self.assertEqual(s1["current_streak"], 4)
        self.assertEqual(s1["longest_streak"], 4)

        s2 = get_student_streak("legacy-s2", now_utc=check_now, db_path=legacy_db)
        self.assertEqual(s2["total_active_days"], 6)
        self.assertEqual(s2["current_streak"], 6)
        self.assertEqual(s2["longest_streak"], 6)

        self.assertGreaterEqual(res_first["backfilled_legacy_days"], 4)

        # Full DB migration list includes 025_user_timezone_and_streak_migration
        with sqlite3.connect(self.db_path) as check_conn:
            applied = get_applied_migrations(check_conn.cursor())
        self.assertIn("025_user_timezone_and_streak_migration", applied)

    def test_timezone_change_retains_all_days_and_updates_subsequent_rollover(self):
        student = "student-traveler"
        set_user_timezone(student, "Asia/Kolkata", auto_detect=False, db_path=self.db_path)

        # Practice 3 days in IST: Apr 8, Apr 9, Apr 10
        for d_utc in (
            datetime(2026, 4, 8, 12, 0, tzinfo=timezone.utc),
            datetime(2026, 4, 9, 12, 0, tzinfo=timezone.utc),
            datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc),
        ):
            record_preparation_activity(student, "prep_note", now_utc=d_utc, db_path=self.db_path)

        # User changes timezone to America/New_York
        set_user_timezone(student, "America/New_York", auto_detect=False, db_path=self.db_path)

        # At 2026-04-11T19:00:00Z (= 2026-04-11 15:00 EDT), none of the 3 IST days were lost
        after_move = datetime(2026, 4, 11, 19, 0, tzinfo=timezone.utc)
        res = record_preparation_activity(student, "coding_practice", now_utc=after_move, db_path=self.db_path)
        self.assertEqual(res["total_active_days"], 4)
        self.assertEqual(res["current_streak"], 4)
        self.assertEqual(res["longest_streak"], 4)
        self.assertEqual(res["timezone"], "America/New_York")

    def test_daylight_saving_time_spring_forward_and_fall_back_boundaries(self):
        student = "student-dst"
        set_user_timezone(student, "America/New_York", auto_detect=False, db_path=self.db_path)

        # 1. Spring Forward: 2026-03-08 in America/New_York has 23 hours (02:00 EST -> 03:00 EDT)
        spring_start, spring_end, _ = get_user_local_day_window_utc(
            student, target_date=date(2026, 3, 8), db_path=self.db_path
        )
        self.assertEqual((spring_end - spring_start).total_seconds(), 23 * 3600)

        # 2026-03-09T03:59Z is still 23:59 EDT on 2026-03-08; 2026-03-09T04:01Z flips to 2026-03-09
        before_edt_midnight = datetime(2026, 3, 9, 3, 59, tzinfo=timezone.utc)
        after_edt_midnight = datetime(2026, 3, 9, 4, 1, tzinfo=timezone.utc)
        self.assertEqual(
            get_user_reference_date(student, now_utc=before_edt_midnight, db_path=self.db_path)[0],
            date(2026, 3, 8),
        )
        self.assertEqual(
            get_user_reference_date(student, now_utc=after_edt_midnight, db_path=self.db_path)[0],
            date(2026, 3, 9),
        )

        # 2. Fall Back: 2026-11-01 in America/New_York has 25 hours (02:00 EDT -> 01:00 EST)
        fall_start, fall_end, _ = get_user_local_day_window_utc(
            student, target_date=date(2026, 11, 1), db_path=self.db_path
        )
        self.assertEqual((fall_end - fall_start).total_seconds(), 25 * 3600)

        # Two activities 23 hours apart on the same 25-hour local day count as ONE streak day
        early_nov1 = datetime(2026, 11, 1, 4, 30, tzinfo=timezone.utc)   # 2026-11-01 00:30 EDT
        late_nov1 = datetime(2026, 11, 2, 4, 30, tzinfo=timezone.utc)    # 2026-11-01 23:30 EST
        nov2 = datetime(2026, 11, 2, 5, 30, tzinfo=timezone.utc)         # 2026-11-02 00:30 EST

        r1 = record_preparation_activity(student, "resume_analysis", now_utc=early_nov1, db_path=self.db_path)
        r2 = record_preparation_activity(student, "coding_practice", now_utc=late_nov1, db_path=self.db_path)
        self.assertEqual(r1["last_activity_date"], "2026-11-01")
        self.assertEqual(r2["last_activity_date"], "2026-11-01")
        self.assertEqual(r2["total_active_days"], 1)
        self.assertEqual(r2["current_streak"], 1)

        r3 = record_preparation_activity(student, "prep_note", now_utc=nov2, db_path=self.db_path)
        self.assertEqual(r3["last_activity_date"], "2026-11-02")
        self.assertEqual(r3["total_active_days"], 2)
        self.assertEqual(r3["current_streak"], 2)

        meta = get_user_timezone_metadata(student, now_utc=early_nov1, db_path=self.db_path)
        self.assertTrue(meta["is_dst"])
        self.assertEqual(meta["offset"], "-04:00")

        meta_after = get_user_timezone_metadata(student, now_utc=nov2, db_path=self.db_path)
        self.assertFalse(meta_after["is_dst"])
        self.assertEqual(meta_after["offset"], "-05:00")

    def test_client_and_template_timezone_wiring_present(self):
        common_js = (PROJECT_ROOT / "static" / "js" / "modules" / "common.js").read_text(encoding="utf-8")
        self.assertIn("initBrowserTimezoneSync", common_js)
        self.assertIn("Intl.DateTimeFormat", common_js)
        self.assertIn("/api/user/timezone", common_js)

        streak_tpl = (PROJECT_ROOT / "templates" / "streak.html").read_text(encoding="utf-8")
        self.assertIn('id="streakTimezoneSelect"', streak_tpl)

        notif_tpl = (PROJECT_ROOT / "templates" / "notification_settings.html").read_text(encoding="utf-8")
        self.assertIn('name="timezone_id"', notif_tpl)


if __name__ == "__main__":
    unittest.main()
