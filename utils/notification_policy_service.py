"""Per-user Notification Category & Timezone Quiet-Hours Policy Service (#2947).

Provides:
1. Unified per-user category toggles including ``deadlines``, ``streak_reminders``,
   and ``system_messages`` (alongside legacy categories).
2. Student-timezone-aware quiet hours (``quiet_hours_enabled``, ``quiet_start``,
   ``quiet_end``, ``timezone_id`` resolved from per-user timezone settings or explicit config).
3. Documented suppression rules (``defer`` vs ``drop``) during quiet hours:
   - ``deadlines`` (and ``interview_reminders``, ``application_status_updates``,
     ``placement_drive_alerts``, ``weekly_digest``, ``skill_gap_recommendations``):
     default rule is **defer** — message is queued until quiet hours end in the student's timezone.
   - ``streak_reminders``: default rule is **defer** when quiet hours end before midnight
     on the same local calendar day, and **drop** if deferring would cross local midnight
     (when a "practice today" nudge becomes stale).
   - ``system_messages``: default rule is **drop** for routine system notices (unless
     explicitly configured to ``defer``), while ``priority="critical"`` security notices
     bypass quiet hours so urgent account protection is never delayed.
4. Persistent deferred queue (``deferred_notifications``) so deferred messages can
   be dispatched once quiet hours end.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import sqlite3
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

import config as _app_config
from utils.utc_datetime import (
    UTC,
    parse_utc_timestamp,
    resolve_tzinfo,
    utc_now,
    utc_now_iso,
)

logger = logging.getLogger(__name__)

_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")

DEFAULT_QUIET_START = "22:00"
DEFAULT_QUIET_END = "07:00"

COMMON_TIMEZONES: List[Dict[str, str]] = [
    {"tz_id": "UTC", "label": "UTC (Coordinated Universal Time)"},
    {"tz_id": "Asia/Kolkata", "label": "India Standard Time (IST) - Asia/Kolkata"},
    {"tz_id": "America/New_York", "label": "Eastern Time (US & Canada) - New York"},
    {"tz_id": "America/Chicago", "label": "Central Time (US & Canada) - Chicago"},
    {"tz_id": "America/Denver", "label": "Mountain Time (US & Canada) - Denver"},
    {"tz_id": "America/Los_Angeles", "label": "Pacific Time (US & Canada) - Los Angeles"},
    {"tz_id": "Europe/London", "label": "United Kingdom (GMT/BST) - London"},
    {"tz_id": "Europe/Berlin", "label": "Central European Time - Berlin"},
    {"tz_id": "Asia/Singapore", "label": "Singapore Time - Singapore"},
    {"tz_id": "Asia/Tokyo", "label": "Japan Standard Time - Tokyo"},
]

# Canonical category aliases across channels/services -> canonical preference category key
CATEGORY_ALIASES: Dict[str, str] = {
    "deadline": "deadlines",
    "deadlines": "deadlines",
    "deadline_reminder": "deadlines",
    "deadline_reminders": "deadlines",
    "application_deadline": "deadlines",
    "streak": "streak_reminders",
    "streak_reminder": "streak_reminders",
    "streak_reminders": "streak_reminders",
    "daily_streak": "streak_reminders",
    "system": "system_messages",
    "system_alert": "system_messages",
    "system_message": "system_messages",
    "system_messages": "system_messages",
    "interview_reminder": "interview_reminders",
    "interview_reminders": "interview_reminders",
    "application_status": "application_status_updates",
    "application_status_updates": "application_status_updates",
    "placement_drive_alerts": "placement_drive_alerts",
    "weekly_digest": "weekly_digest",
    "skill_gap_recommendations": "skill_gap_recommendations",
}

VALID_QUIET_ACTIONS = frozenset({"defer", "drop"})

# Documented default behavior when a notification is suppressed by quiet hours
DOCUMENTED_QUIET_RULES: Dict[str, Dict[str, Any]] = {
    "deadlines": {
        "default_action": "defer",
        "drop_across_midnight": False,
        "allow_critical_bypass": True,
        "description": "Deferred until quiet hours end in the student's timezone so deadline alerts are not missed.",
    },
    "streak_reminders": {
        "default_action": "defer",
        "drop_across_midnight": True,
        "allow_critical_bypass": False,
        "description": "Deferred until quiet hours end if still the same local calendar day; dropped if quiet hours cross local midnight.",
    },
    "system_messages": {
        "default_action": "drop",
        "drop_across_midnight": True,
        "allow_critical_bypass": True,
        "description": "Routine system messages are dropped during quiet hours; security/critical alerts bypass quiet hours.",
    },
}


def _open_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    target = str(
        db_path
        or getattr(_app_config, "DATABASE_PATH", None)
        or os.path.join("data", "campus_agent.db")
    )
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    conn = sqlite3.connect(target, timeout=5.0)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_notification_policy_tables(conn)
    return conn


def ensure_notification_policy_tables(conn_or_cursor: Any) -> None:
    """Create per-user quiet-hour settings, category toggles, and deferred queue tables."""
    cursor = conn_or_cursor.cursor() if hasattr(conn_or_cursor, "cursor") else conn_or_cursor
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS user_notification_quiet_hours (
            user_id TEXT PRIMARY KEY,
            quiet_hours_enabled INTEGER NOT NULL DEFAULT 0,
            quiet_start TEXT NOT NULL DEFAULT '22:00',
            quiet_end TEXT NOT NULL DEFAULT '07:00',
            timezone_id TEXT NOT NULL DEFAULT '',
            deadlines_quiet_action TEXT NOT NULL DEFAULT 'defer',
            streak_quiet_action TEXT NOT NULL DEFAULT 'defer',
            system_quiet_action TEXT NOT NULL DEFAULT 'drop',
            updated_at TEXT NOT NULL
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS student_notification_preferences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            category TEXT NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT 1,
            email_enabled BOOLEAN NOT NULL DEFAULT 1,
            in_app_enabled BOOLEAN NOT NULL DEFAULT 1,
            frequency TEXT NOT NULL DEFAULT 'realtime',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, category)
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS deferred_notifications (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            category TEXT NOT NULL,
            channel TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            timezone_id TEXT NOT NULL,
            suppressed_at_utc TEXT NOT NULL,
            deliver_after_utc TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            dispatched_at_utc TEXT
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_def_notif_user_due "
        "ON deferred_notifications (user_id, status, deliver_after_utc)"
    )
    if hasattr(conn_or_cursor, "commit"):
        conn_or_cursor.commit()


def normalize_notification_category(category: Optional[str]) -> str:
    """Resolve channel-specific category names to a canonical category key."""
    raw = str(category or "").strip().lower()
    if not raw:
        return "system_messages"
    return CATEGORY_ALIASES.get(raw, raw)


def validate_hhmm(value: Any, field_name: str = "time") -> str:
    """Validate 24-hour ``HH:MM`` string."""
    text = str(value or "").strip()
    if not _HHMM_RE.match(text):
        raise ValueError(f"{field_name} must be in HH:MM 24-hour format.")
    return text


def _resolve_student_timezone(
    user_id: str,
    *,
    timezone_override: Optional[str] = None,
    stored_timezone_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> str:
    for candidate in (timezone_override, stored_timezone_id):
        if candidate and str(candidate).strip():
            clean = str(candidate).strip()
            _, resolved = resolve_tzinfo(clean)
            if resolved != "UTC" or clean.upper() in ("UTC", "GMT", "ETC/UTC"):
                return resolved

    try:
        conn = _open_conn(db_path)
        try:
            tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='student_timezone_settings'"
            ).fetchone()
            if tbl:
                row = conn.execute(
                    "SELECT timezone_id FROM student_timezone_settings WHERE user_id = ?",
                    (str(user_id),),
                ).fetchone()
                if row and row["timezone_id"]:
                    clean = str(row["timezone_id"]).strip()
                    _, resolved = resolve_tzinfo(clean)
                    if resolved != "UTC" or clean.upper() in ("UTC", "GMT", "ETC/UTC"):
                        return resolved
        finally:
            conn.close()
    except Exception:
        pass
    return "UTC"


def get_quiet_hours_settings(
    user_id: Any,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieve per-user quiet hours configuration and resolved timezone."""
    uid = str(user_id or "").strip()
    conn = _open_conn(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM user_notification_quiet_hours WHERE user_id = ?",
            (uid,),
        ).fetchone()
        if not row:
            tz_id = _resolve_student_timezone(uid, db_path=db_path)
            return {
                "user_id": uid,
                "quiet_hours_enabled": False,
                "quiet_start": DEFAULT_QUIET_START,
                "quiet_end": DEFAULT_QUIET_END,
                "timezone_id": tz_id,
                "deadlines_quiet_action": "defer",
                "streak_quiet_action": "defer",
                "system_quiet_action": "drop",
                "documented_rules": DOCUMENTED_QUIET_RULES,
                "updated_at": None,
            }

        tz_id = _resolve_student_timezone(
            uid,
            stored_timezone_id=row["timezone_id"],
            db_path=db_path,
        )
        return {
            "user_id": uid,
            "quiet_hours_enabled": bool(row["quiet_hours_enabled"]),
            "quiet_start": row["quiet_start"] or DEFAULT_QUIET_START,
            "quiet_end": row["quiet_end"] or DEFAULT_QUIET_END,
            "timezone_id": tz_id,
            "deadlines_quiet_action": row["deadlines_quiet_action"] or "defer",
            "streak_quiet_action": row["streak_quiet_action"] or "defer",
            "system_quiet_action": row["system_quiet_action"] or "drop",
            "documented_rules": DOCUMENTED_QUIET_RULES,
            "updated_at": row["updated_at"],
        }
    finally:
        conn.close()


def update_quiet_hours_settings(
    user_id: Any,
    *,
    quiet_hours_enabled: Optional[bool] = None,
    quiet_start: Optional[str] = None,
    quiet_end: Optional[str] = None,
    timezone_id: Optional[str] = None,
    deadlines_quiet_action: Optional[str] = None,
    streak_quiet_action: Optional[str] = None,
    system_quiet_action: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist per-user quiet hours and quiet-hour suppression action settings."""
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("user_id is required.")

    current = get_quiet_hours_settings(uid, db_path=db_path)
    enabled = current["quiet_hours_enabled"] if quiet_hours_enabled is None else bool(quiet_hours_enabled)
    q_start = current["quiet_start"] if quiet_start is None else validate_hhmm(quiet_start, "quiet_start")
    q_end = current["quiet_end"] if quiet_end is None else validate_hhmm(quiet_end, "quiet_end")

    if timezone_id is not None:
        tz_clean = str(timezone_id).strip()
        if tz_clean:
            _, resolved_tz = resolve_tzinfo(tz_clean)
            if resolved_tz == "UTC" and tz_clean.upper() not in ("UTC", "GMT", "ETC/UTC"):
                raise ValueError(f"Invalid IANA timezone identifier: {timezone_id}")
            tz_store = resolved_tz
        else:
            tz_store = ""
    else:
        tz_store = current["timezone_id"]

    def _pick_action(val: Optional[str], prev: str) -> str:
        if val is None:
            return prev
        cleaned = str(val).strip().lower()
        if cleaned not in VALID_QUIET_ACTIONS:
            raise ValueError(f"Quiet action must be 'defer' or 'drop', got '{val}'.")
        return cleaned

    d_action = _pick_action(deadlines_quiet_action, current["deadlines_quiet_action"])
    s_action = _pick_action(streak_quiet_action, current["streak_quiet_action"])
    sys_action = _pick_action(system_quiet_action, current["system_quiet_action"])
    now_iso = utc_now_iso()

    conn = _open_conn(db_path)
    try:
        conn.execute(
            """
            INSERT INTO user_notification_quiet_hours (
                user_id, quiet_hours_enabled, quiet_start, quiet_end, timezone_id,
                deadlines_quiet_action, streak_quiet_action, system_quiet_action, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                quiet_hours_enabled = excluded.quiet_hours_enabled,
                quiet_start = excluded.quiet_start,
                quiet_end = excluded.quiet_end,
                timezone_id = excluded.timezone_id,
                deadlines_quiet_action = excluded.deadlines_quiet_action,
                streak_quiet_action = excluded.streak_quiet_action,
                system_quiet_action = excluded.system_quiet_action,
                updated_at = excluded.updated_at
            """,
            (uid, 1 if enabled else 0, q_start, q_end, tz_store, d_action, s_action, sys_action, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return get_quiet_hours_settings(uid, db_path=db_path)


def is_time_in_quiet_window(
    local_time: dt.time,
    quiet_start: str,
    quiet_end: str,
) -> bool:
    """Evaluate ``[quiet_start, quiet_end)`` on a local 24-hour clock (start inclusive, end exclusive)."""
    sh, sm = (int(x) for x in validate_hhmm(quiet_start, "quiet_start").split(":"))
    eh, em = (int(x) for x in validate_hhmm(quiet_end, "quiet_end").split(":"))
    start_t = dt.time(sh, sm)
    end_t = dt.time(eh, em)
    cmp_t = dt.time(local_time.hour, local_time.minute)

    if start_t == end_t:
        return False
    if start_t < end_t:
        return start_t <= cmp_t < end_t
    return cmp_t >= start_t or cmp_t < end_t


def compute_quiet_window_end_utc(
    now_utc: dt.datetime,
    quiet_start: str,
    quiet_end: str,
    timezone_id: str,
) -> Tuple[dt.datetime, bool]:
    """Compute the next UTC instant when the active quiet window ends in ``timezone_id``.

    Returns ``(deliver_after_utc, crosses_local_midnight)``.
    """
    base_utc = parse_utc_timestamp(now_utc) or utc_now()
    tz_obj, _ = resolve_tzinfo(timezone_id)
    local_now = base_utc.astimezone(tz_obj)
    eh, em = (int(x) for x in validate_hhmm(quiet_end, "quiet_end").split(":"))
    sh, sm = (int(x) for x in validate_hhmm(quiet_start, "quiet_start").split(":"))

    end_date = local_now.date()
    start_t = dt.time(sh, sm)
    end_t = dt.time(eh, em)
    if start_t > end_t and local_now.time() >= start_t:
        end_date = end_date + dt.timedelta(days=1)

    local_end = dt.datetime(end_date.year, end_date.month, end_date.day, eh, em, 0, fold=0, tzinfo=tz_obj)
    if local_end <= local_now:
        end_date = end_date + dt.timedelta(days=1)
        local_end = dt.datetime(end_date.year, end_date.month, end_date.day, eh, em, 0, fold=0, tzinfo=tz_obj)

    crosses_midnight = local_end.date() > local_now.date()
    return local_end.astimezone(UTC), crosses_midnight


def set_category_preference(
    user_id: Any,
    category: str,
    *,
    enabled: bool = True,
    email_enabled: bool = True,
    in_app_enabled: bool = True,
    sms_enabled: Optional[bool] = None,
    frequency: str = "realtime",
    db_path: Optional[str] = None,
) -> None:
    """Persist one notification category preference for ``user_id``."""
    uid = str(user_id or "").strip()
    canonical = normalize_notification_category(category)
    now_iso = utc_now_iso()
    conn = _open_conn(db_path)
    try:
        conn.execute(
            """
            INSERT INTO student_notification_preferences
                (user_id, category, enabled, email_enabled, in_app_enabled, frequency, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, category) DO UPDATE SET
                enabled = excluded.enabled,
                email_enabled = excluded.email_enabled,
                in_app_enabled = excluded.in_app_enabled,
                frequency = excluded.frequency,
                updated_at = excluded.updated_at
            """,
            (
                uid,
                canonical,
                1 if enabled else 0,
                1 if email_enabled else 0,
                1 if in_app_enabled else 0,
                frequency or "realtime",
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def is_category_channel_enabled(
    user_id: Any,
    category: str,
    channel: str = "email",
    *,
    db_path: Optional[str] = None,
) -> bool:
    """Return True if ``category`` and ``channel`` are enabled for ``user_id``."""
    uid = str(user_id or "").strip()
    canonical = normalize_notification_category(category)

    conn = _open_conn(db_path)
    try:
        row = conn.execute(
            """
            SELECT enabled, email_enabled, in_app_enabled
            FROM student_notification_preferences
            WHERE user_id = ? AND category = ?
            """,
            (uid, canonical),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        # Respect legacy weekly_digest default_enabled=False when uncustomized
        if canonical == "weekly_digest":
            return False
        if canonical == "skill_gap_recommendations" and channel == "email":
            return False
        return True

    if not bool(row["enabled"]):
        return False
    if channel == "email":
        return bool(row["email_enabled"])
    if channel == "in_app":
        return bool(row["in_app_enabled"])
    return True


def evaluate_notification_delivery(
    user_id: Any,
    category: str,
    channel: str = "email",
    *,
    priority: str = "normal",
    now_dt: Optional[dt.datetime] = None,
    timezone_override: Optional[str] = None,
    defer_payload: Optional[Dict[str, Any]] = None,
    queue_on_defer: bool = True,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Evaluate category toggle + student-timezone quiet hours for an outgoing message.

    Returns a dictionary:
    - ``allowed`` (bool): True when message may be delivered immediately.
    - ``action`` (str): ``'send'``, ``'disabled'``, ``'deferred'``, or ``'dropped'``.
    - ``reason`` (str): short machine-readable explanation.
    - ``category`` (str): normalized category key.
    - ``timezone_id`` (str): student's IANA timezone used for evaluation.
    - ``deliver_after_utc`` (Optional[str]): ISO UTC instant if deferred.
    - ``deferred_id`` (Optional[str]): queued record ID if queued.
    """
    uid = str(user_id or "").strip()
    canonical = normalize_notification_category(category)

    if not is_category_channel_enabled(uid, canonical, channel=channel, db_path=db_path):
        return {
            "allowed": False,
            "action": "disabled",
            "reason": f"category_{canonical}_disabled",
            "category": canonical,
            "timezone_id": _resolve_student_timezone(uid, timezone_override=timezone_override, db_path=db_path),
            "deliver_after_utc": None,
            "deferred_id": None,
        }

    qh = get_quiet_hours_settings(uid, db_path=db_path)
    tz_id = _resolve_student_timezone(
        uid,
        timezone_override=timezone_override,
        stored_timezone_id=qh.get("timezone_id"),
        db_path=db_path,
    )
    if not qh["quiet_hours_enabled"]:
        return {
            "allowed": True,
            "action": "send",
            "reason": "quiet_hours_disabled",
            "category": canonical,
            "timezone_id": tz_id,
            "deliver_after_utc": None,
            "deferred_id": None,
        }

    rule = DOCUMENTED_QUIET_RULES.get(
        canonical,
        {"default_action": "defer", "drop_across_midnight": False, "allow_critical_bypass": True},
    )
    if str(priority or "normal").strip().lower() == "critical" and rule.get("allow_critical_bypass"):
        return {
            "allowed": True,
            "action": "send",
            "reason": "critical_priority_bypass",
            "category": canonical,
            "timezone_id": tz_id,
            "deliver_after_utc": None,
            "deferred_id": None,
        }

    ref_utc = parse_utc_timestamp(now_dt) if now_dt is not None else utc_now()
    if ref_utc is None:
        ref_utc = utc_now()
    tz_obj, _ = resolve_tzinfo(tz_id)
    local_dt = ref_utc.astimezone(tz_obj)

    if not is_time_in_quiet_window(local_dt.time(), qh["quiet_start"], qh["quiet_end"]):
        return {
            "allowed": True,
            "action": "send",
            "reason": "outside_quiet_hours",
            "category": canonical,
            "timezone_id": tz_id,
            "deliver_after_utc": None,
            "deferred_id": None,
        }

    # Within quiet hours -> resolve documented action ('defer' or 'drop')
    if canonical == "deadlines":
        configured_action = qh.get("deadlines_quiet_action", "defer")
    elif canonical == "streak_reminders":
        configured_action = qh.get("streak_quiet_action", "defer")
    elif canonical == "system_messages":
        configured_action = qh.get("system_quiet_action", "drop")
    else:
        configured_action = str(rule.get("default_action", "defer"))

    deliver_after_utc, crosses_midnight = compute_quiet_window_end_utc(
        ref_utc, qh["quiet_start"], qh["quiet_end"], tz_id
    )

    if configured_action == "drop" or (
        rule.get("drop_across_midnight") and crosses_midnight and configured_action != "force_defer"
    ):
        reason = "quiet_hours_dropped_stale_after_midnight" if crosses_midnight and rule.get("drop_across_midnight") else "quiet_hours_dropped"
        return {
            "allowed": False,
            "action": "dropped",
            "reason": reason,
            "category": canonical,
            "timezone_id": tz_id,
            "deliver_after_utc": None,
            "deferred_id": None,
        }

    deferred_id = None
    deliver_after_iso = deliver_after_utc.isoformat()
    if queue_on_defer:
        deferred_id = f"def_{uuid.uuid4().hex[:12]}"
        conn = _open_conn(db_path)
        try:
            conn.execute(
                """
                INSERT INTO deferred_notifications (
                    id, user_id, category, channel, payload_json,
                    timezone_id, suppressed_at_utc, deliver_after_utc, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    deferred_id,
                    uid,
                    canonical,
                    channel,
                    json.dumps(defer_payload or {}),
                    tz_id,
                    ref_utc.isoformat(),
                    deliver_after_iso,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    return {
        "allowed": False,
        "action": "deferred",
        "reason": "quiet_hours_deferred",
        "category": canonical,
        "timezone_id": tz_id,
        "deliver_after_utc": deliver_after_iso,
        "deferred_id": deferred_id,
    }


def list_deferred_notifications(
    user_id: Any,
    *,
    status: str = "pending",
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List deferred notifications queued during quiet hours for ``user_id``."""
    uid = str(user_id or "").strip()
    conn = _open_conn(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, user_id, category, channel, payload_json, timezone_id,
                   suppressed_at_utc, deliver_after_utc, status, dispatched_at_utc
            FROM deferred_notifications
            WHERE user_id = ? AND status = ?
            ORDER BY deliver_after_utc ASC
            """,
            (uid, status),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try:
                item["payload"] = json.loads(item.get("payload_json") or "{}")
            except Exception:
                item["payload"] = {}
            out.append(item)
        return out
    finally:
        conn.close()


def flush_deferred_notifications(
    dispatch_fn: Callable[[Dict[str, Any]], bool],
    *,
    now_dt: Optional[dt.datetime] = None,
    user_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, int]:
    """Deliver any due deferred notifications after quiet hours have ended."""
    ref_utc = parse_utc_timestamp(now_dt) if now_dt is not None else utc_now()
    if ref_utc is None:
        ref_utc = utc_now()
    ref_iso = ref_utc.isoformat()

    conn = _open_conn(db_path)
    sent = 0
    dropped = 0
    skipped = 0
    try:
        if user_id is not None:
            rows = conn.execute(
                """
                SELECT * FROM deferred_notifications
                WHERE user_id = ? AND status = 'pending' AND deliver_after_utc <= ?
                ORDER BY deliver_after_utc ASC
                """,
                (str(user_id).strip(), ref_iso),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM deferred_notifications
                WHERE status = 'pending' AND deliver_after_utc <= ?
                ORDER BY deliver_after_utc ASC
                """,
                (ref_iso,),
            ).fetchall()

        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item.get("payload_json") or "{}")
            except Exception:
                item["payload"] = {}

            if not is_category_channel_enabled(item["user_id"], item["category"], channel=item["channel"], db_path=db_path):
                conn.execute(
                    "UPDATE deferred_notifications SET status = 'dropped', dispatched_at_utc = ? WHERE id = ?",
                    (ref_iso, item["id"]),
                )
                dropped += 1
                continue

            try:
                ok = bool(dispatch_fn(item))
            except Exception:
                ok = False

            if ok:
                conn.execute(
                    "UPDATE deferred_notifications SET status = 'sent', dispatched_at_utc = ? WHERE id = ?",
                    (ref_iso, item["id"]),
                )
                sent += 1
            else:
                skipped += 1
        conn.commit()
    finally:
        conn.close()

    return {"sent": sent, "dropped": dropped, "skipped": skipped}


__all__ = [
    "CATEGORY_ALIASES",
    "COMMON_TIMEZONES",
    "DEFAULT_QUIET_END",
    "DEFAULT_QUIET_START",
    "DOCUMENTED_QUIET_RULES",
    "VALID_QUIET_ACTIONS",
    "compute_quiet_window_end_utc",
    "ensure_notification_policy_tables",
    "evaluate_notification_delivery",
    "flush_deferred_notifications",
    "get_quiet_hours_settings",
    "is_category_channel_enabled",
    "is_time_in_quiet_window",
    "list_deferred_notifications",
    "normalize_notification_category",
    "set_category_preference",
    "update_quiet_hours_settings",
    "validate_hhmm",
]
