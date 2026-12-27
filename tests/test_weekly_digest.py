"""
Tests for Issue #2435: Weekly Coordinator Engagement & Readiness Email Digest.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.weekly_digest_service import (
    VALID_DAYS_OF_WEEK,
    WeeklyDigestError,
    compute_weekly_digest_metrics,
    get_digest_delivery_logs,
    get_digest_settings,
    list_digest_recipients,
    render_weekly_digest_email,
    send_weekly_digest_batch,
    unsubscribe_digest_recipient,
    update_digest_settings,
    upsert_digest_recipient,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestWeeklyDigest2435(unittest.TestCase):
    def _seed_activity_db(self, db_path: str) -> None:
        conn = sqlite3.connect(db_path)
        conn.execute(
            """
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                name TEXT,
                email TEXT,
                role TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE analyses (
                id TEXT PRIMARY KEY,
                resume_filename TEXT,
                company_name TEXT,
                results_json TEXT,
                student_id TEXT,
                created_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE interviews (
                id TEXT PRIMARY KEY,
                analysis_id TEXT,
                completed INTEGER,
                created_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE preparation_activity_log (
                id TEXT PRIMARY KEY,
                student_id TEXT,
                activity_date TEXT,
                activity_type TEXT,
                created_at TEXT
            )
            """
        )

        # Student PII records that MUST NEVER appear in the coordinator digest
        conn.execute("INSERT INTO users VALUES ('stu_secret_1', 'Aarav SecretName', 'aarav.secret@example.edu', 'student')")
        conn.execute("INSERT INTO users VALUES ('stu_secret_2', 'Priya PrivateSurname', 'priya.private@example.edu', 'student')")

        # Previous 7-day window relative to 2026-10-12T08:00:00+00:00 (Oct 1 .. Oct 4)
        conn.execute(
            "INSERT INTO analyses VALUES ('a_prev_1', 'r1.pdf', 'Acme', ?, 'stu_secret_1', '2026-10-02T10:00:00+00:00')",
            (json.dumps({"ats_score": 65}),),
        )
        # Current 7-day window (Oct 6 .. Oct 11)
        conn.execute(
            "INSERT INTO analyses VALUES ('a_cur_1', 'r2.pdf', 'Acme', ?, 'stu_secret_1', '2026-10-09T10:00:00+00:00')",
            (json.dumps({"ats_score": 78}),),
        )
        conn.execute(
            "INSERT INTO analyses VALUES ('a_cur_2', 'r3.pdf', 'Beta', ?, 'stu_secret_2', '2026-10-10T12:00:00+00:00')",
            (json.dumps({"ats_score": 82}),),
        )
        conn.execute("INSERT INTO interviews VALUES ('i_cur_1', 'a_cur_1', 1, '2026-10-10T14:00:00+00:00')")
        conn.execute("INSERT INTO interviews VALUES ('i_cur_2', 'a_cur_2', 0, '2026-10-11T09:00:00+00:00')")
        conn.execute(
            "INSERT INTO preparation_activity_log VALUES ('act_1', 'stu_secret_3', '2026-10-11', 'aptitude', '2026-10-11T11:00:00+00:00')"
        )
        conn.commit()
        conn.close()

    def test_aggregated_metrics_and_email_contain_zero_student_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "digest_metrics.db")
            self._seed_activity_db(db_path)

            metrics = compute_weekly_digest_metrics(
                now="2026-10-12T08:00:00+00:00",  # Monday 2026-W42
                db_path=db_path,
            )
            self.assertEqual(metrics["week_key"], "2026-W42")
            self.assertEqual(metrics["active_students"], 3)
            self.assertEqual(metrics["analyses_run"], 2)
            self.assertEqual(metrics["mock_interviews_completed"], 1)
            self.assertEqual(metrics["readiness_avg_score"], 80.0)
            self.assertEqual(metrics["readiness_previous_avg_score"], 65.0)
            self.assertEqual(metrics["readiness_trend_delta"], 15.0)
            self.assertEqual(metrics["readiness_trend_direction"], "up")

            subject, html_doc, plain_text = render_weekly_digest_email(
                metrics,
                unsubscribe_url="https://campus.local/unsub?token=tok",
            )
            combined = "\n".join([subject, html_doc, plain_text, json.dumps(metrics)])
            for forbidden in (
                "Aarav",
                "SecretName",
                "aarav.secret@example.edu",
                "Priya",
                "PrivateSurname",
                "priya.private@example.edu",
                "stu_secret_1",
                "stu_secret_2",
                "stu_secret_3",
            ):
                self.assertNotIn(forbidden, combined)

    def test_admin_can_configure_schedule_toggle_and_unsubscribe(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "digest_sched.db")

            with self.assertRaises(WeeklyDigestError) as ctx:
                update_digest_settings(
                    actor_id="stu_1",
                    actor_role="student",
                    enabled=False,
                    db_path=db_path,
                )
            self.assertEqual(ctx.exception.status_code, 403)

            with self.assertRaises(WeeklyDigestError):
                update_digest_settings(
                    actor_id="admin_1",
                    actor_role="admin",
                    day_of_week="funday",
                    db_path=db_path,
                )

            updated = update_digest_settings(
                actor_id="admin_1",
                actor_role="admin",
                enabled=True,
                day_of_week="friday",
                send_hour_utc=9,
                db_path=db_path,
            )
            self.assertTrue(updated["enabled"])
            self.assertEqual(updated["day_of_week"], "friday")
            self.assertEqual(updated["send_hour_utc"], 9)

            r1 = upsert_digest_recipient(email="coord1@campus.edu", name="C1", role="coordinator", db_path=db_path)
            r2 = upsert_digest_recipient(email="coord2@campus.edu", name="C2", role="admin", db_path=db_path)

            sent_to: list[str] = []

            def fake_send(to_addr, _subj, _html, _txt):
                sent_to.append(to_addr)
                return True

            # Wrong weekday (Monday) -> respects schedule and skips batch
            mon_res = send_weekly_digest_batch(
                actor_role="admin",
                respect_schedule=True,
                send_fn=fake_send,
                now="2026-10-12T09:00:00+00:00",  # Monday
                db_path=db_path,
            )
            self.assertFalse(mon_res["dispatched"])
            self.assertEqual(mon_res["reason"], "not_scheduled_day")
            self.assertEqual(sent_to, [])

            # Unsubscribe r1 via token before Friday send
            unsub = unsubscribe_digest_recipient(token=r1["unsubscribe_token"], db_path=db_path)
            self.assertFalse(unsub["subscribed"])
            self.assertTrue(unsub["unsubscribed_at"])

            # Friday send delivers only to still-subscribed r2
            fri_res = send_weekly_digest_batch(
                actor_role="admin",
                respect_schedule=True,
                send_fn=fake_send,
                now="2026-10-16T09:00:00+00:00",  # Friday
                db_path=db_path,
            )
            self.assertTrue(fri_res["dispatched"])
            self.assertEqual(sent_to, [r2["email"]])

            # Disable globally -> next week's scheduled send does nothing
            update_digest_settings(actor_id="admin_1", actor_role="admin", enabled=False, db_path=db_path)
            disabled_res = send_weekly_digest_batch(
                actor_role="admin",
                respect_schedule=True,
                send_fn=fake_send,
                now="2026-10-23T09:00:00+00:00",
                db_path=db_path,
            )
            self.assertFalse(disabled_res["dispatched"])
            self.assertEqual(disabled_res["reason"], "disabled")
            self.assertEqual(len(list_digest_recipients(db_path=db_path)), 2)

    def test_sending_is_idempotent_per_week(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "digest_idem.db")
            upsert_digest_recipient(email="lead@campus.edu", role="coordinator", db_path=db_path)

            deliveries: list[str] = []

            def fake_send(to_addr, _subj, _html, _txt):
                deliveries.append(to_addr)
                return True

            first = send_weekly_digest_batch(
                actor_role="coordinator",
                force=True,
                send_fn=fake_send,
                now="2026-10-12T08:00:00+00:00",  # 2026-W42
                db_path=db_path,
            )
            self.assertEqual(first["sent_count"], 1)
            self.assertEqual(first["skipped_count"], 0)

            second = send_weekly_digest_batch(
                actor_role="coordinator",
                force=True,
                send_fn=fake_send,
                now="2026-10-14T15:00:00+00:00",  # Same ISO week 2026-W42
                db_path=db_path,
            )
            self.assertEqual(second["sent_count"], 0)
            self.assertEqual(second["skipped_count"], 1)
            self.assertEqual(len(deliveries), 1)

            # Next ISO week sends cleanly
            next_week = send_weekly_digest_batch(
                actor_role="coordinator",
                force=True,
                send_fn=fake_send,
                now="2026-10-19T08:00:00+00:00",  # 2026-W43
                db_path=db_path,
            )
            self.assertEqual(next_week["week_key"], "2026-W43")
            self.assertEqual(next_week["sent_count"], 1)
            self.assertEqual(len(deliveries), 2)

    def test_failures_are_logged_without_blocking_other_emails(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "digest_fail.db")
            upsert_digest_recipient(email="ok1@campus.edu", role="coordinator", db_path=db_path)
            upsert_digest_recipient(email="broken@campus.edu", role="coordinator", db_path=db_path)
            upsert_digest_recipient(email="ok2@campus.edu", role="admin", db_path=db_path)

            fail_broken = True
            delivered: list[str] = []

            def flaky_send(to_addr, _subj, _html, _txt):
                if to_addr == "broken@campus.edu" and fail_broken:
                    raise RuntimeError("SMTP 550 mailbox unavailable")
                delivered.append(to_addr)
                return True

            batch1 = send_weekly_digest_batch(
                actor_role="admin",
                force=True,
                send_fn=flaky_send,
                now="2026-10-12T08:00:00+00:00",
                db_path=db_path,
            )
            self.assertEqual(batch1["sent_count"], 2)
            self.assertEqual(batch1["failed_count"], 1)
            self.assertEqual(set(delivered), {"ok1@campus.edu", "ok2@campus.edu"})

            logs = get_digest_delivery_logs(week_key="2026-W42", db_path=db_path)
            failed_rows = [l for l in logs if l["status"] == "failed"]
            self.assertEqual(len(failed_rows), 1)
            self.assertEqual(failed_rows[0]["recipient_email"], "broken@campus.edu")
            self.assertIn("SMTP 550 mailbox unavailable", failed_rows[0]["error_message"])

            # Retrying in the same week skips already-sent recipients and succeeds for the failed one
            fail_broken = False
            batch2 = send_weekly_digest_batch(
                actor_role="admin",
                force=True,
                send_fn=flaky_send,
                now="2026-10-12T10:00:00+00:00",
                db_path=db_path,
            )
            self.assertEqual(batch2["sent_count"], 1)
            self.assertEqual(batch2["skipped_count"], 2)
            self.assertEqual(batch2["failed_count"], 0)
            self.assertEqual(delivered.count("broken@campus.edu"), 1)
            self.assertEqual(delivered.count("ok1@campus.edu"), 1)

    def test_template_renders_and_passes_wiring_audit(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "weekly_digest.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")))
        env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
        env.globals["csrf_token"] = lambda: "test-csrf"
        with tempfile.TemporaryDirectory() as tmp:
            rendered = env.get_template("weekly_digest.html").render(
                settings=get_digest_settings(db_path=str(Path(tmp) / "digest_tpl_check.db")),
                metrics={
                    "week_key": "2026-W42",
                    "active_students": 12,
                    "analyses_run": 24,
                    "mock_interviews_completed": 8,
                    "readiness_trend_summary": "Up +4.0 pts",
                },
                recipients=[],
                delivery_logs=[],
                valid_days=VALID_DAYS_OF_WEEK,
                actor_id="admin_1",
                actor_role="admin",
                request=type("Req", (), {"path": "/admin/weekly-digest"})(),
                session={"user_id": "admin_1", "user_role": "admin"},
            )
        self.assertIn("Weekly Engagement &amp; Readiness Email Digest", rendered)
        self.assertIn("digestEnabledSwitch", rendered)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_require_admin_except_token_unsubscribe(self):
        import config
        from routes import create_app

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "flask_digest.db")
            orig_db = config.Config.DATABASE_PATH
            config.Config.DATABASE_PATH = db_path
            try:
                app = create_app()
                app.config["TESTING"] = True
                app.config["WTF_CSRF_ENABLED"] = False
                rec = upsert_digest_recipient(email="coord@campus.edu", role="coordinator", db_path=db_path)

                with app.test_client() as anon:
                    self.assertEqual(anon.get("/api/admin/weekly-digest/settings").status_code, 403)
                    r_unsub = anon.get(f"/api/admin/weekly-digest/unsubscribe?token={rec['unsubscribe_token']}")
                    self.assertEqual(r_unsub.status_code, 200)
                    self.assertTrue(r_unsub.get_json()["unsubscribed"])
            finally:
                config.Config.DATABASE_PATH = orig_db


if __name__ == "__main__":
    unittest.main()
