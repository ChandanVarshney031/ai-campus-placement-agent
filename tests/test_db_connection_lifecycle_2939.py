"""
Tests for Centralized DB Connection Helper, Request Teardown & sqlite3.connect Audit (#2939).
"""

from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest import mock

# Minimal stubs ONLY when running under stripped system Python without python-dotenv / flask
if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
    _dotenv_stub = types.ModuleType("dotenv")
    _dotenv_stub.__spec__ = importlib.machinery.ModuleSpec("dotenv", None)
    _dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = _dotenv_stub

HAS_REAL_FLASK = importlib.util.find_spec("flask") is not None

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from db.connection import (  # noqa: E402
    close_request_connections,
    get_connection,
    get_db_connection,
    get_tracked_request_connections,
    open_sqlite_connection,
    transaction,
)


def _assert_conn_closed(testcase: unittest.TestCase, conn: sqlite3.Connection) -> None:
    with testcase.assertRaises(sqlite3.ProgrammingError) as ctx:
        conn.execute("SELECT 1")
    testcase.assertIn("closed", str(ctx.exception).lower())


class TestSqliteConnectAuditAndCentralization(unittest.TestCase):
    def test_no_direct_sqlite_connect_calls_outside_central_helper(self):
        scan_roots = [
            REPO_ROOT / "app.py",
            REPO_ROOT / "db",
            REPO_ROOT / "routes",
            REPO_ROOT / "utils",
            REPO_ROOT / "scripts",
            REPO_ROOT / "agents",
            REPO_ROOT / "blueprints",
        ]
        py_files: list[Path] = []
        for entry in scan_roots:
            if entry.is_file():
                py_files.append(entry)
            elif entry.exists():
                py_files.extend(sorted(entry.rglob("*.py")))

        direct_calls: list[str] = []
        central_calls: list[str] = []
        for py_file in py_files:
            rel = py_file.relative_to(REPO_ROOT).as_posix()
            text = py_file.read_text(encoding="utf-8", errors="ignore")
            try:
                tree = ast.parse(text, filename=rel)
            except SyntaxError:
                for lineno, line in enumerate(text.splitlines(), start=1):
                    if "sqlite3.connect(" in line or "_sqlite3.connect(" in line:
                        direct_calls.append(f"{rel}:{lineno}")
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if (
                        node.func.attr == "connect"
                        and isinstance(node.func.value, ast.Name)
                        and node.func.value.id in ("sqlite3", "_sqlite3")
                    ):
                        entry_str = f"{rel}:{node.lineno}"
                        if rel == "db/connection.py":
                            central_calls.append(entry_str)
                        else:
                            direct_calls.append(entry_str)

        self.assertEqual(len(central_calls), 1, f"Expected single sqlite3.connect in db/connection.py, got {central_calls}")
        self.assertEqual(
            direct_calls,
            [],
            "Found direct sqlite3.connect calls bypassing db.connection.open_sqlite_connection:\n"
            + "\n".join(direct_calls),
        )

    def test_audit_document_and_flask_teardown_registered(self):
        audit_doc = (REPO_ROOT / "docs" / "SQLITE_CONNECTION_AUDIT.md").read_text(encoding="utf-8")
        self.assertIn("open_sqlite_connection", audit_doc)
        self.assertIn("close_request_connections", audit_doc)
        self.assertIn("utils/rate_limiter.py", audit_doc)
        self.assertIn("utils/backup_restoration.py", audit_doc)

        routes_init = (REPO_ROOT / "routes" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("@app.teardown_appcontext", routes_init)
        self.assertIn("close_request_connections(exception=exception)", routes_init)


class TestRequestConnectionTeardownOnError(unittest.TestCase):
    def test_context_managers_close_and_rollback_on_exception(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test_ctx_mgr.db")
            with get_connection(db_path) as setup_conn:
                setup_conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
                setup_conn.commit()
            _assert_conn_closed(self, setup_conn)

            with self.assertRaises(RuntimeError):
                with transaction(db_path) as cur:
                    cur.execute("INSERT INTO items (name) VALUES ('should_rollback')")
                    raise RuntimeError("boom inside transaction")

            with get_connection(db_path) as verify_conn:
                rows = verify_conn.execute("SELECT name FROM items").fetchall()
                self.assertEqual(rows, [])

    def test_untracked_connection_excluded_from_request_cleanup(self):
        fake_g = types.SimpleNamespace()
        fake_flask = types.SimpleNamespace(has_app_context=lambda: True, g=fake_g)
        with mock.patch.dict(sys.modules, {"flask": fake_flask}):
            conn = open_sqlite_connection(":memory:", check_same_thread=False, track_request=False)
            try:
                self.assertEqual(get_tracked_request_connections(), [])
                closed = close_request_connections(RuntimeError("request failed"))
                self.assertEqual(closed, 0)
                self.assertEqual(conn.execute("SELECT 42").fetchone()[0], 42)
            finally:
                conn.close()

    def test_request_exception_closes_and_rolls_back_leaked_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test_request_leak.db")
            with get_connection(db_path) as init_conn:
                init_conn.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, label TEXT)")
                init_conn.commit()

            leaked_connections: list[sqlite3.Connection] = []

            if HAS_REAL_FLASK:
                from flask import Flask
                import config

                app = Flask("test_request_teardown_2939")
                app.config["TESTING"] = True

                @app.teardown_appcontext
                def _teardown(exception=None):
                    close_request_connections(exception=exception)

                @app.route("/explode")
                def _explode():
                    conn = get_db_connection(db_path)
                    leaked_connections.append(conn)
                    conn.execute("INSERT INTO events (label) VALUES ('uncommitted')")
                    raise RuntimeError("Simulated unhandled error inside request")

                with mock.patch.object(config, "DATABASE_PATH", db_path):
                    with app.test_client() as client:
                        with self.assertRaises(RuntimeError):
                            client.get("/explode")
            else:
                # Simulated active Flask request/app context lifecycle when Flask is absent
                fake_g = types.SimpleNamespace()
                fake_flask = types.SimpleNamespace(has_app_context=lambda: True, g=fake_g)
                with mock.patch.dict(sys.modules, {"flask": fake_flask}):
                    exc_caught = None
                    try:
                        conn = get_db_connection(db_path)
                        leaked_connections.append(conn)
                        conn.execute("INSERT INTO events (label) VALUES ('uncommitted')")
                        raise RuntimeError("Simulated unhandled error inside request")
                    except RuntimeError as exc:
                        exc_caught = exc
                    finally:
                        closed = close_request_connections(exception=exc_caught)
                    self.assertEqual(closed, 1)

            self.assertEqual(len(leaked_connections), 1)
            _assert_conn_closed(self, leaked_connections[0])

            # Confirm uncommitted write was rolled back and DB is unlocked for subsequent writes
            with get_connection(db_path) as verify_conn:
                self.assertEqual(verify_conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
                verify_conn.execute("INSERT INTO events (label) VALUES ('after_error_ok')")
                verify_conn.commit()
                self.assertEqual(verify_conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
