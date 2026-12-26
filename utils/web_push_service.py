"""
Opt-In Web Push Notifications Service (#1135)
=============================================
Manages VAPID configuration from environment variables, minimal per-device push
endpoint storage (no IP/User-Agent/PII), quiet hours & user preference checks,
privacy-safe reminder push dispatch, automatic cleanup of invalid/gone
subscriptions, and device/account unsubscribe.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import time as _time_mod
import uuid
from datetime import datetime, time, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from utils.database import get_db_connection

logger = logging.getLogger(__name__)

MAX_ENDPOINT_LENGTH = 1000
MAX_KEY_LENGTH = 512
MAX_DEVICES_PER_USER = 20
DEFAULT_QUIET_START = "22:00"
DEFAULT_QUIET_END = "07:00"
GONE_STATUS_CODES = frozenset({404, 410})
PERMANENT_FAILURE_STATUS_CODES = frozenset({400, 401, 403, 404, 410})
TEMPORARY_FAILURE_STATUS_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})
DEFAULT_MAX_TEMP_RETRIES = 2
MAX_TEMP_RETRIES_LIMIT = 5
DEFAULT_RETRY_BACKOFF_SECONDS = 0.05

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class PushDeliveryError(Exception):
    """Represents a push delivery failure with optional HTTP status code."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


def get_vapid_config() -> Dict[str, Any]:
    """Reads VAPID keys and contact subject strictly from environment variables."""
    public_key = (os.environ.get("VAPID_PUBLIC_KEY") or "").strip()
    private_key = (os.environ.get("VAPID_PRIVATE_KEY") or "").strip()
    subject = (
        os.environ.get("VAPID_CLAIMS_SUB")
        or os.environ.get("VAPID_SUBJECT")
        or "mailto:notifications@placement-agent.local"
    ).strip()
    configured = bool(public_key and private_key)
    return {
        "configured": configured,
        "public_key": public_key,
        "private_key": private_key,
        "subject": subject,
    }


def ensure_web_push_tables(conn: sqlite3.Connection) -> None:
    """Creates web push subscription, preference, and dispatch tracking tables."""
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS web_push_subscriptions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            endpoint TEXT NOT NULL UNIQUE,
            p256dh TEXT,
            auth TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_push_subs_user ON web_push_subscriptions(user_id)"
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS user_push_preferences (
            user_id TEXT PRIMARY KEY,
            push_enabled INTEGER NOT NULL DEFAULT 0,
            quiet_hours_enabled INTEGER NOT NULL DEFAULT 0,
            quiet_start TEXT DEFAULT '22:00',
            quiet_end TEXT DEFAULT '07:00',
            timezone_offset_minutes INTEGER DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS web_push_dispatch_log (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            reminder_id TEXT NOT NULL,
            dispatched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, reminder_id)
        )
        """
    )
    conn.commit()


def _validate_endpoint_url(raw_endpoint: Any) -> str:
    endpoint = str(raw_endpoint or "").strip()
    if not endpoint:
        raise ValueError("Push subscription endpoint is required.")
    if len(endpoint) > MAX_ENDPOINT_LENGTH:
        raise ValueError(f"Push endpoint exceeds {MAX_ENDPOINT_LENGTH} characters.")
    if any(ch.isspace() for ch in endpoint):
        raise ValueError("Push endpoint must not contain whitespace.")

    parsed = urlparse(endpoint)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https" and host:
        return endpoint
    if scheme == "http" and host in ("localhost", "127.0.0.1"):
        return endpoint
    raise ValueError("Push subscription endpoint must use https:// with a valid host.")


def _validate_hhmm(raw_value: Any, label: str, default: str) -> str:
    text = str(raw_value or "").strip()
    if not text:
        return default
    if not _TIME_RE.match(text):
        raise ValueError(f"{label} must be in 24-hour HH:MM format.")
    return text


def get_push_preferences(
    user_id: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Returns push opt-in and quiet-hours configuration for `user_id`."""
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("user_id is required.")

    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    try:
        ensure_web_push_tables(conn)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM user_push_preferences WHERE user_id = ?",
            (uid,),
        )
        row = cursor.fetchone()
        if not row:
            return {
                "user_id": uid,
                "push_enabled": False,
                "quiet_hours_enabled": False,
                "quiet_start": DEFAULT_QUIET_START,
                "quiet_end": DEFAULT_QUIET_END,
                "timezone_offset_minutes": 0,
                "updated_at": None,
            }
        return {
            "user_id": uid,
            "push_enabled": bool(row["push_enabled"]),
            "quiet_hours_enabled": bool(row["quiet_hours_enabled"]),
            "quiet_start": row["quiet_start"] or DEFAULT_QUIET_START,
            "quiet_end": row["quiet_end"] or DEFAULT_QUIET_END,
            "timezone_offset_minutes": int(row["timezone_offset_minutes"] or 0),
            "updated_at": row["updated_at"],
        }
    finally:
        if close_after:
            conn.close()


def update_push_preferences(
    user_id: str,
    *,
    push_enabled: Optional[bool] = None,
    quiet_hours_enabled: Optional[bool] = None,
    quiet_start: Optional[str] = None,
    quiet_end: Optional[str] = None,
    timezone_offset_minutes: Optional[int] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Updates opt-in and quiet-hours settings for `user_id`."""
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("user_id is required.")

    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    try:
        ensure_web_push_tables(conn)
        current = get_push_preferences(uid, conn=conn)
        new_push_enabled = current["push_enabled"] if push_enabled is None else bool(push_enabled)
        new_quiet_enabled = (
            current["quiet_hours_enabled"]
            if quiet_hours_enabled is None
            else bool(quiet_hours_enabled)
        )
        new_quiet_start = (
            current["quiet_start"]
            if quiet_start is None
            else _validate_hhmm(quiet_start, "quiet_start", DEFAULT_QUIET_START)
        )
        new_quiet_end = (
            current["quiet_end"]
            if quiet_end is None
            else _validate_hhmm(quiet_end, "quiet_end", DEFAULT_QUIET_END)
        )
        tz_offset = current["timezone_offset_minutes"]
        if timezone_offset_minutes is not None:
            try:
                tz_offset = max(-720, min(840, int(timezone_offset_minutes)))
            except (TypeError, ValueError) as exc:
                raise ValueError("timezone_offset_minutes must be an integer.") from exc

        now_iso = datetime.now(timezone.utc).isoformat()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO user_push_preferences (
                user_id, push_enabled, quiet_hours_enabled,
                quiet_start, quiet_end, timezone_offset_minutes, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                push_enabled = excluded.push_enabled,
                quiet_hours_enabled = excluded.quiet_hours_enabled,
                quiet_start = excluded.quiet_start,
                quiet_end = excluded.quiet_end,
                timezone_offset_minutes = excluded.timezone_offset_minutes,
                updated_at = excluded.updated_at
            """,
            (
                uid,
                1 if new_push_enabled else 0,
                1 if new_quiet_enabled else 0,
                new_quiet_start,
                new_quiet_end,
                tz_offset,
                now_iso,
            ),
        )
        conn.commit()
        return get_push_preferences(uid, conn=conn)
    finally:
        if close_after:
            conn.close()


def register_push_subscription(
    user_id: str,
    subscription: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Opts `user_id` into browser push notifications and stores only the device's
    subscription endpoint (and optional WebPush encryption keys if supplied).
    """
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("user_id is required.")
    if not isinstance(subscription, dict):
        raise ValueError("Subscription payload must be an object.")

    endpoint = _validate_endpoint_url(subscription.get("endpoint"))
    keys = subscription.get("keys") if isinstance(subscription.get("keys"), dict) else {}
    p256dh = str(keys.get("p256dh") or "").strip()[:MAX_KEY_LENGTH] or None
    auth = str(keys.get("auth") or "").strip()[:MAX_KEY_LENGTH] or None

    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    try:
        ensure_web_push_tables(conn)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM web_push_subscriptions WHERE user_id = ? AND endpoint != ?",
            (uid, endpoint),
        )
        row = cursor.fetchone()
        existing_other_count = int(row[0]) if row else 0
        if existing_other_count >= MAX_DEVICES_PER_USER:
            raise ValueError(
                f"Maximum of {MAX_DEVICES_PER_USER} push devices reached per account."
            )

        now_iso = datetime.now(timezone.utc).isoformat()
        sub_id = f"psub_{uuid.uuid4().hex[:12]}"
        cursor.execute(
            """
            INSERT INTO web_push_subscriptions (id, user_id, endpoint, p256dh, auth, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(endpoint) DO UPDATE SET
                user_id = excluded.user_id,
                p256dh = excluded.p256dh,
                auth = excluded.auth,
                updated_at = excluded.updated_at
            """,
            (sub_id, uid, endpoint, p256dh, auth, now_iso, now_iso),
        )
        conn.commit()
        prefs = update_push_preferences(uid, push_enabled=True, conn=conn)
        return {
            "success": True,
            "endpoint": endpoint,
            "preferences": prefs,
        }
    finally:
        if close_after:
            conn.close()


def unsubscribe_push_device(
    user_id: str,
    endpoint: Optional[str] = None,
    disable_all: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Removes a specific device endpoint or all device endpoints for `user_id`.
    Automatically disables push opt-in when `disable_all` is True or no devices remain.
    """
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("user_id is required.")

    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    try:
        ensure_web_push_tables(conn)
        cursor = conn.cursor()
        if disable_all or not (endpoint and str(endpoint).strip()):
            cursor.execute("DELETE FROM web_push_subscriptions WHERE user_id = ?", (uid,))
            removed = cursor.rowcount
        else:
            cursor.execute(
                "DELETE FROM web_push_subscriptions WHERE user_id = ? AND endpoint = ?",
                (uid, str(endpoint).strip()),
            )
            removed = cursor.rowcount
        conn.commit()

        cursor.execute(
            "SELECT COUNT(*) FROM web_push_subscriptions WHERE user_id = ?",
            (uid,),
        )
        remaining = int(cursor.fetchone()[0])
        if disable_all or remaining == 0:
            prefs = update_push_preferences(uid, push_enabled=False, conn=conn)
        else:
            prefs = get_push_preferences(uid, conn=conn)

        return {
            "success": True,
            "removed_count": removed,
            "remaining_devices": remaining,
            "preferences": prefs,
        }
    finally:
        if close_after:
            conn.close()


def list_user_push_subscriptions(
    user_id: str,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Lists registered push subscription records for `user_id`."""
    uid = str(user_id or "").strip()
    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    try:
        ensure_web_push_tables(conn)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, endpoint, p256dh, auth, created_at, updated_at "
            "FROM web_push_subscriptions WHERE user_id = ? ORDER BY updated_at DESC",
            (uid,),
        )
        return [dict(r) for r in cursor.fetchall()]
    finally:
        if close_after:
            conn.close()


def is_within_quiet_hours(
    prefs: Dict[str, Any],
    now_dt: Optional[datetime] = None,
) -> bool:
    """Returns True when quiet hours are enabled and the user's local time falls inside [start, end)."""
    if not prefs or not prefs.get("quiet_hours_enabled"):
        return False

    ref = now_dt or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    else:
        ref = ref.astimezone(timezone.utc)

    timezone_id = str(prefs.get("timezone_id") or "").strip()
    if timezone_id:
        from utils.utc_datetime import resolve_tzinfo

        tz_obj, _ = resolve_tzinfo(timezone_id)
        local_time = ref.astimezone(tz_obj).time().replace(second=0, microsecond=0)
    else:
        offset_mins = int(prefs.get("timezone_offset_minutes") or 0)
        local_time = (ref + timedelta(minutes=offset_mins)).time().replace(second=0, microsecond=0)

    start_str = _validate_hhmm(prefs.get("quiet_start"), "quiet_start", DEFAULT_QUIET_START)
    end_str = _validate_hhmm(prefs.get("quiet_end"), "quiet_end", DEFAULT_QUIET_END)
    sh, sm = (int(x) for x in start_str.split(":"))
    eh, em = (int(x) for x in end_str.split(":"))
    start_t = time(sh, sm)
    end_t = time(eh, em)

    if start_t == end_t:
        return False
    if start_t < end_t:
        return start_t <= local_time < end_t
    return local_time >= start_t or local_time < end_t


def build_safe_push_payload(
    *,
    event_type: str = "deadline_reminder",
    days_remaining: Optional[int] = None,
    urgency_level: Optional[str] = None,
    target_url: str = "/calendar",
) -> Dict[str, Any]:
    """
    Constructs a concise push notification payload strictly without personal details
    (never includes user names, emails, student IDs, private notes, or scores).
    """
    safe_url = target_url if str(target_url).startswith("/") else "/calendar"
    urgency = str(urgency_level or "upcoming").strip().lower()

    if event_type == "interview_reminder":
        title = "Upcoming Interview Reminder"
        body = "You have an upcoming interview scheduled. Open your calendar for details."
    elif event_type == "drive_alert":
        title = "Campus Drive Reminder"
        body = "An upcoming campus placement drive is scheduled soon. Tap to view dates."
    elif event_type == "skill_refresh_reminder":
        due_count = int(days_remaining) if days_remaining is not None else 1
        title = "Roadmap Skill Refresh Due"
        body = (
            f"{due_count} roadmap skill{'s are' if due_count != 1 else ' is'} due for spaced practice today."
            if due_count > 0
            else "Your scheduled roadmap skill refresh is ready today."
        )
    else:
        title = "Urgent Placement Deadline" if urgency == "urgent" else "Placement Deadline Reminder"
        if days_remaining is not None:
            if days_remaining <= 0:
                body = "A tracked placement deadline is due today. Open the tracker to review."
            elif days_remaining == 1:
                body = "A tracked placement deadline is due tomorrow. Open the tracker to review."
            else:
                body = f"A tracked placement deadline is due in {int(days_remaining)} days. Tap to review."
        else:
            body = "You have an upcoming placement reminder. Tap to open your calendar."

    return {
        "title": title,
        "body": body,
        "icon": "/static/icons/icon-192x192.png",
        "badge": "/static/icons/icon-192x192.png",
        "data": {"url": safe_url},
    }


def _default_webpush_sender(
    subscription_info: Dict[str, Any],
    data: str,
    vapid_private_key: str,
    vapid_claims: Dict[str, Any],
) -> Any:
    """Sends a single Web Push payload using pywebpush when installed."""
    try:
        from pywebpush import WebPushException, webpush
    except ImportError as exc:
        raise PushDeliveryError("pywebpush is not installed.", status_code=503) from exc

    try:
        resp = webpush(
            subscription_info=subscription_info,
            data=data,
            vapid_private_key=vapid_private_key,
            vapid_claims=vapid_claims,
            ttl=3600,
        )
        return resp
    except WebPushException as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        raise PushDeliveryError(str(exc), status_code=status_code) from exc


def _resolve_sender_status_code(result: Any) -> int:
    """Resolve HTTP status code from a push sender return value (defaulting None/mock to 201)."""
    if result is None:
        return 201
    if isinstance(result, int) and not isinstance(result, bool):
        return result
    if isinstance(result, dict) and isinstance(result.get("status_code"), int) and not isinstance(result.get("status_code"), bool):
        return int(result["status_code"])
    raw_code = getattr(result, "status_code", None)
    if isinstance(raw_code, int) and not isinstance(raw_code, bool):
        return raw_code
    return 201


def _extract_failure_status_code(exc: Exception) -> Optional[int]:
    code = getattr(exc, "status_code", None)
    if code is not None:
        return int(code)
    resp = getattr(exc, "response", None)
    if resp is not None and getattr(resp, "status_code", None) is not None:
        return int(resp.status_code)
    return None


def _is_user_category_allowed(user_id: str, category: str, conn: sqlite3.Connection) -> bool:
    """Checks `student_notification_preferences` category enabled flag if present."""
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='student_notification_preferences'"
    )
    if not cursor.fetchone():
        return True
    cursor.execute(
        "SELECT enabled FROM student_notification_preferences WHERE user_id = ? AND category = ?",
        (str(user_id), category),
    )
    row = cursor.fetchone()
    if row is None:
        return True
    return bool(row[0])


def send_push_to_user(
    user_id: str,
    payload: Dict[str, Any],
    *,
    category: str = "interview_reminders",
    now_dt: Optional[datetime] = None,
    push_sender: Optional[Callable[..., Any]] = None,
    conn: Optional[sqlite3.Connection] = None,
    max_retries: int = DEFAULT_MAX_TEMP_RETRIES,
    retry_backoff_seconds: Optional[float] = None,
    sleep_fn: Optional[Callable[[float], Any]] = None,
) -> Dict[str, Any]:
    """
    Sends `payload` to all registered devices for `user_id` if opted in, allowed by
    preferences, and outside quiet hours.

    - Permanent failures (`404`, `410`, and `400`/`401`/`403`): deleted immediately
      after the first failed send without retrying.
    - Temporary errors (`5xx`, `429`, `408`, transient exceptions): retried up to
      ``max_retries`` times and never delete the subscription.
    """
    uid = str(user_id or "").strip()
    if not uid:
        return {"sent_count": 0, "removed_count": 0, "failed_count": 0, "retry_count": 0, "skipped_reason": "missing_user"}

    vapid = get_vapid_config()
    if not vapid["configured"] and push_sender is None:
        return {"sent_count": 0, "removed_count": 0, "failed_count": 0, "retry_count": 0, "skipped_reason": "vapid_unconfigured"}

    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    try:
        ensure_web_push_tables(conn)
        prefs = get_push_preferences(uid, conn=conn)
        if not prefs["push_enabled"]:
            return {"sent_count": 0, "removed_count": 0, "failed_count": 0, "retry_count": 0, "skipped_reason": "not_opted_in"}

        if not _is_user_category_allowed(uid, category, conn=conn):
            return {"sent_count": 0, "removed_count": 0, "failed_count": 0, "retry_count": 0, "skipped_reason": "category_disabled"}

        if is_within_quiet_hours(prefs, now_dt=now_dt):
            return {"sent_count": 0, "removed_count": 0, "failed_count": 0, "retry_count": 0, "skipped_reason": "quiet_hours"}

        try:
            from utils.notification_policy_service import evaluate_notification_delivery

            policy_res = evaluate_notification_delivery(
                uid,
                category=category,
                channel="push",
                now_dt=now_dt,
                defer_payload=payload,
            )
            if not policy_res["allowed"]:
                return {
                    "sent_count": 0,
                    "removed_count": 0,
                    "failed_count": 0,
                    "skipped_reason": policy_res["reason"],
                    "action": policy_res["action"],
                }
        except Exception:
            pass

        subscriptions = list_user_push_subscriptions(uid, conn=conn)
        if not subscriptions:
            return {"sent_count": 0, "removed_count": 0, "failed_count": 0, "retry_count": 0, "skipped_reason": "no_subscriptions"}

        sender = push_sender or _default_webpush_sender
        serialized = json.dumps(payload)
        claims = {"sub": vapid["subject"]}
        safe_retries = max(0, min(MAX_TEMP_RETRIES_LIMIT, int(max_retries)))
        max_attempts = 1 + safe_retries
        base_backoff = DEFAULT_RETRY_BACKOFF_SECONDS if retry_backoff_seconds is None else max(0.0, float(retry_backoff_seconds))
        waiter = sleep_fn or _time_mod.sleep

        sent_count = 0
        removed_count = 0
        failed_count = 0
        retry_count = 0
        invalid_endpoints: List[str] = []

        for sub in subscriptions:
            sub_info: Dict[str, Any] = {"endpoint": sub["endpoint"]}
            if sub.get("p256dh") and sub.get("auth"):
                sub_info["keys"] = {"p256dh": sub["p256dh"], "auth": sub["auth"]}

            delivered = False
            removed = False
            last_error: Any = None

            for attempt in range(max_attempts):
                try:
                    raw_res = sender(
                        subscription_info=sub_info,
                        data=serialized,
                        vapid_private_key=vapid["private_key"],
                        vapid_claims=claims,
                    )
                    status_code = _resolve_sender_status_code(raw_res)
                    if 200 <= status_code < 300:
                        sent_count += 1
                        delivered = True
                        break
                    if status_code in PERMANENT_FAILURE_STATUS_CODES:
                        invalid_endpoints.append(sub["endpoint"])
                        removed_count += 1
                        removed = True
                        logger.info(
                            "Deleting expired/invalid push subscription (status=%s) for user_id=%s",
                            status_code,
                            uid,
                        )
                        break
                    last_error = f"HTTP {status_code}"
                except Exception as exc:
                    status_code = _extract_failure_status_code(exc)
                    if status_code in PERMANENT_FAILURE_STATUS_CODES:
                        invalid_endpoints.append(sub["endpoint"])
                        removed_count += 1
                        removed = True
                        logger.info(
                            "Deleting expired/invalid push subscription (status=%s) for user_id=%s",
                            status_code,
                            uid,
                        )
                        break
                    last_error = exc

                if attempt < max_attempts - 1:
                    retry_count += 1
                    delay = base_backoff * (2 ** attempt)
                    if delay > 0:
                        waiter(delay)

            if not delivered and not removed:
                failed_count += 1
                logger.warning(
                    "Temporary web push failure persisted after %d attempts for user_id=%s: %s",
                    max_attempts,
                    uid,
                    last_error,
                )

        if invalid_endpoints:
            from utils.sql_safety import placeholder_list

            cursor = conn.cursor()
            placeholders = placeholder_list(len(invalid_endpoints))
            cursor.execute(
                "DELETE FROM web_push_subscriptions WHERE user_id = ? AND endpoint IN (" + placeholders + ")",
                [uid] + invalid_endpoints,
            )
            conn.commit()

        return {
            "sent_count": sent_count,
            "removed_count": removed_count,
            "failed_count": failed_count,
            "retry_count": retry_count,
            "deleted_endpoints": invalid_endpoints,
            "skipped_reason": None,
        }
    finally:
        if close_after:
            conn.close()


def dispatch_due_deadline_push_notifications(
    reminders: List[Dict[str, Any]],
    *,
    now_dt: Optional[datetime] = None,
    push_sender: Optional[Callable[..., Any]] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Sends privacy-safe web push notifications for due reminders not yet dispatched
    to the user via push, honoring opt-in, quiet hours, and user preferences.
    """
    vapid = get_vapid_config()
    if not vapid["configured"] and push_sender is None:
        return {"sent_count": 0, "skipped_count": len(reminders), "removed_count": 0, "failed_count": 0}

    close_after = False
    if conn is None:
        conn = get_db_connection()
        close_after = True

    sent_count = 0
    skipped_count = 0
    removed_count = 0
    failed_count = 0

    try:
        ensure_web_push_tables(conn)
        cursor = conn.cursor()
        for rem in reminders:
            rem_id = str(rem.get("id") or rem.get("reminder_id") or "")
            uid = str(rem.get("student_id") or "").strip()
            if not uid or not rem_id:
                continue

            cursor.execute(
                "SELECT 1 FROM web_push_dispatch_log WHERE user_id = ? AND reminder_id = ?",
                (uid, rem_id),
            )
            if cursor.fetchone():
                skipped_count += 1
                continue

            payload = build_safe_push_payload(
                event_type="deadline_reminder",
                days_remaining=rem.get("days_remaining"),
                urgency_level=rem.get("urgency_level"),
                target_url="/calendar",
            )
            res = send_push_to_user(
                user_id=uid,
                payload=payload,
                category="deadlines",
                now_dt=now_dt,
                push_sender=push_sender,
                conn=conn,
            )
            removed_count += res["removed_count"]
            failed_count += res["failed_count"]
            if res["sent_count"] > 0:
                sent_count += 1
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO web_push_dispatch_log (id, user_id, reminder_id)
                    VALUES (?, ?, ?)
                    """,
                    (f"pdisp_{uuid.uuid4().hex[:12]}", uid, rem_id),
                )
                conn.commit()
            else:
                skipped_count += 1

        return {
            "sent_count": sent_count,
            "skipped_count": skipped_count,
            "removed_count": removed_count,
            "failed_count": failed_count,
        }
    finally:
        if close_after:
            conn.close()
