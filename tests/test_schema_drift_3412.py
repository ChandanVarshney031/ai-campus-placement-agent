"""
Tests for Live SQLite Schema Drift Detector, Diagnostic CLI, and Startup Warning (#3412).
"""

from __future__ import annotations

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import logging
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest

# Minimal dotenv/flask stubs only when running under stripped system Python without packages
if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
    _dotenv_stub = types.ModuleType("dotenv")
    _dotenv_stub.__spec__ = importlib.machinery.ModuleSpec("dotenv", None)
    _dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = _dotenv_stub

HAS_FLASK = importlib.util.find_spec("flask") is not None

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from db.migrations import run_migrations  # noqa: E402
from scripts.check_schema_drift import main as drift_cli_main  # noqa: E402
from utils.schema_drift import (  # noqa: E402
    check_sqlite_schema_drift,
    format_schema_drift_report,
    run_startup_schema_drift_check,
)


class _ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class TestSqliteSchemaDriftDetector3412(unittest.TestCase):
    def _create_clean_db(self, tmpdir: str, name: str = "live.db") -> str:
        db_path = str(Path(tmpdir) / name)
        run_migrations(db_path)
        return db_path

    def test_clean_migrated_database_reports_no_drift_and_cli_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = self._create_clean_db(tmp)
            report = check_sqlite_schema_drift(db_path)

            self.assertFalse(report["has_drift"])
            self.assertTrue(report["database_exists"])
            self.assertEqual(report["missing_tables"], [])
            self.assertEqual(report["missing_columns"], [])
            self.assertEqual(report["type_differences"], [])
            self.assertGreater(report["expected_table_count"], 10)

            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = drift_cli_main(["--db", db_path])
            self.assertEqual(code, 0)
            self.assertIn("Schema check OK", stdout.getvalue())
            self.assertEqual(stderr.getvalue(), "")

    def test_missing_column_is_reported_without_printing_row_data_and_cli_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = self._create_clean_db(tmp)
            secret_sentinel = "CONFIDENTIAL_ROW_SENTINEL_99182"

            # Recreate `calendar_event_revisions` missing the `last_status` column and seed row data
            conn = sqlite3.connect(db_path)
            try:
                conn.execute("DROP TABLE calendar_event_revisions")
                conn.execute(
                    """
                    CREATE TABLE calendar_event_revisions (
                        uid TEXT PRIMARY KEY,
                        student_id TEXT NOT NULL DEFAULT '',
                        content_hash TEXT NOT NULL,
                        sequence INTEGER NOT NULL DEFAULT 0,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    "INSERT INTO calendar_event_revisions (uid, student_id, content_hash, sequence, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    ("uid-1", secret_sentinel, "hash-1", 1, "2026-12-27T00:00:00Z"),
                )
                conn.commit()
            finally:
                conn.close()

            report = check_sqlite_schema_drift(db_path)
            self.assertTrue(report["has_drift"])
            missing_pairs = {(item["table"], item["column"]) for item in report["missing_columns"]}
            self.assertIn(("calendar_event_revisions", "last_status"), missing_pairs)

            formatted = format_schema_drift_report(report)
            self.assertIn("calendar_event_revisions.last_status", formatted)
            self.assertNotIn(secret_sentinel, formatted)
            self.assertNotIn(secret_sentinel, json.dumps(report))

            # CLI must exit non-zero and never print row data
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = drift_cli_main(["--db", db_path])
            self.assertEqual(code, 1)
            self.assertIn("calendar_event_revisions.last_status", stderr.getvalue())
            self.assertNotIn(secret_sentinel, stdout.getvalue() + stderr.getvalue())

            # JSON mode also exits non-zero cleanly
            json_out = io.StringIO()
            with contextlib.redirect_stdout(json_out):
                json_code = drift_cli_main(["--db", db_path, "--json"])
            self.assertEqual(json_code, 1)
            parsed = json.loads(json_out.getvalue())
            self.assertTrue(parsed["has_drift"])
            self.assertNotIn(secret_sentinel, json_out.getvalue())

    def test_missing_table_and_column_type_difference_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = self._create_clean_db(tmp)
            conn = sqlite3.connect(db_path)
            try:
                # 1. Drop an expected table
                conn.execute("DROP TABLE student_practice_preferences")
                # 2. Change column declared type (`sequence INTEGER` -> `sequence TEXT`)
                conn.execute("DROP TABLE calendar_event_revisions")
                conn.execute(
                    """
                    CREATE TABLE calendar_event_revisions (
                        uid TEXT PRIMARY KEY,
                        student_id TEXT NOT NULL DEFAULT '',
                        content_hash TEXT NOT NULL,
                        sequence TEXT NOT NULL DEFAULT '0',
                        last_status TEXT NOT NULL DEFAULT 'CONFIRMED',
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()

            report = check_sqlite_schema_drift(db_path)
            self.assertTrue(report["has_drift"])
            self.assertIn("student_practice_preferences", report["missing_tables"])
            type_diffs = {
                (item["table"], item["column"]): (item["expected_type"], item["actual_type"])
                for item in report["type_differences"]
            }
            self.assertEqual(
                type_diffs.get(("calendar_event_revisions", "sequence")),
                ("INTEGER", "TEXT"),
            )

            formatted = format_schema_drift_report(report)
            self.assertIn("student_practice_preferences", formatted)
            self.assertIn("calendar_event_revisions.sequence", formatted)
            self.assertIn("expected: INTEGER, actual: TEXT", formatted)

    def test_startup_check_logs_clear_warning_on_drift_and_silent_when_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            clean_db = self._create_clean_db(tmp, "clean.db")
            test_logger = logging.getLogger("test.schema_drift.3412")
            test_logger.handlers = []
            handler = _ListHandler()
            test_logger.addHandler(handler)
            test_logger.setLevel(logging.DEBUG)
            test_logger.propagate = False

            clean_rep = run_startup_schema_drift_check(clean_db, target_logger=test_logger)
            self.assertFalse(clean_rep["has_drift"])
            self.assertEqual(handler.records, [])

            # Drop column and re-run startup check -> clear WARNING logged
            conn = sqlite3.connect(clean_db)
            try:
                conn.execute("DROP TABLE student_practice_preferences")
                conn.commit()
            finally:
                conn.close()

            drift_rep = run_startup_schema_drift_check(clean_db, target_logger=test_logger)
            self.assertTrue(drift_rep["has_drift"])
            warnings = [r for r in handler.records if r.levelno == logging.WARNING]
            self.assertEqual(len(warnings), 1)
            msg = warnings[0].getMessage()
            self.assertIn("SQLite schema drift detected", msg)
            self.assertIn("student_practice_preferences", msg)

    def test_missing_database_file_and_postgres_skip_behavior(self):
        missing_rep = check_sqlite_schema_drift("/tmp/nonexistent_schema_drift_3412.db")
        self.assertTrue(missing_rep["has_drift"])
        self.assertFalse(missing_rep["database_exists"])

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = drift_cli_main(["--db", "/tmp/nonexistent_schema_drift_3412.db"])
        self.assertEqual(code, 2)

        pg_rep = check_sqlite_schema_drift("postgresql://user:pass@localhost:5432/appdb")
        self.assertTrue(pg_rep["skipped"])
        self.assertFalse(pg_rep["has_drift"])

    def test_startup_hook_wired_in_config_and_create_app(self):
        routes_init = (REPO_ROOT / "routes" / "__init__.py").read_text(encoding="utf-8")
        cfg_py = (REPO_ROOT / "config.py").read_text(encoding="utf-8")
        self.assertIn("ENABLE_SCHEMA_DRIFT_CHECK", cfg_py)
        self.assertIn("ENABLE_SCHEMA_DRIFT_CHECK", routes_init)
        self.assertIn("run_startup_schema_drift_check", routes_init)


if __name__ == "__main__":
    unittest.main()
