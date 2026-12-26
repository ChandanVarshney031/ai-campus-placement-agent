"""SQLite EXPLAIN QUERY PLAN linter for detecting full table scans in CI.

Runs EXPLAIN QUERY PLAN against an in-memory or file SQLite connection and
flags SCAN operations that may indicate missing indexes.
"""

from __future__ import annotations

import sqlite3
from typing import Dict, List


def lint_sqlite_query(conn: sqlite3.Connection, sql: str) -> Dict[str, object]:
    """Run EXPLAIN QUERY PLAN for a query and flag full table scans."""
    cursor = conn.execute(f"EXPLAIN QUERY PLAN {sql}")
    rows = [str(row[-1]) for row in cursor.fetchall()]
    full_scans = [detail for detail in rows if "SCAN " in detail and "USING INDEX" not in detail and "USING COVERING INDEX" not in detail]
    return {
        "sql": sql,
        "plan": rows,
        "full_scans": full_scans,
        "ok": len(full_scans) == 0,
    }
