"""Tests for privacy-safe slow request and slow query logging (#3404)."""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
import sqlite3
import tempfile
import time
import types
import unittest
from unittest.mock import patch

import config
from db.connection import open_sqlite_connection
from utils import performance_monitor as pm
from utils import slow_query_logger as sql_log

HAS_FLASK = importlib.util.find_spec("flask") is not None


class TestSlowRequestAndQueryLogging3404(unittest.TestCase):
    """Verify configurable slow-request and slow-query logging without PII or params."""

    def setUp(self) -> None:
        pm.clear_recent_slow_requests()
        sql_log.clear_recent_slow_queries()

    def tearDown(self) -> None:
        pm.clear_recent_slow_requests()
        sql_log.clear_recent_slow_queries()

    def test_sql_normalization_scrubs_inline_literals_and_in_lists(self) -> None:
        raw = """
            SELECT id, email
            FROM users
            WHERE email = 'alice.secret@campus.edu'
              AND grad_year = 2026
              AND id IN (101, 102, 103)
        """
        normalized = sql_log.normalize_query_shape(raw)
        self.assertEqual(
            normalized,
            "SELECT id, email FROM users WHERE email = ? AND grad_year = ? AND id IN (?)",
        )
        self.assertNotIn("alice.secret@campus.edu", normalized)
        self.assertNotIn("2026", normalized)
        self.assertNotIn("101", normalized)

    def test_real_slow_sqlite_query_logs_normalized_statement_and_duration(self) -> None:
        with patch.object(config, "SLOW_QUERY_LOGGING_ENABLED", True), patch.object(
            config, "SLOW_QUERY_THRESHOLD_MS", 5.0
        ):
            with tempfile.TemporaryDirectory() as tmpdir:
                db_path = Path(tmpdir) / "slow_q.db"
                conn = open_sqlite_connection(db_path, track_request=False, factory=pm.MonitoredConnection)
                try:
                    conn.execute("CREATE TABLE demo_users (id INTEGER PRIMARY KEY, email TEXT)")
                    conn.execute(
                        "INSERT INTO demo_users (email) VALUES (?)",
                        ("hidden_student@university.edu",),
                    )
                    conn.create_function(
                        "slow_delay",
                        1,
                        lambda v: (time.sleep(0.015), v)[1],
                    )
                    with self.assertLogs(sql_log.logger, level="WARNING") as log_ctx:
                        cur = conn.cursor()
                        cur.execute(
                            "SELECT slow_delay(email) FROM demo_users WHERE email = 'hidden_student@university.edu' AND id = 1"
                        )
                        cur.fetchall()
                finally:
                    conn.close()

            combined_logs = "\n".join(log_ctx.output)
            self.assertIn("[SLOW QUERY]", combined_logs)
            self.assertIn("SELECT slow_delay(email) FROM demo_users WHERE email = ? AND id = ?", combined_logs)
            self.assertNotIn("hidden_student@university.edu", combined_logs)
            recent = sql_log.get_recent_slow_queries()
            self.assertGreaterEqual(len(recent), 1)
            self.assertGreaterEqual(recent[-1]["duration_ms"], 5.0)

    def test_slow_query_feature_can_be_disabled(self) -> None:
        with patch.object(config, "SLOW_QUERY_LOGGING_ENABLED", False):
            self.assertFalse(sql_log.is_slow_query_logging_enabled())
            res = sql_log.record_slow_query("SELECT * FROM users WHERE id = 1", 999.0)
            self.assertIsNone(res)
            self.assertEqual(sql_log.get_recent_slow_queries(), [])

    def test_deliberately_slow_handler_logs_blueprint_route_duration_and_db_time_without_pii(self) -> None:
        if HAS_FLASK:
            from flask import Blueprint, Flask, jsonify

            app = Flask(__name__)
            app.config["TESTING"] = True
            app.config["PERFORMANCE_MONITORING_ENABLED"] = True
            app.config["SLOW_REQUEST_THRESHOLD_MS"] = 10.0
            pm.init_performance_monitoring(app)

            slow_bp = Blueprint("slow_demo", __name__)

            @slow_bp.route("/demo/<student_handle>/report")
            def slow_demo_handler(student_handle: str):
                conn = open_sqlite_connection(":memory:", factory=pm.MonitoredConnection)
                try:
                    conn.execute("CREATE TABLE t (x INTEGER)")
                    conn.execute("INSERT INTO t (x) VALUES (1)")
                    conn.create_function("db_wait", 1, lambda v: (time.sleep(0.015), v)[1])
                    conn.execute("SELECT db_wait(x) FROM t").fetchall()
                finally:
                    conn.close()
                return jsonify({"ok": True}), 200

            app.register_blueprint(slow_bp)
            client = app.test_client()
            with self.assertLogs(pm.logger, level="WARNING") as log_ctx:
                resp = client.get("/demo/sensitive_student_99/report?token=secret_xyz&email=alice@edu.in")
                self.assertEqual(resp.status_code, 200)

            recent = pm.get_recent_slow_requests()
            self.assertEqual(len(recent), 1)
            entry = recent[0]
            self.assertEqual(entry["blueprint"], "slow_demo")
            self.assertEqual(entry["route"], "/demo/<student_handle>/report")
            self.assertGreaterEqual(entry["duration_ms"], 10.0)
            self.assertGreater(entry["db_duration_ms"], 0.0)

            joined = "\n".join(log_ctx.output)
            self.assertIn("blueprint=slow_demo", joined)
            self.assertIn("route=/demo/<student_handle>/report", joined)
            self.assertNotIn("sensitive_student_99", joined)
            self.assertNotIn("secret_xyz", joined)
            self.assertNotIn("alice@edu.in", joined)

            # Disabling dynamically suppresses recording and logs
            app.config["PERFORMANCE_MONITORING_ENABLED"] = False
            pm.clear_recent_slow_requests()
            resp2 = client.get("/demo/another_student/report?token=abc")
            self.assertEqual(resp2.status_code, 200)
            self.assertEqual(pm.get_recent_slow_requests(), [])
            return

        # Fallback non-Flask execution still verifies route identity redaction,
        # DB time accumulation during a deliberately slow handler, and dynamic disable toggle.
        fake_req = types.SimpleNamespace(
            blueprint="slow_demo",
            endpoint="slow_demo.slow_demo_handler",
            method="GET",
            url_rule=types.SimpleNamespace(rule="/demo/<student_handle>/report"),
            path="/demo/sensitive_student_99/report?token=secret_xyz&email=alice@edu.in",
        )
        bp_name, route_pattern = pm.extract_safe_route_identity(fake_req)
        self.assertEqual(bp_name, "slow_demo")
        self.assertEqual(route_pattern, "/demo/<student_handle>/report")

        # Unmatched fallback path also redacts PII/tokens/ids
        fallback_req = types.SimpleNamespace(
            blueprint="slow_demo",
            endpoint="slow_demo.unknown",
            url_rule=None,
            path="/users/alice@edu.in/records/98765?token=secret_xyz",
        )
        _, fallback_route = pm.extract_safe_route_identity(fallback_req)
        self.assertNotIn("alice@edu.in", fallback_route)
        self.assertNotIn("secret_xyz", fallback_route)
        self.assertNotIn("98765", fallback_route)

        with patch.object(config, "PERFORMANCE_MONITORING_ENABLED", True), patch.object(
            config, "SLOW_REQUEST_THRESHOLD_MS", 10.0
        ):
            self.assertTrue(pm.is_performance_monitoring_enabled())
            self.assertEqual(pm.get_slow_request_threshold_ms(), 10.0)

            tracker = {
                "start_time": time.perf_counter(),
                "db_duration_ms": 0.0,
                "db_query_count": 0,
            }
            token = pm._current_request_perf.set(tracker)
            try:
                conn = open_sqlite_connection(":memory:", track_request=False, factory=pm.MonitoredConnection)
                try:
                    conn.execute("CREATE TABLE t (x INTEGER)")
                    conn.create_function("db_wait", 1, lambda v: (time.sleep(0.015), v)[1])
                    conn.execute("SELECT db_wait(1)").fetchall()
                finally:
                    conn.close()
                total_ms = (time.perf_counter() - tracker["start_time"]) * 1000.0
            finally:
                pm._current_request_perf.reset(token)

            self.assertGreaterEqual(total_ms, pm.get_slow_request_threshold_ms())
            self.assertGreater(tracker["db_duration_ms"], 10.0)
            with self.assertLogs(pm.logger, level="WARNING") as log_ctx:
                logged = pm.record_slow_request_event(
                    blueprint=bp_name,
                    route=route_pattern,
                    method="GET",
                    duration_ms=total_ms,
                    db_duration_ms=tracker["db_duration_ms"],
                    db_query_count=tracker["db_query_count"],
                    threshold_ms=pm.get_slow_request_threshold_ms(),
                    bottleneck="database",
                )
            joined = "\n".join(log_ctx.output)
            self.assertIn("blueprint=slow_demo", joined)
            self.assertIn("route=/demo/<student_handle>/report", joined)
            self.assertIn("duration_ms=", joined)
            self.assertIn("db_ms=", joined)
            self.assertNotIn("sensitive_student_99", joined)
            self.assertNotIn("secret_xyz", joined)
            self.assertNotIn("alice@edu.in", joined)
            self.assertGreater(logged["db_duration_ms"], 10.0)

        with patch.object(config, "PERFORMANCE_MONITORING_ENABLED", False):
            self.assertFalse(pm.is_performance_monitoring_enabled())


if __name__ == "__main__":
    unittest.main()
