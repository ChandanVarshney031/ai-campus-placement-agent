import os
import glob
import logging
import re
import sqlite3
from typing import List, Dict, Any, Optional
import config
from db.connection import create_connection, is_postgres_connection, open_sqlite_connection
from db.migrations import (
    MigrationError,
    _parse_version_number,
    _record_applied_migration,
    ensure_migration_table as _ensure_migration_tables_cursor,
)
from utils.persistent_db import is_persistent_database_configured

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migrations")


def ensure_migration_table(conn: sqlite3.Connection) -> None:
    """
    Create schema_migrations and schema_version tracking tables if missing.
    """
    cursor = conn.cursor()
    _ensure_migration_tables_cursor(cursor)
    conn.commit()


def get_applied_migrations(conn: sqlite3.Connection) -> List[str]:
    """
    Returns list of already applied migration version keys in sorted order.
    """
    ensure_migration_table(conn)
    cursor = conn.cursor()
    cursor.execute("SELECT version FROM schema_migrations ORDER BY version ASC")
    return [row[0] for row in cursor.fetchall()]


def get_available_migrations(migrations_directory: Optional[str] = None) -> List[Dict[str, str]]:
    """
    Discover all SQL migration scripts in ascending numerical order.
    """
    target_dir = migrations_directory or MIGRATIONS_DIR
    if not os.path.exists(target_dir):
        return []

    pattern = os.path.join(target_dir, "*.sql")
    files = glob.glob(pattern)
    migrations = []
    for f in files:
        base = os.path.basename(f)
        version = os.path.splitext(base)[0]
        num = _parse_version_number(version)
        migrations.append({
            "version": version,
            "version_num": num if num is not None else float("inf"),
            "filename": base,
            "filepath": f,
        })

    migrations.sort(key=lambda m: (m["version_num"], m["filename"]))
    return [
        {"version": m["version"], "filename": m["filename"], "filepath": m["filepath"]}
        for m in migrations
    ]


def _has_executable_sql(stmt: str) -> bool:
    """Return True if a SQL fragment contains non-comment, non-whitespace SQL."""
    without_block = re.sub(r"/\*.*?\*/", "", stmt, flags=re.DOTALL)
    lines = [
        line for line in without_block.splitlines() if not line.lstrip().startswith("--")
    ]
    return bool("".join(lines).strip())


def _split_sql_statements(sql_content: str) -> List[str]:
    """
    Split SQL migration content into executable statements while preserving
    string literals, comments, and triggers so multi-statement DDL runs inside
    a single explicit transaction without executescript() implicit commits.
    """
    statements: List[str] = []
    start = 0
    length = len(sql_content)
    idx = 0
    while idx < length:
        if sql_content[idx] == ";":
            candidate = sql_content[start:idx + 1]
            if sqlite3.complete_statement(candidate):
                stripped = candidate.strip()
                if stripped and _has_executable_sql(stripped):
                    statements.append(stripped)
                start = idx + 1
        idx += 1

    leftover = sql_content[start:].strip()
    if leftover and _has_executable_sql(leftover):
        statements.append(leftover)
    return statements


def apply_migration(conn: sqlite3.Connection, migration: Dict[str, str]) -> bool:
    """
    Execute a single numbered migration script inside an atomic transaction
    and record its completion in both schema_migrations and schema_version.
    """
    version = migration["version"]
    filepath = migration["filepath"]
    with open(filepath, "r", encoding="utf-8") as f:
        sql_content = f.read()

    statements = _split_sql_statements(sql_content)
    cursor = conn.cursor()
    try:
        if not is_postgres_connection(conn):
            if getattr(conn, "in_transaction", False):
                conn.commit()
            cursor.execute("BEGIN")
        for stmt in statements:
            cursor.execute(stmt)
        _record_applied_migration(cursor, version, f"Applied from {migration['filename']}")
        conn.commit()
        logger.info(f"Successfully applied database migration: {version}")
        return True
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        err_msg = f"Failed to apply database migration '{version}' (rolled back): {e}"
        logger.error(err_msg)
        raise MigrationError(err_msg) from e


def _use_postgres_target(db_path: Optional[str]) -> bool:
    if not is_persistent_database_configured():
        return False
    default_db = getattr(config, "DATABASE_PATH", None)
    return db_path is None or (default_db is not None and str(db_path) == str(default_db))


def run_database_migrations(db_path: Optional[str] = None, migrations_directory: Optional[str] = None) -> Dict[str, Any]:
    """
    Main migration runner: discovers pending migrations, executes them sequentially,
    and returns migration execution summary metrics (#204).
    """
    if _use_postgres_target(db_path):
        conn = create_connection(db_path)
    else:
        target_db = db_path or config.DATABASE_PATH
        os.makedirs(os.path.dirname(os.path.abspath(target_db)), exist_ok=True)
        conn = open_sqlite_connection(target_db)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row

    try:
        ensure_migration_table(conn)
        applied = set(get_applied_migrations(conn))
        available = get_available_migrations(migrations_directory)

        pending = [m for m in available if m["version"] not in applied]
        applied_now = []

        for mig in pending:
            apply_migration(conn, mig)
            applied_now.append(mig["version"])

        total_applied = len(applied) + len(applied_now)
        logger.info(f"Database migration check completed. {len(applied_now)} applied, {total_applied} total.")

        return {
            "status": "success",
            "applied_count": len(applied_now),
            "applied_versions": applied_now,
            "total_versions": total_applied,
            "pending_count": 0
        }
    finally:
        conn.close()


def get_migration_status(db_path: Optional[str] = None, migrations_directory: Optional[str] = None) -> Dict[str, Any]:
    """
    Reports current database schema version status against available disk migrations (#204).
    """
    if _use_postgres_target(db_path):
        conn = create_connection(db_path)
    else:
        target_db = db_path or config.DATABASE_PATH
        if not os.path.exists(target_db):
            return {
                "database_exists": False,
                "applied_count": 0,
                "pending_count": len(get_available_migrations(migrations_directory)),
                "migrations": []
            }

        conn = open_sqlite_connection(target_db)
        conn.execute("PRAGMA foreign_keys = ON")
    try:
        applied = set(get_applied_migrations(conn))
        available = get_available_migrations(migrations_directory)
        history = []
        for m in available:
            history.append({
                "version": m["version"],
                "filename": m["filename"],
                "status": "applied" if m["version"] in applied else "pending"
            })
        return {
            "database_exists": True,
            "applied_count": len(applied),
            "pending_count": len([m for m in history if m["status"] == "pending"]),
            "migrations": history
        }
    finally:
        conn.close()
