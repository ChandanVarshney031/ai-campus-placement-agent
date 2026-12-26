"""Per-user timezone storage, browser sync, day-boundary helpers, and streak migration (#2949).

Provides a single pure-Python + SQLite source of truth for:
- Storing and resolving per-user IANA timezones (defaulting to browser-detected timezone)
- DST-safe local day boundaries for streaks and deadline reminders
- Idempotent migration of existing streak data without losing any active days
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import config as _app_config

from utils.utc_datetime import (
    UTC,
    parse_utc_timestamp,
    reference_date_for_timezone,
    resolve_tzinfo,
    utc_now,
    utc_now_iso,
)

logger = logging.getLogger(__name__)

DEFAULT_TIMEZONE = "UTC"

COMMON_TIMEZONES: List[Dict[str, str]] = [
    {"tz_id": "UTC", "label": "UTC (Coordinated Universal Time)"},
    {"tz_id": "Asia/Kolkata", "label": "India Standard Time (IST) - Asia/Kolkata"},
    {"tz_id": "America/New_York", "label": "Eastern Time (US & Canada) - New York"},
    {"tz_id": "America/Chicago", "label": "Central Time (US & Canada) - Chicago"},
    {"tz_id": "America/Denver", "label": "Mountain Time (US & Canada) - Denver"},
    {"tz_id": "America/Los_Angeles", "label": "Pacific Time (US & Canada) - Los Angeles"},
    {"tz_id": "Europe/London", "label": "United Kingdom (GMT/BST) - London"},
    {"tz_id": "Europe/Berlin", "label": "Central European Time - Berlin"},
    {"tz_id": "Asia/Dubai", "label": "Gulf Standard Time - Dubai"},
    {"tz_id": "Asia/Singapore", "label": "Singapore Time - Singapore"},
    {"tz_id": "Asia/Tokyo", "label": "Japan Standard Time - Tokyo"},
    {"tz_id": "Australia/Sydney", "label": "Australian Eastern Time - Sydney"},
]

_CANONICAL_ALIASES: Dict[str, str] = {
    "asia/calcutta": "Asia/Kolkata",
    "ist": "Asia/Kolkata",
    "etc/utc": "UTC",
    "gmt": "UTC",
    "utc": "UTC",
}


def _open_db(db_path: Optional[str] = None) -> sqlite3.Connection:
    target = str(
        db_path
        or getattr(_app_config, "DATABASE_PATH", None)
        or "data/campus_agent.db"
    )
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    conn = sqlite3.connect(target)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def canonicalize_timezone_name(timezone_id: Optional[str]) -> str:
    """Normalise an IANA timezone string or common alias; raise ValueError if invalid."""
    raw = str(timezone_id or "").strip()
    if not raw:
        raise ValueError("Timezone cannot be empty.")

    aliased = _CANONICAL_ALIASES.get(raw.lower(), raw)
    tz_obj, resolved_name = resolve_tzinfo(aliased)
    # resolve_tzinfo falls back to ("UTC") when ZoneInfo rejects an unknown zone
    if resolved_name == "UTC" and aliased.upper() not in ("UTC", "GMT", "ETC/UTC"):
        raise ValueError(f"Invalid IANA timezone identifier: {timezone_id}")
    if tz_obj is None:
        raise ValueError(f"Invalid IANA timezone identifier: {timezone_id}")
    return resolved_name


def is_valid_timezone_name(timezone_id: Any) -> bool:
    """Return True if ``timezone_id`` is a valid IANA timezone identifier."""
    if not isinstance(timezone_id, str) or not timezone_id.strip():
        return False
    try:
        canonicalize_timezone_name(timezone_id)
        return True
    except ValueError:
        return False


def ensure_user_timezone_schema(conn_or_cursor: Any) -> None:
    """Create/upgrade ``student_timezone_settings`` cleanly and idempotently."""
    cursor = conn_or_cursor.cursor() if hasattr(conn_or_cursor, "cursor") else conn_or_cursor
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS student_timezone_settings (
            user_id TEXT PRIMARY KEY,
            timezone_id TEXT NOT NULL DEFAULT 'UTC',
            auto_detect BOOLEAN NOT NULL DEFAULT 1,
            source TEXT NOT NULL DEFAULT 'browser',
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cols = {row[1] for row in cursor.execute("PRAGMA table_info(student_timezone_settings)").fetchall()}
    if "source" not in cols:
        cursor.execute(
            "ALTER TABLE student_timezone_settings ADD COLUMN source TEXT NOT NULL DEFAULT 'browser'"
        )
    if "last_updated" not in cols:
        cursor.execute(
            "ALTER TABLE student_timezone_settings ADD COLUMN last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
        )
    if hasattr(conn_or_cursor, "commit"):
        conn_or_cursor.commit()


def get_user_timezone_record(
    user_id: Any,
    *,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return stored timezone record for ``user_id`` or ``None`` if unset."""
    uid = str(user_id or "").strip()
    if not uid:
        return None
    conn = _open_db(db_path)
    try:
        ensure_user_timezone_schema(conn)
        row = conn.execute(
            """
            SELECT user_id, timezone_id, auto_detect, source, last_updated
            FROM student_timezone_settings
            WHERE user_id = ?
            """,
            (uid,),
        ).fetchone()
        if not row:
            return None
        return {
            "user_id": row["user_id"],
            "timezone_id": row["timezone_id"],
            "auto_detect": bool(row["auto_detect"]),
            "source": row["source"] or ("browser" if row["auto_detect"] else "manual"),
            "last_updated": row["last_updated"],
        }
    except Exception as exc:
        logger.warning("Could not read timezone record for %s: %s", uid, exc)
        return None
    finally:
        conn.close()


def set_user_timezone(
    user_id: Any,
    timezone_id: str,
    *,
    auto_detect: bool = False,
    source: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist per-user timezone preference and return metadata."""
    uid = str(user_id or "").strip() or "default_student"
    canonical = canonicalize_timezone_name(timezone_id)
    eff_source = source or ("browser" if auto_detect else "manual")
    now_iso = utc_now_iso()

    conn = _open_db(db_path)
    try:
        ensure_user_timezone_schema(conn)
        conn.execute(
            """
            INSERT INTO student_timezone_settings (user_id, timezone_id, auto_detect, source, last_updated)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                timezone_id = excluded.timezone_id,
                auto_detect = excluded.auto_detect,
                source = excluded.source,
                last_updated = excluded.last_updated
            """,
            (uid, canonical, 1 if auto_detect else 0, eff_source, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return get_user_timezone_metadata(uid, db_path=db_path)


def sync_browser_timezone(
    user_id: Any,
    browser_timezone: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist browser-detected timezone as the user's default unless manually overridden."""
    uid = str(user_id or "").strip()
    canonical = canonicalize_timezone_name(browser_timezone)
    if not uid:
        return get_timezone_metadata_for_zone(canonical, auto_detect=True, source="browser")

    existing = get_user_timezone_record(uid, db_path=db_path)
    # Never overwrite an explicit manual choice with browser auto-detection.
    if existing and not existing["auto_detect"] and existing.get("source") == "manual":
        meta = get_user_timezone_metadata(uid, db_path=db_path)
        meta["overridden_manual"] = False
        return meta

    updated = set_user_timezone(
        uid,
        canonical,
        auto_detect=True,
        source="browser",
        db_path=db_path,
    )
    updated["overridden_manual"] = True
    return updated


def get_user_timezone(
    user_id: Any,
    *,
    browser_timezone: Optional[str] = None,
    fallback_timezone: Optional[str] = None,
    db_path: Optional[str] = None,
) -> str:
    """Resolve effective IANA timezone for ``user_id``.

    Priority:
    1. Valid stored timezone in ``student_timezone_settings``
    2. Valid ``browser_timezone`` hint (persisted as browser default when user_id is present)
    3. ``fallback_timezone`` or ``DEFAULT_TIMEZONE`` (``'UTC'``)
    """
    uid = str(user_id or "").strip()
    if uid:
        record = get_user_timezone_record(uid, db_path=db_path)
        if record and is_valid_timezone_name(record["timezone_id"]):
            return canonicalize_timezone_name(record["timezone_id"])

        if browser_timezone and is_valid_timezone_name(browser_timezone):
            synced = sync_browser_timezone(uid, browser_timezone, db_path=db_path)
            return synced["timezone_id"]

    if browser_timezone and is_valid_timezone_name(browser_timezone):
        return canonicalize_timezone_name(browser_timezone)

    if fallback_timezone and is_valid_timezone_name(fallback_timezone):
        return canonicalize_timezone_name(fallback_timezone)

    return DEFAULT_TIMEZONE


def get_timezone_metadata_for_zone(
    timezone_id: str,
    *,
    now_utc: Optional[dt.datetime] = None,
    user_id: Optional[str] = None,
    auto_detect: bool = True,
    source: str = "default",
) -> Dict[str, Any]:
    """Compute offset, DST flag, and current local clock for an IANA timezone."""
    canonical = canonicalize_timezone_name(timezone_id)
    tz_obj, _ = resolve_tzinfo(canonical)
    base_utc = parse_utc_timestamp(now_utc) if now_utc is not None else utc_now()
    if base_utc is None:
        base_utc = utc_now()

    now_local = base_utc.astimezone(tz_obj)
    offset = now_local.utcoffset() or dt.timedelta(0)
    total_seconds = int(offset.total_seconds())
    sign = "+" if total_seconds >= 0 else "-"
    abs_sec = abs(total_seconds)
    hours = abs_sec // 3600
    minutes = (abs_sec % 3600) // 60
    offset_str = f"{sign}{hours:02d}:{minutes:02d}"

    dst_delta = now_local.dst()
    is_dst = bool(dst_delta and dst_delta.total_seconds() != 0)

    return {
        "user_id": user_id or "",
        "timezone_id": canonical,
        "offset": offset_str,
        "offset_minutes": total_seconds // 60,
        "abbreviation": now_local.tzname() or canonical,
        "is_dst": is_dst,
        "auto_detect": auto_detect,
        "source": source,
        "local_date": now_local.date().isoformat(),
        "local_time": now_local.strftime("%H:%M"),
        "current_local_time": now_local.strftime("%Y-%m-%d %H:%M:%S"),
        "available_timezones": COMMON_TIMEZONES,
    }


def get_user_timezone_metadata(
    user_id: Any,
    *,
    now_utc: Optional[dt.datetime] = None,
    browser_timezone: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Return full timezone metadata dict for a user."""
    uid = str(user_id or "").strip()
    record = get_user_timezone_record(uid, db_path=db_path) if uid else None
    tz_id = get_user_timezone(uid, browser_timezone=browser_timezone, db_path=db_path)
    if record is None and uid:
        record = get_user_timezone_record(uid, db_path=db_path)
    return get_timezone_metadata_for_zone(
        tz_id,
        now_utc=now_utc,
        user_id=uid,
        auto_detect=record["auto_detect"] if record else True,
        source=record["source"] if record else ("browser" if browser_timezone else "default"),
    )


def get_user_reference_date(
    user_id: Any,
    *,
    now_utc: Optional[Any] = None,
    timezone_override: Optional[str] = None,
    browser_timezone: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Tuple[dt.date, str]:
    """Resolve the local calendar date for ``user_id`` at ``now_utc``."""
    if timezone_override and is_valid_timezone_name(timezone_override):
        tz_name = canonicalize_timezone_name(timezone_override)
    else:
        tz_name = get_user_timezone(
            user_id,
            browser_timezone=browser_timezone,
            db_path=db_path,
        )
    ref_date = reference_date_for_timezone(now_utc=now_utc, timezone_name=tz_name)
    return ref_date, tz_name


def get_user_local_day_window_utc(
    user_id: Any,
    *,
    target_date: Optional[dt.date] = None,
    now_utc: Optional[dt.datetime] = None,
    timezone_override: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Tuple[dt.datetime, dt.datetime, str]:
    """Return ``(day_start_utc, day_end_utc, timezone_id)`` for one local calendar day.

    Correctly handles DST transitions where local days are 23 or 25 hours long
    by computing the next midnight in the IANA zone with ``fold=0`` and converting
    each wall-clock midnight directly to UTC.
    """
    if timezone_override and is_valid_timezone_name(timezone_override):
        tz_name = canonicalize_timezone_name(timezone_override)
    else:
        tz_name = get_user_timezone(user_id, db_path=db_path)

    tz_obj, _ = resolve_tzinfo(tz_name)
    if target_date is None:
        target_date = reference_date_for_timezone(now_utc=now_utc, timezone_name=tz_name)

    next_date = target_date + dt.timedelta(days=1)
    local_start = dt.datetime(target_date.year, target_date.month, target_date.day, 0, 0, 0, fold=0, tzinfo=tz_obj)
    local_end = dt.datetime(next_date.year, next_date.month, next_date.day, 0, 0, 0, fold=0, tzinfo=tz_obj)
    return local_start.astimezone(UTC), local_end.astimezone(UTC), tz_name


def migrate_existing_streak_data(
    conn_or_cursor: Any = None,
    *,
    default_timezone: str = DEFAULT_TIMEZONE,
    db_path: Optional[str] = None,
) -> Dict[str, int]:
    """Migrate existing streak records to timezone-aware storage without losing days.

    - Ensures ``student_timezone_settings`` and timezone metadata columns exist on
      ``preparation_activity_log`` (``recorded_timezone``, ``timezone_migrated_at``).
    - Preserves all existing ``activity_date`` records intact.
    - Backfills any missing historical streak days when legacy ``student_streaks``
      summary counts exceed rows in ``preparation_activity_log`` (e.g., old
      pre-activity-log accounts) so no streak days or longest_streak values are lost.
    - Is completely idempotent.
    """
    canonical_default = canonicalize_timezone_name(default_timezone)
    owns_conn = False
    if conn_or_cursor is None:
        conn = _open_db(db_path)
        cursor = conn.cursor()
        owns_conn = True
    elif hasattr(conn_or_cursor, "cursor"):
        conn = conn_or_cursor
        cursor = conn.cursor()
    else:
        conn = None
        cursor = conn_or_cursor

    summary = {
        "tagged_activity_rows": 0,
        "backfilled_legacy_days": 0,
        "students_processed": 0,
    }

    try:
        ensure_user_timezone_schema(cursor)

        tables = {
            row[0]
            for row in cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        if "preparation_activity_log" in tables:
            act_cols = {
                row[1]
                for row in cursor.execute("PRAGMA table_info(preparation_activity_log)").fetchall()
            }
            if "recorded_timezone" not in act_cols:
                cursor.execute(
                    "ALTER TABLE preparation_activity_log ADD COLUMN recorded_timezone TEXT DEFAULT 'UTC'"
                )
            if "timezone_migrated_at" not in act_cols:
                cursor.execute(
                    "ALTER TABLE preparation_activity_log ADD COLUMN timezone_migrated_at TEXT"
                )

            now_iso = utc_now_iso()
            cur_upd = cursor.execute(
                """
                UPDATE preparation_activity_log
                SET recorded_timezone = COALESCE(NULLIF(TRIM(recorded_timezone), ''), ?),
                    timezone_migrated_at = ?
                WHERE timezone_migrated_at IS NULL
                """,
                (canonical_default, now_iso),
            )
            summary["tagged_activity_rows"] = max(0, cur_upd.rowcount or 0)

        if "student_streaks" in tables and "preparation_activity_log" in tables:
            streak_rows = cursor.execute(
                """
                SELECT student_id, current_streak, longest_streak, last_activity_date, total_active_days
                FROM student_streaks
                """
            ).fetchall()

            for row in streak_rows:
                sid = row[0]
                cur_streak = int(row[1] or 0)
                longest_streak = int(row[2] or 0)
                last_date_str = row[3]
                total_days = int(row[4] or 0)
                summary["students_processed"] += 1

                if not sid:
                    continue

                existing_dates = {
                    r[0]
                    for r in cursor.execute(
                        "SELECT DISTINCT activity_date FROM preparation_activity_log WHERE student_id = ?",
                        (sid,),
                    ).fetchall()
                    if r[0]
                }

                target_total = max(total_days, cur_streak)
                if len(existing_dates) < target_total and last_date_str:
                    try:
                        end_date = dt.date.fromisoformat(str(last_date_str).strip()[:10])
                    except ValueError:
                        end_date = None

                    if end_date is not None:
                        # Materialize active run ending at last_activity_date first, then remaining days earlier
                        needed = target_total - len(existing_dates)
                        offset = 0
                        # Safety bound of 3650 days (10 years)
                        while needed > 0 and offset < 3650:
                            cand_date = (end_date - dt.timedelta(days=offset)).isoformat()
                            offset += 1
                            if cand_date in existing_dates:
                                continue
                            rec_id = f"mig-{sid[:16]}-{cand_date}".replace(" ", "_")
                            cursor.execute(
                                """
                                INSERT OR IGNORE INTO preparation_activity_log (
                                    id, student_id, activity_date, activity_type, metadata_json,
                                    created_at, recorded_timezone, timezone_migrated_at
                                ) VALUES (?, ?, ?, 'legacy_migrated', ?, CURRENT_TIMESTAMP, ?, ?)
                                """,
                                (
                                    rec_id,
                                    sid,
                                    cand_date,
                                    '{"migrated_from": "legacy_streak_summary"}',
                                    canonical_default,
                                    utc_now_iso(),
                                ),
                            )
                            existing_dates.add(cand_date)
                            needed -= 1
                            summary["backfilled_legacy_days"] += 1

                # Keep longest_streak >= stored longest_streak so no record is downgraded
                if longest_streak > 0:
                    cursor.execute(
                        """
                        UPDATE student_streaks
                        SET longest_streak = MAX(longest_streak, ?),
                            total_active_days = MAX(total_active_days, ?)
                        WHERE student_id = ?
                        """,
                        (longest_streak, len(existing_dates), sid),
                    )

        if owns_conn and conn is not None:
            conn.commit()
    finally:
        if owns_conn and conn is not None:
            conn.close()

    return summary


__all__ = [
    "COMMON_TIMEZONES",
    "DEFAULT_TIMEZONE",
    "canonicalize_timezone_name",
    "ensure_user_timezone_schema",
    "get_timezone_metadata_for_zone",
    "get_user_local_day_window_utc",
    "get_user_reference_date",
    "get_user_timezone",
    "get_user_timezone_metadata",
    "get_user_timezone_record",
    "is_valid_timezone_name",
    "migrate_existing_streak_data",
    "set_user_timezone",
    "sync_browser_timezone",
]
