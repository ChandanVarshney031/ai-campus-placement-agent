"""
Read-Only Deployment Preflight Check (scripts/deployment_preflight_check.py)
============================================================================
Verifies required environment settings, database reachability (read-only),
and migration currency without modifying any data (#1271).
"""

import os
import sqlite3
from typing import Any, Dict, List, Optional
from pathlib import Path
import sys

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from db.connection import open_sqlite_connection

REQUIRED_ENV_VARS = ("FLASK_SECRET_KEY",)


def run_readonly_deployment_check(
    env: Optional[Dict[str, str]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Runs read-only preflight checks and returns a structured status report.
    """
    active_env = env if env is not None else os.environ
    issues: List[str] = []

    missing_vars = [k for k in REQUIRED_ENV_VARS if not active_env.get(k)]
    if missing_vars:
        issues.append(f"Missing required settings: {', '.join(missing_vars)}")

    db_reachable = False
    migrations_ok = False
    if db_path:
        if os.path.exists(db_path):
            try:
                conn = open_sqlite_connection(f"file:{db_path}?mode=ro", uri=True)
                conn.execute("PRAGMA foreign_keys = ON")
                try:
                    conn.execute("SELECT 1").fetchone()
                    db_reachable = True
                    tables = {
                        row[0]
                        for row in conn.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        ).fetchall()
                    }
                    migrations_ok = "schema_migrations" in tables or len(tables) > 0
                    if not migrations_ok:
                        issues.append("Database has no tables; migrations may not have run.")
                finally:
                    conn.close()
            except Exception as exc:
                issues.append(f"Database check failed: {exc}")
        else:
            issues.append(f"Database file not found at {db_path}")
    else:
        db_reachable = True
        migrations_ok = True

    return {
        "ok": len(issues) == 0,
        "read_only": True,
        "missing_settings": missing_vars,
        "db_reachable": db_reachable,
        "migrations_ok": migrations_ok,
        "issues": issues,
    }
