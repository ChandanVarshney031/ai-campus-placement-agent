"""
Concurrent SQLite Analysis Write Guard (utils/sqlite_write_guard.py)
====================================================================
Prevents concurrent analysis writes from corrupting SQLite records or raising
`database is locked` errors by enabling WAL mode, `busy_timeout`, `BEGIN
IMMEDIATE` transactions, and a thread-level write lock with bounded retries (#1590).
"""

import os
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, Optional
from db.connection import open_sqlite_connection


class SafeSQLiteWriter:
    """Thread-safe SQLite writer with WAL mode and busy-retry handling."""

    def __init__(self, db_path: str, busy_timeout_ms: int = 5000, max_retries: int = 4) -> None:
        self.db_path = db_path
        self.busy_timeout_ms = busy_timeout_ms
        self.max_retries = max_retries
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = open_sqlite_connection(self.db_path, timeout=self.busy_timeout_ms / 1000.0, isolation_level=None)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=" + str(int(self.busy_timeout_ms)) + ";")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS analysis_records (
                        id TEXT PRIMARY KEY,
                        student_id TEXT NOT NULL,
                        ats_score INTEGER NOT NULL,
                        payload_json TEXT NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
            finally:
                conn.close()

    def write_with_retry(self, write_fn: Callable[[sqlite3.Connection], Any]) -> Any:
        """
        Executes `write_fn(conn)` inside a serialized `BEGIN IMMEDIATE` transaction
        with bounded exponential backoff on transient SQLite lock errors.
        """
        last_err: Optional[Exception] = None
        for attempt in range(self.max_retries):
            with self._lock:
                conn = self._connect()
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    result = write_fn(conn)
                    conn.execute("COMMIT")
                    return result
                except sqlite3.OperationalError as exc:
                    try:
                        conn.execute("ROLLBACK")
                    except Exception:
                        pass
                    last_err = exc
                    if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                        raise
                except Exception:
                    try:
                        conn.execute("ROLLBACK")
                    except Exception:
                        pass
                    raise
                finally:
                    conn.close()
            time.sleep(0.02 * (2 ** attempt))

        raise RuntimeError(f"SQLite write failed after {self.max_retries} retries: {last_err}")

    def upsert_analysis(self, analysis_id: str, student_id: str, ats_score: int, payload_json: str) -> Dict[str, Any]:
        now = time.time()

        def _op(conn: sqlite3.Connection) -> Dict[str, Any]:
            conn.execute(
                """
                INSERT OR REPLACE INTO analysis_records (id, student_id, ats_score, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (analysis_id, student_id, int(ats_score), payload_json, now),
            )
            return {"id": analysis_id, "student_id": student_id, "ats_score": int(ats_score)}

        return self.write_with_retry(_op)

    def count_records(self) -> int:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute("SELECT COUNT(*) FROM analysis_records").fetchone()
                return int(row[0]) if row else 0
            finally:
                conn.close()
