"""Tests for stable ICS UIDs, monotonic SEQUENCE updates, and STATUS:CANCELLED (#2945)."""

import importlib.util
import sqlite3
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Lightweight fallback stubs when running standalone unit tests without Flask/python-dotenv installed.
if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
    dotenv_stub = types.ModuleType("dotenv")
    dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = dotenv_stub

HAS_FLASK = importlib.util.find_spec("flask") is not None

if not HAS_FLASK and "utils.database" not in sys.modules:
    db_stub = types.ModuleType("utils.database")
    db_stub.get_db_connection = lambda: sqlite3.connect(":memory:")
    sys.modules["utils.database"] = db_stub

from db.migrations import run_migrations  # noqa: E402
from db.tracker import (  # noqa: E402
    cancel_calendar_event,
    get_calendar_events,
    save_calendar_event,
    save_job_application,
    update_calendar_event,
    update_job_application_status,
)
from utils.calendar_feed_service import (  # noqa: E402
    build_preparation_events_ics,
    build_user_calendar_feed_ics,
    ensure_calendar_feed_tables,
)
from utils.ics_builder import (  # noqa: E402
    build_schedule_events,
    generate_ics_calendar,
)


def _parse_vevents(ics_text: str) -> List[Dict[str, str]]:
    """Parse unfolded VEVENT blocks from an RFC 5545 calendar string."""
    unfolded = ics_text.replace("\r\n ", "")
    events: List[Dict[str, str]] = []
    current: Dict[str, str] = {}
    in_event = False
    in_alarm = False

    for line in unfolded.split("\r\n"):
        if line == "BEGIN:VEVENT":
            in_event = True
            in_alarm = False
            current = {"_has_valarm": "0"}
            continue
        if line == "END:VEVENT":
            if in_event:
                events.append(current)
            in_event = False
            in_alarm = False
            continue
        if not in_event:
            continue
        if line == "BEGIN:VALARM":
            in_alarm = True
            current["_has_valarm"] = "1"
            continue
        if line == "END:VALARM":
            in_alarm = False
            continue
        if in_alarm or ":" not in line:
            continue
        key, value = line.split(":", 1)
        base_key = key.split(";", 1)[0]
        current[base_key] = value

    return events


def _events_by_uid(ics_text: str) -> Dict[str, Dict[str, str]]:
    return {ev["UID"]: ev for ev in _parse_vevents(ics_text)}


def _create_feed_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    ensure_calendar_feed_tables(conn)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE preparation_calendar_events (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            title TEXT NOT NULL,
            event_type TEXT NOT NULL DEFAULT 'preparation',
            event_date TEXT NOT NULL,
            event_time TEXT,
            company_name TEXT,
            description TEXT,
            priority TEXT NOT NULL DEFAULT 'Medium',
            completed INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'confirmed',
            is_cancelled INTEGER NOT NULL DEFAULT 0,
            sequence INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE job_applications (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Applied',
            application_date TEXT NOT NULL,
            job_description TEXT,
            notes TEXT,
            deadline_date TEXT,
            is_archived INTEGER NOT NULL DEFAULT 0,
            is_cancelled INTEGER NOT NULL DEFAULT 0,
            sequence INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE application_deadline_reminders (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            source_type TEXT NOT NULL DEFAULT 'job_application',
            source_id TEXT NOT NULL,
            title TEXT NOT NULL,
            company_name TEXT NOT NULL,
            deadline_date TEXT NOT NULL,
            urgency_level TEXT NOT NULL DEFAULT 'upcoming',
            is_acknowledged INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'confirmed',
            is_cancelled INTEGER NOT NULL DEFAULT 0,
            sequence INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE company_profiles (
            id TEXT PRIMARY KEY,
            company_name TEXT UNIQUE NOT NULL,
            hiring_tier TEXT NOT NULL DEFAULT 'Tier 1',
            drive_date TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            drive_status TEXT NOT NULL DEFAULT 'confirmed',
            is_cancelled INTEGER NOT NULL DEFAULT 0,
            sequence INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE user_company_watchlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT NOT NULL,
            company_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            notes TEXT
        )
        """
    )
    conn.commit()
    return conn


class TestIcsBuilderStableUidAndSequence2945(unittest.TestCase):
    """Compare generated ICS exports before edit, after edit, and after cancellation."""

    def test_drive_uid_stays_stable_sequence_increments_and_cancelled_status_emitted(self):
        conn = sqlite3.connect(":memory:")
        try:
            fixed_stamp = datetime(2026, 12, 1, 9, 0, 0, tzinfo=timezone.utc)

            initial_payload = {
                "drives": [
                    {
                        "id": "drive_acme_42",
                        "company": "Acme Corp",
                        "round_name": "Online Assessment",
                        "drive_date": "2026-12-10",
                        "drive_time": "10:00",
                        "duration_minutes": 90,
                        "location": "Auditorium A",
                    }
                ],
                "daily_study_hours": 0,
                "reminder_minutes": [60],
            }

            ics_before = generate_ics_calendar(initial_payload, dtstamp=fixed_stamp, conn=conn)
            ev_before = _parse_vevents(ics_before)[0]
            self.assertEqual(ev_before["UID"], "drive-drive_acme_42@campus-placement-agent.local")
            self.assertEqual(ev_before["SEQUENCE"], "0")
            self.assertEqual(ev_before["STATUS"], "CONFIRMED")
            self.assertEqual(ev_before["DTSTART"], "20261210T100000")
            self.assertEqual(ev_before["_has_valarm"], "1")

            # Re-exporting unchanged schedule preserves UID and SEQUENCE
            ics_unchanged = generate_ics_calendar(initial_payload, dtstamp=fixed_stamp, conn=conn)
            ev_unchanged = _parse_vevents(ics_unchanged)[0]
            self.assertEqual(ev_unchanged["UID"], ev_before["UID"])
            self.assertEqual(ev_unchanged["SEQUENCE"], "0")

            # Edit date, time, round name, and location -> UID stays identical, SEQUENCE increments
            edited_payload = {
                "drives": [
                    {
                        "id": "drive_acme_42",
                        "company": "Acme Corp",
                        "round_name": "Final Panel Interview",
                        "drive_date": "2026-12-12",
                        "drive_time": "14:30",
                        "duration_minutes": 60,
                        "location": "Zoom Room 3",
                    }
                ],
                "daily_study_hours": 0,
                "reminder_minutes": [60],
            }
            ics_after_edit = generate_ics_calendar(edited_payload, dtstamp=fixed_stamp, conn=conn)
            ev_after_edit = _parse_vevents(ics_after_edit)[0]
            self.assertEqual(ev_after_edit["UID"], ev_before["UID"])
            self.assertEqual(ev_after_edit["SEQUENCE"], "1")
            self.assertEqual(ev_after_edit["STATUS"], "CONFIRMED")
            self.assertEqual(ev_after_edit["DTSTART"], "20261212T143000")
            self.assertIn("Final Panel Interview", ev_after_edit["SUMMARY"])

            # Cancel the drive -> UID unchanged, SEQUENCE increments again, STATUS becomes CANCELLED
            cancelled_payload = {
                "drives": [
                    {
                        **edited_payload["drives"][0],
                        "status": "cancelled",
                    }
                ],
                "daily_study_hours": 0,
                "reminder_minutes": [60],
            }
            ics_cancelled = generate_ics_calendar(cancelled_payload, dtstamp=fixed_stamp, conn=conn)
            ev_cancelled = _parse_vevents(ics_cancelled)[0]
            self.assertEqual(ev_cancelled["UID"], ev_before["UID"])
            self.assertEqual(ev_cancelled["SEQUENCE"], "2")
            self.assertEqual(ev_cancelled["STATUS"], "CANCELLED")
            self.assertEqual(ev_cancelled["_has_valarm"], "0")
        finally:
            conn.close()

    def test_stateless_builder_preserves_uid_without_explicit_id_and_honors_explicit_sequence(self):
        v1 = build_schedule_events(
            {
                "drives": [
                    {
                        "company": "BetaSystems",
                        "round_name": "Round 1",
                        "drive_date": "2026-12-15",
                        "drive_time": "09:00",
                    }
                ],
                "study_start_date": "2026-12-14",
                "daily_study_hours": 1.0,
                "study_start_time": "19:00",
            }
        )
        v2 = build_schedule_events(
            {
                "drives": [
                    {
                        "company": "BetaSystems",
                        "round_name": "Rescheduled Round 2",
                        "drive_date": "2026-12-16",
                        "drive_time": "15:00",
                        "sequence": 3,
                        "is_cancelled": True,
                    }
                ],
                "study_start_date": "2026-12-14",
                "daily_study_hours": 1.5,
                "study_start_time": "20:30",
                "sequence": 1,
            }
        )
        drive_v1 = next(e for e in v1 if e["category"] == "COMPANY_DRIVE")
        drive_v2 = next(e for e in v2 if e["category"] == "COMPANY_DRIVE")
        self.assertEqual(drive_v1["uid"], drive_v2["uid"])
        self.assertEqual(drive_v2["sequence"], 3)
        self.assertEqual(drive_v2["status"], "CANCELLED")

        study_dec14_v1 = next(
            e for e in v1 if e["category"] == "STUDY_BLOCK" and e["start_dt"].day == 14
        )
        study_dec14_v2 = next(
            e for e in v2 if e["category"] == "STUDY_BLOCK" and e["start_dt"].day == 14
        )
        self.assertEqual(study_dec14_v1["uid"], study_dec14_v2["uid"])
        self.assertEqual(study_dec14_v2["sequence"], 1)


class TestCalendarFeedSequenceAndCancellation2945(unittest.TestCase):
    """Verify feed exports preserve UIDs and bump SEQUENCE on edits and cancellations."""

    def setUp(self):
        self.conn = _create_feed_db()
        cur = self.conn.cursor()
        cur.execute(
            """
            INSERT INTO preparation_calendar_events
            (id, student_id, title, event_type, event_date, event_time, company_name, priority, completed)
            VALUES ('evt_10', 'stu_feed', 'Amazon Mock Interview', 'interview', '2026-12-10', '11:00', 'Amazon', 'High', 0)
            """
        )
        cur.execute(
            """
            INSERT INTO job_applications
            (id, student_id, company_name, role_title, status, application_date, deadline_date, is_archived)
            VALUES ('app_10', 'stu_feed', 'Flipkart', 'SDE Intern', 'Applied', '2026-12-01', '2026-12-14', 0)
            """
        )
        cur.execute(
            """
            INSERT INTO application_deadline_reminders
            (id, student_id, source_type, source_id, title, company_name, deadline_date, urgency_level, is_acknowledged)
            VALUES ('rem_10', 'stu_feed', 'job_application', 'app_10', 'Upload Resume', 'Flipkart', '2026-12-13', 'urgent', 0)
            """
        )
        cur.execute(
            """
            INSERT INTO company_profiles
            (id, company_name, hiring_tier, drive_date, is_active, drive_status)
            VALUES ('comp_10', 'Microsoft', 'Tier 1', '2026-12-18', 1, 'confirmed')
            """
        )
        cur.execute(
            """
            INSERT INTO user_company_watchlist (student_id, company_id, company_name, notes)
            VALUES ('stu_feed', 'comp_10', 'Microsoft', 'Target Dream Company')
            """
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_compare_feed_exports_before_and_after_edit_and_cancellation(self):
        fixed_now = datetime(2026, 12, 2, 8, 30, 0, tzinfo=timezone.utc)

        # Export #1 (baseline)
        ics_v1, etag_v1 = build_user_calendar_feed_ics("stu_feed", now_dt=fixed_now, conn=self.conn)
        map_v1 = _events_by_uid(ics_v1)
        self.assertEqual(
            set(map_v1.keys()),
            {
                "prep-evt_10@ai-campus-placement-agent",
                "app-deadline-app_10@ai-campus-placement-agent",
                "reminder-rem_10@ai-campus-placement-agent",
                "drive-comp_10@ai-campus-placement-agent",
            },
        )
        for uid, ev in map_v1.items():
            self.assertEqual(ev["SEQUENCE"], "0", msg=f"Expected SEQUENCE:0 on initial export for {uid}")
            self.assertEqual(ev["STATUS"], "CONFIRMED")

        # Repeated export without edits preserves SEQUENCE and ETag
        ics_v1_repeat, etag_v1_repeat = build_user_calendar_feed_ics("stu_feed", now_dt=fixed_now, conn=self.conn)
        self.assertEqual(etag_v1, etag_v1_repeat)
        self.assertEqual(ics_v1, ics_v1_repeat)

        # Edit drive date and application deadline (prep event & reminder untouched)
        self.conn.execute(
            "UPDATE company_profiles SET drive_date = '2026-12-21' WHERE id = 'comp_10'"
        )
        self.conn.execute(
            "UPDATE job_applications SET deadline_date = '2026-12-19' WHERE id = 'app_10'"
        )
        self.conn.commit()

        ics_v2, etag_v2 = build_user_calendar_feed_ics("stu_feed", now_dt=fixed_now, conn=self.conn)
        self.assertNotEqual(etag_v1, etag_v2)
        map_v2 = _events_by_uid(ics_v2)
        self.assertEqual(set(map_v2.keys()), set(map_v1.keys()))

        # Edited items bumped to SEQUENCE:1; unedited items stay at SEQUENCE:0
        self.assertEqual(map_v2["drive-comp_10@ai-campus-placement-agent"]["SEQUENCE"], "1")
        self.assertEqual(map_v2["drive-comp_10@ai-campus-placement-agent"]["DTSTART"], "20261221")
        self.assertEqual(map_v2["app-deadline-app_10@ai-campus-placement-agent"]["SEQUENCE"], "1")
        self.assertEqual(map_v2["app-deadline-app_10@ai-campus-placement-agent"]["DTSTART"], "20261219")
        self.assertEqual(map_v2["prep-evt_10@ai-campus-placement-agent"]["SEQUENCE"], "0")
        self.assertEqual(map_v2["reminder-rem_10@ai-campus-placement-agent"]["SEQUENCE"], "0")

        # Cancel drive, withdraw application, and cancel prep event & reminder
        self.conn.execute(
            "UPDATE company_profiles SET drive_status = 'cancelled', is_active = 0 WHERE id = 'comp_10'"
        )
        self.conn.execute(
            "UPDATE job_applications SET status = 'Withdrawn' WHERE id = 'app_10'"
        )
        self.conn.execute(
            "UPDATE preparation_calendar_events SET is_cancelled = 1, status = 'cancelled' WHERE id = 'evt_10'"
        )
        self.conn.execute(
            "UPDATE application_deadline_reminders SET is_cancelled = 1, status = 'cancelled' WHERE id = 'rem_10'"
        )
        self.conn.commit()

        ics_v3, etag_v3 = build_user_calendar_feed_ics("stu_feed", now_dt=fixed_now, conn=self.conn)
        self.assertNotEqual(etag_v2, etag_v3)
        map_v3 = _events_by_uid(ics_v3)
        self.assertEqual(set(map_v3.keys()), set(map_v1.keys()))

        self.assertEqual(map_v3["drive-comp_10@ai-campus-placement-agent"]["STATUS"], "CANCELLED")
        self.assertEqual(map_v3["drive-comp_10@ai-campus-placement-agent"]["SEQUENCE"], "2")
        self.assertEqual(map_v3["app-deadline-app_10@ai-campus-placement-agent"]["STATUS"], "CANCELLED")
        self.assertEqual(map_v3["app-deadline-app_10@ai-campus-placement-agent"]["SEQUENCE"], "2")
        self.assertEqual(map_v3["prep-evt_10@ai-campus-placement-agent"]["STATUS"], "CANCELLED")
        self.assertEqual(map_v3["prep-evt_10@ai-campus-placement-agent"]["SEQUENCE"], "1")
        self.assertEqual(map_v3["reminder-rem_10@ai-campus-placement-agent"]["STATUS"], "CANCELLED")
        self.assertEqual(map_v3["reminder-rem_10@ai-campus-placement-agent"]["SEQUENCE"], "1")


class TestTrackerPersistenceAndMigrations2945(unittest.TestCase):
    """Verify DB migration 025 and tracker CRUD helpers increment SEQUENCE and cancel events."""

    def test_migration_and_tracker_helpers_increment_sequence_and_cancel(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "ics_2945.db")
            run_migrations(db_path=db_path)

            save_calendar_event(
                event_id="evt-track-1",
                student_id="stu_mig",
                title="TCS Aptitude Sprint",
                event_type="preparation",
                event_date="2026-12-10",
                event_time="18:00",
                company_name="TCS",
                priority="Medium",
                db_path=db_path,
            )

            ev_v0 = get_calendar_events("stu_mig", db_path=db_path)[0]
            self.assertEqual(ev_v0["sequence"], 0)
            self.assertEqual(ev_v0["status"], "confirmed")
            self.assertEqual(ev_v0["is_cancelled"], 0)

            updated = update_calendar_event(
                event_id="evt-track-1",
                student_id="stu_mig",
                title="TCS Aptitude Sprint (Rescheduled)",
                event_type="preparation",
                event_date="2026-12-11",
                event_time="19:30",
                company_name="TCS",
                priority="High",
                db_path=db_path,
            )
            self.assertTrue(updated)
            ev_v1 = get_calendar_events("stu_mig", db_path=db_path)[0]
            self.assertEqual(ev_v1["sequence"], 1)

            cancelled = cancel_calendar_event("evt-track-1", "stu_mig", db_path=db_path)
            self.assertTrue(cancelled)
            self.assertEqual(get_calendar_events("stu_mig", db_path=db_path), [])
            all_including_cancelled = get_calendar_events(
                "stu_mig", db_path=db_path, include_cancelled=True
            )
            self.assertEqual(len(all_including_cancelled), 1)
            self.assertEqual(all_including_cancelled[0]["status"], "cancelled")
            self.assertEqual(all_including_cancelled[0]["is_cancelled"], 1)
            self.assertEqual(all_including_cancelled[0]["sequence"], 2)

            # Job application cancellation bumps sequence and marks is_cancelled
            save_job_application(
                app_id="app-track-1",
                student_id="stu_mig",
                company_name="Infosys",
                role_title="Systems Engineer",
                status="Applied",
                application_date="2026-12-01",
                deadline_date="2026-12-20",
                db_path=db_path,
            )
            self.assertTrue(
                update_job_application_status("app-track-1", "stu_mig", "Cancelled", db_path=db_path)
            )
            with sqlite3.connect(db_path) as check_conn:
                row = check_conn.execute(
                    "SELECT status, is_cancelled, sequence FROM job_applications WHERE id = 'app-track-1'"
                ).fetchone()
            self.assertEqual(row, ("Cancelled", 1, 1))

    def test_preparation_ics_export_compares_before_edit_and_after_cancel(self):
        import tempfile

        fixed_now = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "prep_export_2945.db")
            run_migrations(db_path=db_path)

            save_calendar_event(
                event_id="evt-prep-99",
                student_id="stu_prep",
                title="Wipro Coding Test",
                event_type="interview",
                event_date="2026-12-15",
                event_time="09:00",
                company_name="Wipro",
                priority="High",
                db_path=db_path,
            )

            with sqlite3.connect(db_path) as conn:
                conn.row_factory = sqlite3.Row
                events_v0 = get_calendar_events("stu_prep", db_path=db_path, include_cancelled=True)
                ics_v0 = build_preparation_events_ics(
                    events_v0, student_id="stu_prep", now_dt=fixed_now, conn=conn
                )
                ev0 = _parse_vevents(ics_v0)[0]
                self.assertEqual(ev0["UID"], "evt-prep-99@ai-campus-placement-agent")
                self.assertEqual(ev0["SEQUENCE"], "0")
                self.assertEqual(ev0["STATUS"], "CONFIRMED")

                update_calendar_event(
                    event_id="evt-prep-99",
                    student_id="stu_prep",
                    title="Wipro Coding Test (Updated)",
                    event_type="interview",
                    event_date="2026-12-17",
                    event_time="15:30",
                    company_name="Wipro",
                    priority="High",
                    db_path=db_path,
                )
                events_v1 = get_calendar_events("stu_prep", db_path=db_path, include_cancelled=True)
                ics_v1 = build_preparation_events_ics(
                    events_v1, student_id="stu_prep", now_dt=fixed_now, conn=conn
                )
                ev1 = _parse_vevents(ics_v1)[0]
                self.assertEqual(ev1["UID"], ev0["UID"])
                self.assertEqual(ev1["SEQUENCE"], "1")
                self.assertEqual(ev1["DTSTART"], "20261217T153000")
                self.assertEqual(ev1["STATUS"], "CONFIRMED")

                cancel_calendar_event("evt-prep-99", "stu_prep", db_path=db_path)
                events_v2 = get_calendar_events("stu_prep", db_path=db_path, include_cancelled=True)
                ics_v2 = build_preparation_events_ics(
                    events_v2, student_id="stu_prep", now_dt=fixed_now, conn=conn
                )
                ev2 = _parse_vevents(ics_v2)[0]
                self.assertEqual(ev2["UID"], ev0["UID"])
                self.assertEqual(ev2["SEQUENCE"], "2")
                self.assertEqual(ev2["STATUS"], "CANCELLED")


@unittest.skipUnless(HAS_FLASK, "Flask not installed in current Python environment")
class TestCalendarRoutesCompareBeforeAndAfterEdit2945(unittest.TestCase):
    """End-to-end Flask export comparisons for /calendar/export.ics and /api/calendar/export-ics."""

    def test_tracker_export_ics_before_and_after_edit_and_cancel(self):
        import tempfile
        from unittest.mock import patch
        import config
        from app import app

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "route_2945.db")
            with patch.object(config, "DATABASE_PATH", db_path):
                run_migrations(db_path=db_path)
                save_calendar_event(
                    event_id="evt-route-1",
                    student_id="stu_route",
                    title="Google Final Drive",
                    event_type="interview",
                    event_date="2026-12-15",
                    event_time="10:00",
                    company_name="Google",
                    db_path=db_path,
                )

                app.config["TESTING"] = True
                with app.test_client() as client:
                    with client.session_transaction() as sess:
                        sess["user_id"] = "stu_route"

                    r1 = client.get("/calendar/export.ics?all=1")
                    self.assertEqual(r1.status_code, 200)
                    ev1 = _parse_vevents(r1.get_data(as_text=True))[0]
                    self.assertEqual(ev1["UID"], "evt-route-1@ai-campus-placement-agent")
                    self.assertEqual(ev1["SEQUENCE"], "0")
                    self.assertEqual(ev1["STATUS"], "CONFIRMED")

                    upd = client.put(
                        "/api/calendar/evt-route-1?student_id=stu_route",
                        json={
                            "title": "Google Final Drive (Moved)",
                            "event_type": "interview",
                            "event_date": "2026-12-16",
                            "event_time": "14:00",
                            "company_name": "Google",
                        },
                    )
                    self.assertEqual(upd.status_code, 200)

                    r2 = client.get("/calendar/export.ics?all=1")
                    ev2 = _parse_vevents(r2.get_data(as_text=True))[0]
                    self.assertEqual(ev2["UID"], ev1["UID"])
                    self.assertEqual(ev2["SEQUENCE"], "1")
                    self.assertEqual(ev2["DTSTART"], "20261216T140000")

                    cancel_res = client.post("/api/calendar/evt-route-1/cancel?student_id=stu_route")
                    self.assertEqual(cancel_res.status_code, 200)

                    r3 = client.get("/calendar/export.ics?all=1")
                    ev3 = _parse_vevents(r3.get_data(as_text=True))[0]
                    self.assertEqual(ev3["UID"], ev1["UID"])
                    self.assertEqual(ev3["SEQUENCE"], "2")
                    self.assertEqual(ev3["STATUS"], "CANCELLED")


if __name__ == "__main__":
    unittest.main()
