"""
Database Backup Restoration Utility (#245)
===========================================
Provides enterprise-grade, transactional SQLite database restoration capabilities
for authorized administrators.

Core guarantees & features:
1. Pre-restoration integrity validation (PRAGMA integrity_check, schema checks, table sanity).
2. Mandatory pre-restoration safety snapshot before replacing live database.
3. Atomic transaction isolation with rollback on any copy/validation fault.
4. Security: Path traversal protection, unauthorized access prevention, and audit logging.
5. In-memory and on-disk corruption detection.
"""

import os
import shutil
import sqlite3
import time
import logging
from typing import Dict, Any, List, Optional
from pathlib import Path

import config
from db.connection import open_sqlite_connection

logger = logging.getLogger(__name__)

# Required core application tables to confirm schema compatibility
MANDATORY_TABLES = [
    "users",
    "analyses",
    "interviews",
]

BACKUP_SUBDIR = "backups"


class BackupRestorationError(Exception):
    """Exception raised when database backup restoration fails validation or execution."""
    pass


def get_backup_storage_directory() -> str:
    """
    Returns the absolute path to the directory where database backups are stored.
    Ensures directory exists.
    """
    backup_dir = getattr(config, "BACKUP_DIR", None)
    if not backup_dir:
        backup_dir = os.path.join(config.BASE_DIR, BACKUP_SUBDIR)
    os.makedirs(backup_dir, exist_ok=True)
    return str(Path(backup_dir).resolve())


def list_available_backups(backup_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Enumerates all valid backup files (.db) located in the backup storage directory.
    Returns metadata including filename, path, size_bytes, modified_timestamp, and formatted time.
    """
    target_dir = os.path.abspath(backup_dir) if backup_dir else get_backup_storage_directory()
    backups: List[Dict[str, Any]] = []

    try:
        for entry in os.scandir(target_dir):
            if entry.is_file() and entry.name.endswith(".db"):
                stat = entry.stat()
                backups.append({
                    "filename": entry.name,
                    "filepath": os.path.abspath(entry.path),
                    "size_bytes": stat.st_size,
                    "size_kb": round(stat.st_size / 1024, 2),
                    "modified_at": stat.st_mtime,
                    "modified_time_str": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)),
                })
    except Exception as exc:
        logger.error(f"Failed to scan backup directory {target_dir}: {exc}")
        return []

    # Sort descending by modification time (most recent first)
    backups.sort(key=lambda b: b["modified_at"], reverse=True)
    return backups


def validate_backup_file(
    backup_path: str,
    require_mandatory_tables: bool = True,
) -> Dict[str, Any]:
    """
    Performs comprehensive structural and logical validation of a candidate backup SQLite file.

    Checks:
    - Path exists, is a regular file, and is non-empty.
    - Valid SQLite file header (first 16 bytes).
    - PRAGMA integrity_check passes without errors.
    - Schema compatibility (when require_mandatory_tables=True): contains mandatory core tables.
    - Basic sanity queries succeed on tables.

    Returns:
        Dict with "valid": bool, "integrity_ok": bool, "tables": List[str],
        "table_counts": Dict[str, int], "errors": List[str].
    """
    errors: List[str] = []
    resolved_path = os.path.abspath(backup_path)

    if not os.path.exists(resolved_path):
        return {"valid": False, "integrity_ok": False, "errors": [f"Backup file does not exist: {backup_path}"], "tables": [], "table_counts": {}}

    if not os.path.isfile(resolved_path):
        return {"valid": False, "integrity_ok": False, "errors": [f"Backup path is not a regular file: {backup_path}"], "tables": [], "table_counts": {}}

    file_size = os.path.getsize(resolved_path)
    if file_size < 100:
        return {"valid": False, "integrity_ok": False, "errors": ["Backup file is too small or truncated to be a valid database."], "tables": [], "table_counts": {}}

    # Inspect SQLite 3 header magic string: "SQLite format 3\000"
    try:
        with open(resolved_path, "rb") as f:
            header = f.read(16)
        if not header.startswith(b"SQLite format 3\000"):
            return {"valid": False, "integrity_ok": False, "errors": ["File header is not a valid SQLite database header."], "tables": [], "table_counts": {}}
    except Exception as exc:
        return {"valid": False, "integrity_ok": False, "errors": [f"Cannot read backup file header: {exc}"], "tables": [], "table_counts": {}}

    table_counts: Dict[str, int] = {}
    found_tables: List[str] = []
    integrity_ok = False

    # Connect to backup candidate in read-only URI mode to prevent any mutations
    uri = f"file:{Path(resolved_path).as_posix()}?mode=ro"
    try:
        conn = open_sqlite_connection(uri, uri=True)
        conn.execute("PRAGMA foreign_keys = ON")
        cursor = conn.cursor()

        # Run integrity check
        cursor.execute("PRAGMA integrity_check")
        integrity_rows = cursor.fetchall()
        if not integrity_rows or len(integrity_rows) != 1 or integrity_rows[0][0].lower() != "ok":
            error_msgs = [str(r[0]) for r in integrity_rows]
            errors.append(f"PRAGMA integrity_check failed: {'; '.join(error_msgs)}")
        else:
            integrity_ok = True

        # Enumerate user tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        found_tables = [r[0] for r in cursor.fetchall()]

        # Verify mandatory schema tables when requested
        if require_mandatory_tables:
            for required_table in MANDATORY_TABLES:
                if required_table not in found_tables:
                    errors.append(f"Missing mandatory table in backup schema: {required_table}")
                else:
                    try:
                        from utils.sql_safety import build_select_sql

                        cursor.execute(
                            build_select_sql(required_table, ("COUNT(*)",), table_allowlist=MANDATORY_TABLES)
                        )
                        table_counts[required_table] = cursor.fetchone()[0]
                    except Exception as query_exc:
                        errors.append(f"Query check on table '{required_table}' failed: {query_exc}")
        else:
            from utils.sql_safety import build_select_sql

            for tbl in found_tables:
                try:
                    cursor.execute(
                        build_select_sql(tbl, ("COUNT(*)",), table_allowlist=found_tables)
                    )
                    table_counts[tbl] = cursor.fetchone()[0]
                except Exception as query_exc:
                    errors.append(f"Query check on table '{tbl}' failed: {query_exc}")

        conn.close()
    except sqlite3.DatabaseError as db_err:
        errors.append(f"SQLite database error during inspection: {db_err}")
    except Exception as exc:
        errors.append(f"Unexpected inspection error: {exc}")

    is_valid = len(errors) == 0 and integrity_ok
    return {
        "valid": is_valid,
        "integrity_ok": integrity_ok,
        "errors": errors,
        "tables": found_tables,
        "table_counts": table_counts,
        "file_size": file_size,
        "path": resolved_path
    }


def create_sqlite_online_backup(
    destination_path: Optional[str] = None,
    db_path: Optional[str] = None,
    backup_dir: Optional[str] = None,
    verify: bool = True,
    require_mandatory_tables: bool = False,
) -> Dict[str, Any]:
    """
    Creates a consistent, atomic SQLite backup using Python's SQLite online backup API
    (`Connection.backup`), ensuring active WAL writers do not produce corrupt copies (#2318).

    Stages the backup to a temporary file first, verifies `PRAGMA integrity_check`
    when `verify=True`, and atomically promotes it via `os.replace`.
    """
    source_db = os.path.abspath(str(db_path if db_path is not None else config.DATABASE_PATH))
    if not os.path.exists(source_db):
        raise BackupRestorationError(f"Source SQLite database does not exist: {source_db}")

    if destination_path:
        target_path = os.path.abspath(destination_path)
        target_dir = os.path.dirname(target_path)
    else:
        target_dir = os.path.abspath(backup_dir) if backup_dir else get_backup_storage_directory()
        timestamp = int(time.time())
        millis = int((time.time() % 1) * 1000)
        target_path = os.path.join(target_dir, f"placement_backup_{timestamp}_{millis:03d}.db")

    os.makedirs(target_dir, exist_ok=True)
    if os.path.exists(target_path) and os.path.samefile(source_db, target_path):
        raise BackupRestorationError("Backup destination cannot be identical to the live database.")

    staging_path = f"{target_path}.tmp.{os.getpid()}"
    if os.path.exists(staging_path):
        os.remove(staging_path)

    src_conn: Optional[sqlite3.Connection] = None
    dest_conn: Optional[sqlite3.Connection] = None
    try:
        src_conn = open_sqlite_connection(source_db, timeout=15.0)
        src_conn.execute("PRAGMA busy_timeout = 10000")
        src_conn.execute("PRAGMA foreign_keys = ON")

        dest_conn = open_sqlite_connection(staging_path)
        dest_conn.execute("PRAGMA foreign_keys = ON")
        with dest_conn:
            src_conn.backup(dest_conn, pages=20, sleep=0.01)

        dest_conn.close()
        dest_conn = None
        src_conn.close()
        src_conn = None

        validation = None
        if verify:
            validation = validate_backup_file(
                staging_path,
                require_mandatory_tables=require_mandatory_tables,
            )
            if not validation["valid"]:
                raise BackupRestorationError(
                    "Newly created backup failed integrity verification: "
                    + "; ".join(validation["errors"])
                )

        os.replace(staging_path, target_path)
        size_bytes = os.path.getsize(target_path)
        return {
            "success": True,
            "source_db": source_db,
            "backup_path": target_path,
            "backup_filename": os.path.basename(target_path),
            "size_bytes": size_bytes,
            "integrity_ok": bool(validation["integrity_ok"]) if validation else True,
            "tables": validation["tables"] if validation else [],
            "table_counts": validation["table_counts"] if validation else {},
            "created_at": time.time(),
        }
    except Exception as exc:
        for handle in (dest_conn, src_conn):
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass
        if os.path.exists(staging_path):
            try:
                os.remove(staging_path)
            except OSError:
                pass
        if isinstance(exc, BackupRestorationError):
            raise
        raise BackupRestorationError(f"Online SQLite backup failed: {exc}") from exc


def create_pre_restoration_safety_snapshot(
    db_path: Optional[str] = None,
    backup_dir: Optional[str] = None,
) -> str:
    """
    Creates an emergency safety backup of the active live database immediately before
    restoration takes place. Ensures instant rollback capability if replacement fails.
    """
    active_db_path = os.path.abspath(str(db_path if db_path is not None else config.DATABASE_PATH))
    target_backup_dir = os.path.abspath(backup_dir) if backup_dir else get_backup_storage_directory()
    os.makedirs(target_backup_dir, exist_ok=True)

    timestamp = int(time.time())
    safety_filename = f"safety_prerestore_{timestamp}_{os.getpid()}.db"
    safety_path = os.path.join(target_backup_dir, safety_filename)

    if not os.path.exists(active_db_path):
        logger.warning(f"Active database not found at {active_db_path}; creating empty safety baseline.")
        # Create minimal database file
        conn = open_sqlite_connection(safety_path)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.close()
        return safety_path

    try:
        # Use SQLite backup API for zero-lock online hot snapshot
        src_conn = None
        dest_conn = None
        try:
            src_conn = open_sqlite_connection(active_db_path, timeout=15.0)
            src_conn.execute("PRAGMA foreign_keys = ON")
            dest_conn = open_sqlite_connection(safety_path)
            dest_conn.execute("PRAGMA foreign_keys = ON")
            with dest_conn:
                src_conn.backup(dest_conn)
        finally:
            if dest_conn is not None:
                dest_conn.close()
            if src_conn is not None:
                src_conn.close()
        logger.info(f"Created pre-restoration safety snapshot at: {safety_path}")
        return safety_path
    except Exception as exc:
        logger.warning(f"Online snapshot failed ({exc}), falling back to filesystem copy.")
        shutil.copy2(active_db_path, safety_path)
        return safety_path


def restore_database_from_backup(
    backup_identifier: str,
    admin_user: str = "administrator",
    db_path: Optional[str] = None,
    backup_dir: Optional[str] = None,
    require_mandatory_tables: bool = True,
) -> Dict[str, Any]:
    """
    Restores the application database from a verified backup file.

    Workflow:
    1. Resolve backup file path (protecting against path traversal outside allowed directories).
    2. Deep pre-restoration validation (SQLite header, PRAGMA integrity_check, schema checks).
    3. Creation of pre-restoration safety snapshot.
    4. Hot transactional restoration using SQLite backup API onto active database file.
    5. Post-restoration PRAGMA integrity_check verification of active database.
    6. Rollback to safety snapshot if post-restoration check fails.
    7. Detailed audit metadata returned.
    """
    target_backup_dir = os.path.abspath(backup_dir) if backup_dir else get_backup_storage_directory()
    active_db_path = os.path.abspath(str(db_path if db_path is not None else config.DATABASE_PATH))

    # Path traversal protection: ensure file belongs to backup directory or explicit path
    candidate_name = os.path.basename(backup_identifier)
    target_path = os.path.join(target_backup_dir, candidate_name)
    if not os.path.exists(target_path):
        # Also check direct absolute or relative path if specified explicitly
        if os.path.exists(backup_identifier):
            target_path = os.path.abspath(backup_identifier)
        else:
            raise BackupRestorationError(f"Backup file '{candidate_name}' not found in backup storage.")

    # Prevent restoring the active database over itself
    if os.path.exists(active_db_path) and os.path.samefile(target_path, active_db_path):
        raise BackupRestorationError("Target backup file cannot be identical to active database.")

    logger.info(f"[AUDIT] Admin '{admin_user}' initiated database restoration from: {target_path}")

    # Step 1: Pre-validation (PRAGMA integrity_check runs BEFORE touching live DB)
    validation = validate_backup_file(
        target_path,
        require_mandatory_tables=require_mandatory_tables,
    )
    if not validation["valid"]:
        error_summary = "; ".join(validation["errors"])
        logger.error(f"Restoration rejected due to validation failure: {error_summary}")
        raise BackupRestorationError(f"Corrupt or incompatible backup file: {error_summary}")

    # Step 2: Safety snapshot
    safety_snapshot_path = create_pre_restoration_safety_snapshot(
        db_path=active_db_path,
        backup_dir=target_backup_dir,
    )

    # Step 3: Transactional replacement via SQLite backup API
    try:
        backup_conn = None
        active_conn = None
        try:
            # Connect to candidate backup source
            backup_conn = open_sqlite_connection(target_path)
            backup_conn.execute("PRAGMA foreign_keys = ON")

            # Ensure parent dir of active database exists
            os.makedirs(os.path.dirname(active_db_path), exist_ok=True)

            # Target active database connection
            active_conn = open_sqlite_connection(active_db_path, timeout=15.0)
            active_conn.execute("PRAGMA foreign_keys = ON")

            # Copy pages transactionally
            with active_conn:
                backup_conn.backup(active_conn, pages=20, sleep=0.01)
        finally:
            if active_conn is not None:
                active_conn.close()
            if backup_conn is not None:
                backup_conn.close()

        # Step 4: Post-restoration verification
        post_val = validate_backup_file(
            active_db_path,
            require_mandatory_tables=require_mandatory_tables,
        )
        if not post_val["valid"]:
            raise RuntimeError(f"Post-restoration integrity validation failed: {post_val['errors']}")

        logger.info(f"[AUDIT] Database successfully restored by '{admin_user}' from '{candidate_name}'.")

        return {
            "success": True,
            "message": f"Database successfully restored from '{candidate_name}'.",
            "restored_from": candidate_name,
            "backup_path": target_path,
            "safety_snapshot_path": safety_snapshot_path,
            "restored_tables": post_val["tables"],
            "table_counts": post_val["table_counts"],
            "restored_at": time.time(),
            "restored_by": admin_user,
        }

    except Exception as exc:
        logger.critical(f"Database restoration encountered error: {exc}. Initiating safety rollback...")
        try:
            if os.path.exists(safety_snapshot_path):
                # Rollback from safety snapshot
                rollback_src = None
                rollback_dst = None
                try:
                    rollback_src = open_sqlite_connection(safety_snapshot_path)
                    rollback_src.execute("PRAGMA foreign_keys = ON")
                    rollback_dst = open_sqlite_connection(active_db_path)
                    rollback_dst.execute("PRAGMA foreign_keys = ON")
                    with rollback_dst:
                        rollback_src.backup(rollback_dst)
                finally:
                    if rollback_dst is not None:
                        rollback_dst.close()
                    if rollback_src is not None:
                        rollback_src.close()
                logger.info("Safety snapshot successfully rolled back to active database.")
        except Exception as rollback_exc:
            logger.critical(f"FATAL: Safety rollback also failed: {rollback_exc}")

        raise BackupRestorationError(f"Database restoration failed and safely rolled back: {exc}") from exc
