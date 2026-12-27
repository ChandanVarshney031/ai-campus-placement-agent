"""
Service for urgent announcement banners with scheduling, admin audit logging,
and per-user dismissal tracking (#924).
"""

import html
import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from utils.database import get_db_connection
from db.connection import open_sqlite_connection

logger = logging.getLogger(__name__)

MAX_TEXT_LENGTH = 500
MAX_LABEL_LENGTH = 100
MAX_URL_LENGTH = 500
MAX_TARGET_ITEMS = 25
MAX_BRANCH_NAME_LENGTH = 100
MIN_TARGET_YEAR = 2000
MAX_TARGET_YEAR = 2100
ALLOWED_SEVERITIES = {"info", "warning"}


def init_announcements_schema(
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    """Ensures database tables and indexes for announcements exist."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    try:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS announcements (
                id TEXT PRIMARY KEY,
                text TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'info',
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                link_url TEXT,
                link_label TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                target_grad_years TEXT,
                target_branches TEXT,
                created_by TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("PRAGMA table_info(announcements)")
        existing_cols = {row[1] for row in cursor.fetchall()}
        if "target_grad_years" not in existing_cols:
            cursor.execute("ALTER TABLE announcements ADD COLUMN target_grad_years TEXT")
        if "target_branches" not in existing_cols:
            cursor.execute("ALTER TABLE announcements ADD COLUMN target_branches TEXT")
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_announcements_window ON "
            "announcements (is_active, start_time, end_time)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_announcements_created ON "
            "announcements (created_at DESC)"
        )

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS announcement_dismissals (
                id TEXT PRIMARY KEY,
                announcement_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                dismissed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(announcement_id, user_id),
                FOREIGN KEY (announcement_id) REFERENCES announcements(id)
                    ON DELETE CASCADE
            )
        """)
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_announcement_dismissals_user ON "
            "announcement_dismissals (user_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS "
            "idx_announcement_dismissals_announcement ON "
            "announcement_dismissals (announcement_id)"
        )

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS announcement_audit_logs (
                id TEXT PRIMARY KEY,
                announcement_id TEXT NOT NULL,
                admin_id TEXT NOT NULL,
                action TEXT NOT NULL,
                details TEXT,
                ip_address TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_announcement_audit_ann ON "
            "announcement_audit_logs (announcement_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_announcement_audit_admin ON "
            "announcement_audit_logs (admin_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_announcement_audit_created ON "
            "announcement_audit_logs (created_at DESC)"
        )
        cursor.execute("PRAGMA table_info(announcements)")
        ann_cols = {row[1] for row in cursor.fetchall()}
        from utils.sql_safety import build_alter_add_column_sql

        for col_name, col_def in (
            ("archived_at", "TEXT"),
            ("archived_season", "TEXT"),
            ("rollover_id", "TEXT"),
        ):
            if col_name not in ann_cols:
                cursor.execute(
                    build_alter_add_column_sql(
                        "announcements",
                        col_name,
                        col_def,
                        table_allowlist={"announcements"},
                        column_allowlist={"archived_at", "archived_season", "rollover_id"},
                    )
                )
        conn.commit()
    except Exception as exc:
        logger.error(f"Error initializing announcements schema: {exc}")
    finally:
        if close_after:
            conn.close()


def parse_datetime(val: Union[str, datetime]) -> datetime:
    """Parses datetime strings into a timezone-aware UTC datetime."""
    if isinstance(val, datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=timezone.utc)
        return val.astimezone(timezone.utc)

    if not val or not str(val).strip():
        raise ValueError("Datetime string cannot be empty.")

    clean = str(val).strip()
    if clean.endswith("Z"):
        clean = clean[:-1] + "+00:00"
    if " " in clean and "T" not in clean:
        clean = clean.replace(" ", "T")

    try:
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(clean, fmt)
                return dt.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
        raise ValueError(f"Invalid datetime format: {val}")


def format_datetime_utc(dt: datetime) -> str:
    """Formats a UTC datetime into an ISO-8601 string for DB comparison."""
    utc_dt = dt.astimezone(timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_filter_sequence(raw: Any) -> List[str]:
    """Coerces None, JSON array strings, comma-separated strings, or iterables into trimmed tokens."""
    if raw is None:
        return []
    if isinstance(raw, (int, float)):
        return [str(int(raw))]
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            except (json.JSONDecodeError, TypeError):
                pass
        return [part.strip() for part in stripped.split(",") if part.strip()]
    if isinstance(raw, (list, tuple, set)):
        tokens: List[str] = []
        for item in raw:
            if item is None:
                continue
            item_str = str(item).strip()
            if item_str:
                tokens.append(item_str)
        return tokens
    raise ValueError("Invalid audience filter format.")


def parse_target_grad_years(raw: Any) -> List[int]:
    """Validates and normalizes optional graduation year filters into sorted unique ints."""
    tokens = _parse_filter_sequence(raw)
    years: List[int] = []
    seen: Set[int] = set()
    for token in tokens:
        try:
            year_val = int(token)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Invalid graduation year '{token}'. Expected a four-digit year."
            ) from exc
        if year_val < MIN_TARGET_YEAR or year_val > MAX_TARGET_YEAR:
            raise ValueError(
                f"Graduation year '{year_val}' must be between {MIN_TARGET_YEAR} and {MAX_TARGET_YEAR}."
            )
        if year_val not in seen:
            seen.add(year_val)
            years.append(year_val)
    if len(years) > MAX_TARGET_ITEMS:
        raise ValueError(f"Cannot target more than {MAX_TARGET_ITEMS} graduation years.")
    return sorted(years)


def parse_target_branches(raw: Any) -> List[str]:
    """Validates and normalizes optional branch/department filters into unique display labels."""
    tokens = _parse_filter_sequence(raw)
    branches: List[str] = []
    seen_lower: Set[str] = set()
    for token in tokens:
        cleaned = html.unescape(token).strip()
        if not cleaned:
            continue
        if "<" in cleaned or ">" in cleaned:
            raise ValueError("Branch filter cannot contain HTML angle brackets.")
        if len(cleaned) > MAX_BRANCH_NAME_LENGTH:
            raise ValueError(
                f"Branch filter exceeds maximum length of {MAX_BRANCH_NAME_LENGTH} characters."
            )
        key = cleaned.lower()
        if key not in seen_lower:
            seen_lower.add(key)
            branches.append(cleaned)
    if len(branches) > MAX_TARGET_ITEMS:
        raise ValueError(f"Cannot target more than {MAX_TARGET_ITEMS} branches.")
    return branches


def _canonicalize_branch_tokens(raw_branch: Optional[str]) -> Set[str]:
    """Returns lowercase comparison tokens for a branch/department name using vocabulary normalization."""
    cleaned = html.unescape(str(raw_branch or "")).strip()
    if not cleaned:
        return set()
    tokens = {cleaned.lower()}
    try:
        from utils.vocabulary_service import normalize_branch

        res = normalize_branch(cleaned)
        if res.get("matched"):
            canonical = str(res.get("canonical") or "").strip().lower()
            code = str(res.get("code") or "").strip().lower()
            if canonical:
                tokens.add(canonical)
            if code:
                tokens.add(code)
    except Exception:
        pass
    return tokens


def _deserialize_json_list(raw: Any) -> List[Any]:
    """Parses stored JSON array column safely, returning [] when null or empty."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, list):
                return parsed
        except (json.JSONDecodeError, TypeError):
            pass
    return []


def _enrich_announcement_dict(row_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Attaches parsed audience filter lists and targeting metadata to an announcement row."""
    raw_years = _deserialize_json_list(row_dict.get("target_grad_years"))
    grad_years: List[int] = []
    for yr in raw_years:
        try:
            grad_years.append(int(yr))
        except (TypeError, ValueError):
            continue
    grad_years = sorted(set(grad_years))

    raw_branches = _deserialize_json_list(row_dict.get("target_branches"))
    branches = [str(b).strip() for b in raw_branches if str(b).strip()]

    is_targeted = bool(grad_years or branches)
    summary_parts: List[str] = []
    if grad_years:
        summary_parts.append("Batch " + ", ".join(str(y) for y in grad_years))
    if branches:
        summary_parts.append(", ".join(branches))

    enriched = dict(row_dict)
    enriched["target_grad_years"] = grad_years
    enriched["target_branches"] = branches
    enriched["is_targeted"] = is_targeted
    enriched["target_summary"] = " | ".join(summary_parts) if summary_parts else "All Users"
    return enriched


def validate_and_sanitize_announcement_data(
    text: str,
    severity: str = "info",
    start_time: Union[str, datetime] = None,
    end_time: Union[str, datetime] = None,
    link_url: Optional[str] = None,
    link_label: Optional[str] = None,
    is_active: bool = True,
    target_grad_years: Any = None,
    target_branches: Any = None,
) -> Dict[str, Any]:
    """
    Validates, limits length, and escapes announcement inputs for security.
    Returns cleaned dictionary ready for database operations.
    """
    if not text or not str(text).strip():
        raise ValueError("Announcement text is required and cannot be empty.")

    raw_text = str(text).strip()
    if len(raw_text) > MAX_TEXT_LENGTH:
        raise ValueError(
            f"Announcement text exceeds maximum length of "
            f"{MAX_TEXT_LENGTH} characters."
        )

    sanitized_text = html.escape(raw_text)

    clean_severity = (str(severity).strip().lower() if severity else "info")
    if clean_severity not in ALLOWED_SEVERITIES:
        valid_sev = ", ".join(ALLOWED_SEVERITIES)
        raise ValueError(
            f"Invalid severity '{severity}'. "
            f"Allowed severities are: {valid_sev}."
        )

    if not start_time:
        raise ValueError("start_time is required.")
    if not end_time:
        raise ValueError("end_time is required.")

    start_dt = parse_datetime(start_time)
    end_dt = parse_datetime(end_time)

    if start_dt >= end_dt:
        raise ValueError("start_time must be strictly before end_time.")

    sanitized_url = None
    if link_url and str(link_url).strip():
        raw_url = str(link_url).strip()
        if len(raw_url) > MAX_URL_LENGTH:
            raise ValueError(
                f"Link URL exceeds maximum length of {MAX_URL_LENGTH} "
                f"characters."
            )
        is_safe_proto = (
            raw_url.startswith("http://")
            or raw_url.startswith("https://")
            or raw_url.startswith("/")
        )
        if not is_safe_proto:
            raise ValueError(
                "Invalid link URL. Must start with http://, https://, or /."
            )
        sanitized_url = html.escape(raw_url)

    sanitized_label = None
    if link_label and str(link_label).strip():
        raw_label = str(link_label).strip()
        if len(raw_label) > MAX_LABEL_LENGTH:
            raise ValueError(
                f"Link label exceeds maximum length of {MAX_LABEL_LENGTH} "
                f"characters."
            )
        sanitized_label = html.escape(raw_label)

    parsed_grad_years = parse_target_grad_years(target_grad_years)
    parsed_branches = parse_target_branches(target_branches)

    return {
        "text": sanitized_text,
        "severity": clean_severity,
        "start_time": format_datetime_utc(start_dt),
        "end_time": format_datetime_utc(end_dt),
        "link_url": sanitized_url,
        "link_label": sanitized_label,
        "is_active": 1 if is_active else 0,
        "target_grad_years": parsed_grad_years,
        "target_branches": parsed_branches,
        "target_grad_years_json": json.dumps(parsed_grad_years) if parsed_grad_years else None,
        "target_branches_json": json.dumps(parsed_branches) if parsed_branches else None,
    }


def record_announcement_audit_log(
    announcement_id: str,
    admin_id: str,
    action: str,
    details: Optional[Union[Dict[str, Any], str]] = None,
    ip_address: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    """Appends an immutable audit log entry for announcement management."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    init_announcements_schema(conn)

    log_id = str(uuid.uuid4())
    if isinstance(details, (dict, list)):
        details_str = json.dumps(details)
    else:
        details_str = details or ""

    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO announcement_audit_logs (
                id, announcement_id, admin_id, action, details,
                ip_address, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (
                log_id,
                announcement_id,
                admin_id or "admin",
                action,
                details_str,
                ip_address,
            ),
        )
        conn.commit()

        try:
            from utils.admin_user_service import record_admin_user_audit_log
            record_admin_user_audit_log(
                admin_id=admin_id or "admin",
                action=f"announcement_{action}",
                target_user_id=announcement_id,
                details=details,
                ip_address=ip_address,
                conn=conn,
            )
        except Exception:
            pass
    except Exception as exc:
        logger.error(f"Failed to record announcement audit log: {exc}")
    finally:
        if close_after:
            conn.close()


def create_announcement(
    admin_id: str,
    text: str,
    severity: str = "info",
    start_time: Union[str, datetime] = None,
    end_time: Union[str, datetime] = None,
    link_url: Optional[str] = None,
    link_label: Optional[str] = None,
    is_active: bool = True,
    target_grad_years: Any = None,
    target_branches: Any = None,
    ip_address: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Creates a new scheduled announcement and records audit trail."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    init_announcements_schema(conn)

    cleaned = validate_and_sanitize_announcement_data(
        text=text,
        severity=severity,
        start_time=start_time,
        end_time=end_time,
        link_url=link_url,
        link_label=link_label,
        is_active=is_active,
        target_grad_years=target_grad_years,
        target_branches=target_branches,
    )

    announcement_id = f"ann_{uuid.uuid4().hex[:12]}"

    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO announcements (
                id, text, severity, start_time, end_time, link_url,
                link_label, is_active, target_grad_years, target_branches,
                created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP,
                      CURRENT_TIMESTAMP)
            """,
            (
                announcement_id,
                cleaned["text"],
                cleaned["severity"],
                cleaned["start_time"],
                cleaned["end_time"],
                cleaned["link_url"],
                cleaned["link_label"],
                cleaned["is_active"],
                cleaned["target_grad_years_json"],
                cleaned["target_branches_json"],
                admin_id or "admin",
            ),
        )
        conn.commit()

        record_announcement_audit_log(
            announcement_id=announcement_id,
            admin_id=admin_id,
            action="create",
            details={
                "text": cleaned["text"],
                "severity": cleaned["severity"],
                "start_time": cleaned["start_time"],
                "end_time": cleaned["end_time"],
                "link_url": cleaned["link_url"],
                "link_label": cleaned["link_label"],
                "is_active": cleaned["is_active"],
                "target_grad_years": cleaned["target_grad_years"],
                "target_branches": cleaned["target_branches"],
            },
            ip_address=ip_address,
            conn=conn,
        )

        return get_announcement(announcement_id, conn=conn)
    finally:
        if close_after:
            conn.close()


def update_announcement(
    admin_id: str,
    announcement_id: str,
    text: Optional[str] = None,
    severity: Optional[str] = None,
    start_time: Optional[Union[str, datetime]] = None,
    end_time: Optional[Union[str, datetime]] = None,
    link_url: Optional[str] = None,
    link_label: Optional[str] = None,
    is_active: Optional[bool] = None,
    target_grad_years: Any = None,
    target_branches: Any = None,
    ip_address: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Updates an existing announcement and logs the change."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    init_announcements_schema(conn)

    try:
        existing = get_announcement(announcement_id, conn=conn)
        if not existing:
            return None

        new_text = text if text is not None else existing["text"]
        new_severity = severity if severity is not None else existing[
            "severity"
        ]
        new_start = start_time if start_time is not None else existing[
            "start_time"
        ]
        new_end = end_time if end_time is not None else existing["end_time"]
        new_url = link_url if link_url is not None else existing["link_url"]
        new_label = link_label if link_label is not None else existing[
            "link_label"
        ]
        if is_active is not None:
            new_active = is_active
        else:
            new_active = bool(existing["is_active"])
        new_grad_years = (
            target_grad_years
            if target_grad_years is not None
            else existing.get("target_grad_years")
        )
        new_branches = (
            target_branches
            if target_branches is not None
            else existing.get("target_branches")
        )

        cleaned = validate_and_sanitize_announcement_data(
            text=new_text,
            severity=new_severity,
            start_time=new_start,
            end_time=new_end,
            link_url=new_url,
            link_label=new_label,
            is_active=new_active,
            target_grad_years=new_grad_years,
            target_branches=new_branches,
        )

        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE announcements
            SET text = ?, severity = ?, start_time = ?, end_time = ?,
                link_url = ?, link_label = ?, is_active = ?,
                target_grad_years = ?, target_branches = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                cleaned["text"],
                cleaned["severity"],
                cleaned["start_time"],
                cleaned["end_time"],
                cleaned["link_url"],
                cleaned["link_label"],
                cleaned["is_active"],
                cleaned["target_grad_years_json"],
                cleaned["target_branches_json"],
                announcement_id,
            ),
        )
        conn.commit()

        record_announcement_audit_log(
            announcement_id=announcement_id,
            admin_id=admin_id,
            action="update",
            details={
                "previous": existing,
                "updated": cleaned,
            },
            ip_address=ip_address,
            conn=conn,
        )

        return get_announcement(announcement_id, conn=conn)
    finally:
        if close_after:
            conn.close()


def delete_announcement(
    admin_id: str,
    announcement_id: str,
    ip_address: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> bool:
    """Deletes an announcement and associated dismissals; records audit."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    init_announcements_schema(conn)

    try:
        existing = get_announcement(announcement_id, conn=conn)
        if not existing:
            return False

        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM announcement_dismissals WHERE announcement_id = ?",
            (announcement_id,),
        )
        cursor.execute(
            "DELETE FROM announcements WHERE id = ?",
            (announcement_id,),
        )
        conn.commit()

        record_announcement_audit_log(
            announcement_id=announcement_id,
            admin_id=admin_id,
            action="delete",
            details={"deleted_announcement": existing},
            ip_address=ip_address,
            conn=conn,
        )
        return True
    finally:
        if close_after:
            conn.close()


def get_announcement(
    announcement_id: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieves a single announcement by ID."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    init_announcements_schema(conn)

    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM announcements WHERE id = ?",
            (announcement_id,),
        )
        row = cursor.fetchone()
        return _enrich_announcement_dict(dict(row)) if row else None
    finally:
        if close_after:
            conn.close()


def list_all_announcements(
    include_inactive: bool = True,
    conn: Optional[sqlite3.Connection] = None,
    include_archived: bool = False,
) -> List[Dict[str, Any]]:
    """Lists announcements for admin management."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    init_announcements_schema(conn)

    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        archive_cond = "" if include_archived else "archived_at IS NULL"
        if include_inactive:
            where = ("WHERE " + archive_cond) if archive_cond else ""
            cursor.execute(
                " ".join(["SELECT * FROM announcements", where, "ORDER BY created_at DESC"])
            )
        else:
            extra = (" AND " + archive_cond) if archive_cond else ""
            cursor.execute(
                "SELECT * FROM announcements WHERE is_active = 1" + extra + " ORDER BY created_at DESC"
            )
        rows = cursor.fetchall()
        return [_enrich_announcement_dict(dict(r)) for r in rows]
    finally:
        if close_after:
            conn.close()


def _table_exists(cursor: sqlite3.Cursor, table_name: str) -> bool:
    """Checks whether a SQLite table exists on the active connection."""
    cursor.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    )
    return cursor.fetchone() is not None


def _get_external_batch_db_connection(primary_conn: sqlite3.Connection) -> Optional[sqlite3.Connection]:
    """Opens BatchAnalyticsService DB if it exists and is a separate SQLite file."""
    try:
        from utils import batch_analytics_service

        batch_db_path = getattr(batch_analytics_service, "DB_PATH", None)
        if not batch_db_path or not os.path.exists(batch_db_path):
            return None
        primary_cursor = primary_conn.cursor()
        primary_cursor.execute("PRAGMA database_list")
        primary_files = {
            os.path.abspath(row[2])
            for row in primary_cursor.fetchall()
            if len(row) >= 3 and row[2]
        }
        if os.path.abspath(batch_db_path) in primary_files:
            return None
        ext_conn = open_sqlite_connection(batch_db_path)
        ext_conn.execute("PRAGMA foreign_keys = ON")
        ext_conn.row_factory = sqlite3.Row
        return ext_conn
    except Exception:
        return None


def _merge_profile_field(
    cohort_map: Dict[str, Dict[str, Any]],
    uid: Optional[str],
    grad_year: Any,
    branch: Optional[str],
) -> None:
    """Merges non-empty cohort fields for a student ID into cohort_map."""
    if not uid:
        return
    key = str(uid).strip()
    if not key:
        return
    entry = cohort_map.setdefault(key, {"grad_year": None, "branch": None})
    if entry["grad_year"] is None and grad_year is not None and str(grad_year).strip() != "":
        try:
            entry["grad_year"] = int(grad_year)
        except (TypeError, ValueError):
            pass
    if not entry["branch"] and branch is not None and str(branch).strip():
        entry["branch"] = str(branch).strip()


def _collect_cohort_universe(
    conn: sqlite3.Connection,
    include_external_batch_db: bool = True,
) -> Tuple[Dict[str, Dict[str, Any]], Set[str]]:
    """
    Collects student cohort attributes from `student_batch_profiles` and `student_profiles`,
    plus non-admin `users` IDs when available for untargeted reach estimation.
    """
    cohort_map: Dict[str, Dict[str, Any]] = {}
    all_users: Set[str] = set()
    cursor = conn.cursor()

    if _table_exists(cursor, "student_batch_profiles"):
        cursor.execute(
            "SELECT user_id, graduation_year, department FROM student_batch_profiles"
        )
        for row in cursor.fetchall():
            _merge_profile_field(cohort_map, row[0], row[1], row[2])

    if include_external_batch_db:
        ext_conn = _get_external_batch_db_connection(conn)
        if ext_conn is not None:
            try:
                ext_cursor = ext_conn.cursor()
                if _table_exists(ext_cursor, "student_batch_profiles"):
                    ext_cursor.execute(
                        "SELECT user_id, graduation_year, department FROM student_batch_profiles"
                    )
                    for row in ext_cursor.fetchall():
                        _merge_profile_field(cohort_map, row[0], row[1], row[2])
            finally:
                ext_conn.close()

    if _table_exists(cursor, "student_profiles"):
        cursor.execute(
            "SELECT student_id, grad_year, department FROM student_profiles"
        )
        for row in cursor.fetchall():
            _merge_profile_field(cohort_map, row[0], row[1], row[2])

    all_users.update(cohort_map.keys())

    if _table_exists(cursor, "users"):
        cursor.execute("PRAGMA table_info(users)")
        user_cols = {row[1] for row in cursor.fetchall()}
        if "id" in user_cols:
            select_cols = ["id"]
            has_role = "role" in user_cols
            has_is_admin = "is_admin" in user_cols
            if has_role:
                select_cols.append("role")
            if has_is_admin:
                select_cols.append("is_admin")
            from utils.sql_safety import build_select_sql

            cursor.execute(build_select_sql("users", select_cols, table_allowlist={"users"}))
            for row in cursor.fetchall():
                idx = 1
                role_val = ""
                is_admin_val = 0
                if has_role:
                    role_val = str(row[idx] or "").strip().lower()
                    idx += 1
                if has_is_admin:
                    is_admin_val = int(row[idx] or 0)
                if role_val == "admin" or is_admin_val == 1:
                    continue
                if row[0] is not None and str(row[0]).strip():
                    all_users.add(str(row[0]).strip())

    return cohort_map, all_users


def _get_user_cohort(
    user_id: Optional[str],
    conn: sqlite3.Connection,
    include_external_batch_db: bool = True,
) -> Dict[str, Any]:
    """Resolves a single user's graduation year and branch from batch/student profiles."""
    if not user_id:
        return {"grad_year": None, "branch": None}
    uid = str(user_id).strip()
    if not uid:
        return {"grad_year": None, "branch": None}

    cohort: Dict[str, Any] = {"grad_year": None, "branch": None}
    temp_map: Dict[str, Dict[str, Any]] = {}
    cursor = conn.cursor()

    if _table_exists(cursor, "student_batch_profiles"):
        cursor.execute(
            "SELECT user_id, graduation_year, department "
            "FROM student_batch_profiles WHERE user_id = ?",
            (uid,),
        )
        row = cursor.fetchone()
        if row:
            _merge_profile_field(temp_map, row[0], row[1], row[2])

    if include_external_batch_db and (
        uid not in temp_map
        or temp_map[uid]["grad_year"] is None
        or not temp_map[uid]["branch"]
    ):
        ext_conn = _get_external_batch_db_connection(conn)
        if ext_conn is not None:
            try:
                ext_cursor = ext_conn.cursor()
                if _table_exists(ext_cursor, "student_batch_profiles"):
                    ext_cursor.execute(
                        "SELECT user_id, graduation_year, department "
                        "FROM student_batch_profiles WHERE user_id = ?",
                        (uid,),
                    )
                    row = ext_cursor.fetchone()
                    if row:
                        _merge_profile_field(temp_map, row[0], row[1], row[2])
            finally:
                ext_conn.close()

    if _table_exists(cursor, "student_profiles") and (
        uid not in temp_map
        or temp_map[uid]["grad_year"] is None
        or not temp_map[uid]["branch"]
    ):
        cursor.execute(
            "SELECT student_id, grad_year, department "
            "FROM student_profiles WHERE student_id = ?",
            (uid,),
        )
        row = cursor.fetchone()
        if row:
            _merge_profile_field(temp_map, row[0], row[1], row[2])

    return temp_map.get(uid, cohort)


def matches_announcement_audience(
    announcement: Dict[str, Any],
    user_grad_year: Optional[int] = None,
    user_branch: Optional[str] = None,
    target_branch_tokens_cache: Optional[Set[str]] = None,
) -> bool:
    """
    Returns True if a user with the given cohort attributes should see the announcement.
    Untargeted announcements (no grad year and no branch filters) always return True.
    """
    target_years = announcement.get("target_grad_years") or []
    target_branches = announcement.get("target_branches") or []

    if not target_years and not target_branches:
        return True

    if target_years:
        if user_grad_year is None:
            return False
        try:
            normalized_year = int(user_grad_year)
        except (TypeError, ValueError):
            return False
        if normalized_year not in target_years:
            return False

    if target_branches:
        user_tokens = _canonicalize_branch_tokens(user_branch)
        if not user_tokens:
            return False
        allowed_tokens = target_branch_tokens_cache
        if allowed_tokens is None:
            allowed_tokens = set()
            for branch in target_branches:
                allowed_tokens.update(_canonicalize_branch_tokens(branch))
        if not (user_tokens & allowed_tokens):
            return False

    return True


def estimate_announcement_audience(
    target_grad_years: Any = None,
    target_branches: Any = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Estimates how many existing users/students will see an announcement with the
    provided optional cohort filters, without mutating any state.
    """
    parsed_years = parse_target_grad_years(target_grad_years)
    parsed_branches = parse_target_branches(target_branches)
    is_targeted = bool(parsed_years or parsed_branches)

    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    try:
        cohort_map, all_users = _collect_cohort_universe(
            conn,
            include_external_batch_db=close_after,
        )
        if not is_targeted:
            estimated_count = len(all_users)
        else:
            allowed_branch_tokens: Set[str] = set()
            for branch in parsed_branches:
                allowed_branch_tokens.update(_canonicalize_branch_tokens(branch))
            filter_spec = {
                "target_grad_years": parsed_years,
                "target_branches": parsed_branches,
            }
            estimated_count = sum(
                1
                for profile in cohort_map.values()
                if matches_announcement_audience(
                    filter_spec,
                    user_grad_year=profile.get("grad_year"),
                    user_branch=profile.get("branch"),
                    target_branch_tokens_cache=allowed_branch_tokens,
                )
            )

        return {
            "estimated_count": estimated_count,
            "total_profiles": len(cohort_map),
            "total_users": len(all_users),
            "is_targeted": is_targeted,
            "target_grad_years": parsed_years,
            "target_branches": parsed_branches,
        }
    finally:
        if close_after:
            conn.close()


def get_available_audience_filters(
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, List[Any]]:
    """Returns sorted unique graduation years and branches present in batch/student profiles."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    try:
        cohort_map, _ = _collect_cohort_universe(
            conn,
            include_external_batch_db=close_after,
        )
        years = sorted(
            {
                int(p["grad_year"])
                for p in cohort_map.values()
                if p.get("grad_year") is not None
            },
            reverse=True,
        )
        branches_by_lower: Dict[str, str] = {}
        for profile in cohort_map.values():
            branch = (profile.get("branch") or "").strip()
            if branch and branch.lower() not in branches_by_lower:
                branches_by_lower[branch.lower()] = branch
        branches = sorted(branches_by_lower.values(), key=lambda s: s.lower())
        return {"grad_years": years, "branches": branches}
    finally:
        if close_after:
            conn.close()


def get_active_announcements(
    user_id: Optional[str] = None,
    session_dismissed_ids: Optional[List[str]] = None,
    now_dt: Optional[Union[str, datetime]] = None,
    conn: Optional[sqlite3.Connection] = None,
    user_grad_year: Optional[int] = None,
    user_branch: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Retrieves active announcements within time window not dismissed by user
    and matching the user's cohort when audience filters are set.
    """
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    init_announcements_schema(conn)

    if now_dt:
        current_dt = parse_datetime(now_dt)
    else:
        current_dt = datetime.now(timezone.utc)
    current_str = format_datetime_utc(current_dt)

    excluded_ids = set(session_dismissed_ids or [])

    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        if user_id:
            cursor.execute(
                "SELECT announcement_id FROM announcement_dismissals "
                "WHERE user_id = ?",
                (str(user_id),),
            )
            for row in cursor.fetchall():
                excluded_ids.add(row["announcement_id"])

        cursor.execute(
            """
            SELECT * FROM announcements
            WHERE is_active = 1
              AND archived_at IS NULL
              AND start_time <= ?
              AND end_time >= ?
            ORDER BY CASE WHEN severity = 'warning' THEN 1 ELSE 2 END ASC,
                     start_time ASC,
                     created_at DESC
            """,
            (current_str, current_str),
        )
        rows = cursor.fetchall()

        user_cohort_loaded = user_grad_year is not None or user_branch is not None
        resolved_grad_year = user_grad_year
        resolved_branch = user_branch

        results = []
        for r in rows:
            ann_dict = _enrich_announcement_dict(dict(r))
            if ann_dict["id"] in excluded_ids:
                continue
            if ann_dict["is_targeted"]:
                if not user_cohort_loaded and user_id:
                    looked_up = _get_user_cohort(
                        user_id,
                        conn,
                        include_external_batch_db=close_after,
                    )
                    resolved_grad_year = (
                        resolved_grad_year
                        if resolved_grad_year is not None
                        else looked_up.get("grad_year")
                    )
                    resolved_branch = (
                        resolved_branch
                        if resolved_branch is not None
                        else looked_up.get("branch")
                    )
                    user_cohort_loaded = True
                if not matches_announcement_audience(
                    ann_dict,
                    user_grad_year=resolved_grad_year,
                    user_branch=resolved_branch,
                ):
                    continue
            results.append(ann_dict)

        return results
    finally:
        if close_after:
            conn.close()


def dismiss_announcement(
    announcement_id: str,
    user_id: Optional[str] = None,
    session: Optional[Any] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> bool:
    """Records announcement dismissal for user and/or Flask session."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    init_announcements_schema(conn)

    if session is not None and isinstance(session, dict):
        dismissed = session.get("dismissed_announcements", [])
        if announcement_id not in dismissed:
            dismissed.append(announcement_id)
            session["dismissed_announcements"] = dismissed

    if user_id:
        try:
            dismissal_id = str(uuid.uuid4())
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR IGNORE INTO announcement_dismissals (
                    id, announcement_id, user_id, dismissed_at
                ) VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (dismissal_id, announcement_id, str(user_id)),
            )
            conn.commit()
        except Exception as exc:
            logger.error(
                f"Failed to record announcement dismissal in DB: {exc}"
            )
        finally:
            if close_after:
                conn.close()
    else:
        if close_after:
            conn.close()

    return True


def get_announcement_audit_logs(
    limit: int = 50,
    announcement_id: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Retrieves announcement audit logs ordered by creation time."""
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    init_announcements_schema(conn)

    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        limit_val = max(1, min(limit, 500))
        if announcement_id:
            cursor.execute(
                """
                SELECT * FROM announcement_audit_logs
                WHERE announcement_id = ?
                ORDER BY created_at DESC, rowid DESC LIMIT ?
                """,
                (announcement_id, limit_val),
            )
        else:
            cursor.execute(
                """
                SELECT * FROM announcement_audit_logs
                ORDER BY created_at DESC, rowid DESC LIMIT ?
                """,
                (limit_val,),
            )
        rows = cursor.fetchall()
        return [dict(r) for r in rows]
    finally:
        if close_after:
            conn.close()


def get_active_announcements_for_request() -> List[Dict[str, Any]]:
    """Retrieves active announcements for current HTTP request context."""
    from flask import session as flask_session

    user_obj = flask_session.get("user") or {}
    u_id = flask_session.get("user_id") or user_obj.get("id")
    session_dismissals = flask_session.get("dismissed_announcements", [])

    return get_active_announcements(
        user_id=str(u_id) if u_id else None,
        session_dismissed_ids=session_dismissals,
    )
