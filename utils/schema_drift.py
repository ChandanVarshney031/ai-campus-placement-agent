"""
SQLite Live Schema Drift Detector (#3412)
=========================================
Compares a live SQLite database's tables, columns, and declared column types
against the reference schema produced by running all migrations on a fresh
empty database. Strictly inspects schema metadata (`sqlite_master` and
`PRAGMA table_info`) without reading or printing any row data.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any, Dict, List, Mapping, Optional
from urllib.parse import quote

import config
from db.connection import open_sqlite_connection
from utils.persistent_db import is_persistent_database_configured, validate_database_url
from utils.sql_safety import build_pragma_table_info_sql

logger = logging.getLogger(__name__)


def normalize_sqlite_type(raw_type: Optional[str]) -> str:
    """Normalize SQLite declared column types for deterministic comparison."""
    return " ".join(str(raw_type or "").strip().upper().split())


def introspect_sqlite_connection(conn: sqlite3.Connection) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """Extract table and column metadata from an open SQLite connection (no row data read)."""
    table_rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()

    schema: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for row in table_rows:
        table_name = str(row[0])
        col_rows = conn.execute(build_pragma_table_info_sql(table_name)).fetchall()
        columns: Dict[str, Dict[str, Any]] = {}
        for col in col_rows:
            col_name = str(col[1])
            columns[col_name.lower()] = {
                "name": col_name,
                "type": normalize_sqlite_type(col[2]),
                "notnull": int(col[3] or 0),
                "pk": int(col[5] or 0),
            }
        schema[table_name.lower()] = {
            "table_name": table_name,
            "columns": columns,
        }
    return schema


def introspect_sqlite_file(db_path: str | Path, *, readonly: bool = True) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """Introspect a SQLite database file without executing any data queries."""
    path_str = os.fspath(db_path)
    if readonly:
        abs_path = os.path.abspath(path_str)
        uri = f"file:{quote(abs_path)}?mode=ro"
        conn = open_sqlite_connection(uri, uri=True, row_factory=None, track_request=False)
    else:
        conn = open_sqlite_connection(path_str, row_factory=None, track_request=False)
    try:
        return introspect_sqlite_connection(conn)
    finally:
        conn.close()


def build_expected_schema(
    *,
    migrations_dir: Optional[str] = None,
) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """Run all migrations against a fresh empty SQLite DB and introspect its schema."""
    from db.migrations import run_migrations

    with tempfile.TemporaryDirectory(prefix="schema_drift_ref_") as tmpdir:
        ref_db = str(Path(tmpdir) / "expected_reference.db")
        run_migrations(ref_db)
        if migrations_dir and os.path.isdir(migrations_dir):
            from utils.migrations import run_database_migrations

            run_database_migrations(db_path=ref_db, migrations_directory=str(migrations_dir))
        return introspect_sqlite_file(ref_db, readonly=True)


def compare_schemas(
    expected_schema: Mapping[str, Mapping[str, Any]],
    live_schema: Mapping[str, Mapping[str, Any]],
) -> Dict[str, Any]:
    """Compare expected vs live schemas, reporting missing tables, missing columns, and type differences."""
    missing_tables: List[str] = []
    missing_columns: List[Dict[str, str]] = []
    type_differences: List[Dict[str, str]] = []

    for table_key in sorted(expected_schema.keys()):
        exp_entry = expected_schema[table_key]
        exp_table_name = str(exp_entry.get("table_name", table_key))
        exp_cols = exp_entry.get("columns") or {}

        live_entry = live_schema.get(table_key)
        if live_entry is None:
            missing_tables.append(exp_table_name)
            continue

        live_table_name = str(live_entry.get("table_name", exp_table_name))
        live_cols = live_entry.get("columns") or {}

        for col_key in sorted(exp_cols.keys()):
            exp_col = exp_cols[col_key]
            exp_col_name = str(exp_col["name"])
            exp_type = str(exp_col["type"])

            live_col = live_cols.get(col_key)
            if live_col is None:
                missing_columns.append(
                    {
                        "table": live_table_name,
                        "column": exp_col_name,
                        "expected_type": exp_type,
                    }
                )
                continue

            actual_type = str(live_col["type"])
            if exp_type != actual_type:
                type_differences.append(
                    {
                        "table": live_table_name,
                        "column": str(live_col["name"]),
                        "expected_type": exp_type,
                        "actual_type": actual_type,
                    }
                )

    has_drift = bool(missing_tables or missing_columns or type_differences)
    return {
        "has_drift": has_drift,
        "expected_table_count": len(expected_schema),
        "live_table_count": len(live_schema),
        "missing_tables": missing_tables,
        "missing_columns": missing_columns,
        "type_differences": type_differences,
    }


def _resolve_sqlite_target(db_path: Optional[Any]) -> tuple[Optional[str], Optional[str]]:
    """Resolve SQLite file path or return a non-SQLite skip reason."""
    raw = str(db_path if db_path is not None else getattr(config, "DATABASE_PATH", "")).strip()
    lower = raw.lower()
    if lower.startswith(("postgresql://", "postgres://")):
        return None, "PostgreSQL URI specified; SQLite schema drift check skipped."
    if db_path is None and is_persistent_database_configured():
        return None, "PostgreSQL backend active; SQLite schema drift check skipped."
    if lower.startswith("sqlite:"):
        info = validate_database_url(raw)
        return str(info["path"]), None
    return raw, None


def format_schema_drift_report(report: Mapping[str, Any]) -> str:
    """Format a human-readable schema drift summary containing only schema metadata (no row data)."""
    if report.get("skipped"):
        return f"Schema drift check skipped: {report.get('skip_reason', 'non-SQLite backend')}"
    if report.get("database_exists") is False:
        return f"Schema drift check failed: database file does not exist ({report.get('database_path')})."
    if not report.get("has_drift"):
        return (
            f"Schema check OK: live SQLite database matches expected migration schema "
            f"({report.get('expected_table_count', 0)} tables verified)."
        )

    lines = [
        f"SQLite schema drift detected in '{report.get('database_path')}':"
    ]
    missing_tables = report.get("missing_tables") or []
    if missing_tables:
        lines.append(f"  Missing tables ({len(missing_tables)}):")
        for tbl in missing_tables:
            lines.append(f"    - {tbl}")

    missing_columns = report.get("missing_columns") or []
    if missing_columns:
        lines.append(f"  Missing columns ({len(missing_columns)}):")
        for item in missing_columns:
            exp_t = item.get("expected_type") or "<untyped>"
            lines.append(f"    - {item['table']}.{item['column']} (expected type: {exp_t})")

    type_diffs = report.get("type_differences") or []
    if type_diffs:
        lines.append(f"  Column type differences ({len(type_diffs)}):")
        for item in type_diffs:
            exp_t = item.get("expected_type") or "<untyped>"
            act_t = item.get("actual_type") or "<untyped>"
            lines.append(
                f"    - {item['table']}.{item['column']} (expected: {exp_t}, actual: {act_t})"
            )

    return "\n".join(lines)


def check_sqlite_schema_drift(
    db_path: Optional[Any] = None,
    *,
    migrations_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Compare live SQLite database schema with expected schema from migrations."""
    target_path, skip_reason = _resolve_sqlite_target(db_path)
    if skip_reason is not None or not target_path:
        return {
            "skipped": True,
            "skip_reason": skip_reason or "No SQLite database configured.",
            "database_path": target_path,
            "database_exists": False,
            "has_drift": False,
            "missing_tables": [],
            "missing_columns": [],
            "type_differences": [],
        }

    if not os.path.exists(target_path):
        return {
            "skipped": False,
            "database_path": target_path,
            "database_exists": False,
            "has_drift": True,
            "missing_tables": [],
            "missing_columns": [],
            "type_differences": [],
            "error": f"SQLite database file not found: {target_path}",
        }

    expected_schema = build_expected_schema(migrations_dir=migrations_dir)
    live_schema = introspect_sqlite_file(target_path, readonly=True)
    diff = compare_schemas(expected_schema, live_schema)
    return {
        "skipped": False,
        "database_path": target_path,
        "database_exists": True,
        **diff,
    }


def run_startup_schema_drift_check(
    db_path: Optional[Any] = None,
    *,
    migrations_dir: Optional[str] = None,
    target_logger: Optional[logging.Logger] = None,
) -> Dict[str, Any]:
    """Run non-blocking startup schema drift check and emit a clear warning on drift."""
    log = target_logger or logger
    try:
        report = check_sqlite_schema_drift(db_path, migrations_dir=migrations_dir)
    except Exception as exc:
        log.warning("Startup SQLite schema drift check could not complete: %s", exc)
        return {"skipped": False, "has_drift": False, "error": str(exc)}

    if report.get("has_drift"):
        log.warning("%s", format_schema_drift_report(report))
    return report
