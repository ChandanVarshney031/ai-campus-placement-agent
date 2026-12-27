import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config import Config
from db.connection import open_sqlite_connection

SESSION_SCOPED_TABLES: Tuple[Dict[str, str], ...] = (
    {
        "table": "weekly_study_blocks",
        "user_col": "user_id",
        "ts_col": "created_at",
    },
    {
        "table": "onboarding_milestones",
        "user_col": "user_id",
        "ts_col": "created_at",
    },
    {
        "table": "mock_interview_scorecards",
        "user_col": "user_id",
        "ts_col": "created_at",
    },
    {
        "table": "company_eligibility_rules",
        "user_col": "user_id",
        "ts_col": "created_at",
    },
)


class SqliteRetentionSweeperError(Exception):
    """Raised when retention sweeper inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _read_page_metrics(conn: sqlite3.Connection, db_file: Path) -> Dict[str, int]:
    page_count = int(conn.execute("PRAGMA page_count;").fetchone()[0])
    page_size = int(conn.execute("PRAGMA page_size;").fetchone()[0])
    freelist_count = int(conn.execute("PRAGMA freelist_count;").fetchone()[0])
    auto_vacuum_mode = int(conn.execute("PRAGMA auto_vacuum;").fetchone()[0])
    disk_bytes = db_file.stat().st_size if db_file.exists() else page_count * page_size

    return {
        "page_count": page_count,
        "page_size_bytes": page_size,
        "freelist_count": freelist_count,
        "auto_vacuum_mode": auto_vacuum_mode,
        "allocated_bytes": page_count * page_size,
        "disk_file_bytes": int(disk_bytes),
    }


def _execute_incremental_or_compact_vacuum(
    conn: sqlite3.Connection,
    max_incremental_pages: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Configures `PRAGMA auto_vacuum = INCREMENTAL` and executes `PRAGMA incremental_vacuum`.
    Note: SQLite only transitions an existing `auto_vacuum = NONE` database into
    `INCREMENTAL` mode after a full `VACUUM` rebuilds the page-map trunk pages;
    once enabled, subsequent sweeps reclaim pages incrementally without full rewrites.
    """
    current_mode = int(conn.execute("PRAGMA auto_vacuum;").fetchone()[0])
    freelist_before = int(conn.execute("PRAGMA freelist_count;").fetchone()[0])

    if current_mode == 2:  # 2 == INCREMENTAL
        if max_incremental_pages is not None and int(max_incremental_pages) > 0:
            pages_int = int(max_incremental_pages)
            conn.execute("PRAGMA incremental_vacuum(" + str(pages_int) + ");")
            strategy = "PRAGMA incremental_vacuum(" + str(pages_int) + ")"
        else:
            conn.execute("PRAGMA incremental_vacuum;")
            strategy = "PRAGMA incremental_vacuum"
        return {
            "strategy": strategy,
            "auto_vacuum_before": current_mode,
            "auto_vacuum_after": int(conn.execute("PRAGMA auto_vacuum;").fetchone()[0]),
            "freelist_before": freelist_before,
        }

    # Transition database to INCREMENTAL mode and compact existing freelist pages
    conn.execute("PRAGMA auto_vacuum = INCREMENTAL;")
    conn.execute("VACUUM;")
    if max_incremental_pages is not None and int(max_incremental_pages) > 0:
        conn.execute("PRAGMA incremental_vacuum(" + str(int(max_incremental_pages)) + ");")
    else:
        conn.execute("PRAGMA incremental_vacuum;")

    return {
        "strategy": "PRAGMA auto_vacuum = INCREMENTAL + VACUUM + incremental_vacuum",
        "auto_vacuum_before": current_mode,
        "auto_vacuum_after": int(conn.execute("PRAGMA auto_vacuum;").fetchone()[0]),
        "freelist_before": freelist_before,
    }


def sweep_expired_guest_sessions(
    db_path: Optional[str | Path] = None,
    ttl_days: int = 90,
    guest_prefix: str = "user-",
    incremental_pages: Optional[int] = None,
    dry_run: bool = False,
    reference_now_utc: Optional[datetime] = None,
    tables: Optional[Sequence[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """
    Purges expired guest-session records (`<guest_prefix>%`) older than `ttl_days`
    across persistent session-scoped tables, runs `PRAGMA optimize`, and executes
    incremental `VACUUM` while reporting before/after disk page metrics.
    """
    try:
        ttl = int(ttl_days)
    except (TypeError, ValueError) as exc:
        raise SqliteRetentionSweeperError("ttl_days must be an integer >= 1.") from exc

    if ttl < 1:
        raise SqliteRetentionSweeperError("ttl_days must be at least 1.")

    clean_prefix = (guest_prefix or "user-").strip()
    if not clean_prefix or "%" in clean_prefix or "_" in clean_prefix:
        raise SqliteRetentionSweeperError(
            "guest_prefix must be a non-empty literal prefix without SQL wildcard characters (`%` or `_`)."
        )

    if incremental_pages is not None:
        try:
            inc_pages = int(incremental_pages)
        except (TypeError, ValueError) as exc:
            raise SqliteRetentionSweeperError("incremental_pages must be a positive integer.") from exc
        if inc_pages < 1:
            raise SqliteRetentionSweeperError("incremental_pages must be at least 1.")
    else:
        inc_pages = None

    target_db = Path(db_path or Config.DATABASE_PATH).resolve()
    now_dt = reference_now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    cutoff_dt = now_dt - timedelta(days=ttl)
    cutoff_iso = cutoff_dt.isoformat()
    like_pattern = f"{clean_prefix}%"

    active_tables = list(tables if tables is not None else SESSION_SCOPED_TABLES)
    if not target_db.exists():
        return {
            "db_path": str(target_db),
            "db_exists": False,
            "mode": "DRY-RUN" if dry_run else "APPLY",
            "dry_run": bool(dry_run),
            "ttl_days": ttl,
            "guest_prefix": clean_prefix,
            "cutoff_utc": cutoff_iso,
            "total_rows_matched": 0,
            "total_rows_purged": 0,
            "reclaimed_pages": 0,
            "reclaimed_bytes": 0,
            "tables": [],
        }

    t_start = time.perf_counter()
    conn = open_sqlite_connection(str(target_db), timeout=10.0)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout = 5000;")
        before_pages = _read_page_metrics(conn, target_db)

        table_summaries: List[Dict[str, Any]] = []
        total_matched = 0
        total_purged = 0

        for spec in active_tables:
            tbl = spec["table"]
            u_col = spec["user_col"]
            ts_col = spec["ts_col"]

            if not _table_exists(conn, tbl):
                table_summaries.append(
                    {
                        "table": tbl,
                        "exists": False,
                        "expired_rows_matched": 0,
                        "rows_purged": 0,
                    }
                )
                continue

            from utils.sql_safety import build_delete_sql, build_select_sql, require_valid_identifier

            valid_tbl = require_valid_identifier(tbl, kind="table")
            valid_u_col = require_valid_identifier(u_col, kind="column")
            valid_ts_col = require_valid_identifier(ts_col, kind="column")
            cond_sql = "WHERE " + valid_u_col + " LIKE ? AND " + valid_ts_col + " < ?"

            count_row = conn.execute(
                build_select_sql(valid_tbl, ("COUNT(*)",), where_sql=cond_sql),
                (like_pattern, cutoff_iso),
            ).fetchone()
            matched_rows = int(count_row[0]) if count_row else 0
            total_matched += matched_rows

            purged_rows = 0
            if not dry_run and matched_rows > 0:
                cur = conn.execute(
                    build_delete_sql(valid_tbl, cond_sql),
                    (like_pattern, cutoff_iso),
                )
                purged_rows = max(0, int(cur.rowcount))
                total_purged += purged_rows

            table_summaries.append(
                {
                    "table": tbl,
                    "exists": True,
                    "expired_rows_matched": matched_rows,
                    "rows_purged": purged_rows,
                }
            )

        vacuum_details: Dict[str, Any] = {
            "strategy": "skipped (dry-run)",
            "optimize_executed": False,
        }

        if not dry_run:
            conn.commit()
            conn.execute("PRAGMA optimize;")
            conn.commit()
            vac_res = _execute_incremental_or_compact_vacuum(
                conn=conn,
                max_incremental_pages=inc_pages,
            )
            conn.commit()
            vacuum_details = {
                **vac_res,
                "optimize_executed": True,
            }

        after_pages = _read_page_metrics(conn, target_db)
    finally:
        conn.close()

    elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 3)
    reclaimed_pages = max(0, before_pages["page_count"] - after_pages["page_count"])
    reclaimed_bytes = reclaimed_pages * after_pages["page_size_bytes"]

    return {
        "db_path": str(target_db),
        "db_exists": True,
        "mode": "DRY-RUN" if dry_run else "APPLY",
        "dry_run": bool(dry_run),
        "ttl_days": ttl,
        "guest_prefix": clean_prefix,
        "cutoff_utc": cutoff_iso,
        "elapsed_ms": elapsed_ms,
        "total_rows_matched": total_matched,
        "total_rows_purged": total_purged,
        "pages_before": before_pages,
        "pages_after": after_pages,
        "reclaimed_pages": reclaimed_pages,
        "reclaimed_bytes": reclaimed_bytes,
        "maintenance": vacuum_details,
        "tables": table_summaries,
    }


def render_retention_sweep_text(report: Dict[str, Any]) -> str:
    lines: List[str] = [
        f"=== SQLite Guest-Session Retention & Vacuum Sweep [{report['mode']}] ===",
        f"Database Path    : {report['db_path']}",
        f"Guest Prefix     : {report['guest_prefix']}* | TTL: {report['ttl_days']} days (Cutoff: {report['cutoff_utc']})",
    ]

    if not report.get("db_exists", False):
        lines.append("Database file does not exist yet; nothing to sweep.")
        return "\n".join(lines)

    pb = report["pages_before"]
    pa = report["pages_after"]
    lines.extend(
        [
            f"Expired Rows     : {report['total_rows_matched']} matched | {report['total_rows_purged']} purged",
            f"Page Count       : {pb['page_count']} -> {pa['page_count']} (Reclaimed: {report['reclaimed_pages']} pages / {report['reclaimed_bytes']} bytes)",
            f"Freelist Pages   : {pb['freelist_count']} -> {pa['freelist_count']} (Page Size: {pa['page_size_bytes']} B)",
            f"Maintenance Step : {report['maintenance']['strategy']}",
            "",
            "Per-Table Breakdown:",
        ]
    )

    for tbl in report["tables"]:
        status = (
            f"{tbl['expired_rows_matched']} expired matched, {tbl['rows_purged']} purged"
            if tbl["exists"]
            else "table not created"
        )
        lines.append(f"  - {tbl['table']}: {status}")

    return "\n".join(lines)
