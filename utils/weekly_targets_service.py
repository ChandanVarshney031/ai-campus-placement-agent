from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import os
import sqlite3
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

ALLOWED_CHANNELS = ("LinkedIn", "Email", "Alumni Intro", "Campus Fair", "Referral")


class WeeklyTargetsError(Exception):
    """Raised when weekly application/networking target payloads fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _today_utc() -> date:
    return datetime.now(timezone.utc).date()


def get_week_bounds(reference_date: Optional[date] = None) -> Tuple[date, date]:
    """Return Monday (start) and Sunday (end) dates for the week containing `reference_date`."""
    ref = reference_date or _today_utc()
    start = ref - timedelta(days=ref.weekday())
    end = start + timedelta(days=6)
    return start, end


def iso_week_key(dt: date) -> str:
    """Return canonical ISO week string such as '2026-W52'."""
    iso_year, iso_week, _ = dt.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def _parse_date_prefix(raw: Optional[str]) -> Optional[date]:
    cleaned = str(raw or "").strip()
    if len(cleaned) < 10:
        return None
    head = cleaned[:10]
    try:
        return datetime.strptime(head, "%Y-%m-%d").date()
    except ValueError:
        return None


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    resolved = db_path or Config.DATABASE_PATH
    parent = os.path.dirname(resolved)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS weekly_momentum_targets (
            student_id TEXT PRIMARY KEY,
            applications_target INTEGER,
            networking_target INTEGER,
            midweek_reminder_enabled INTEGER NOT NULL DEFAULT 0,
            last_reminder_week TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS weekly_networking_logs (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            recipient_name TEXT NOT NULL DEFAULT '',
            company TEXT NOT NULL DEFAULT '',
            channel TEXT NOT NULL DEFAULT 'LinkedIn',
            sent_date TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_wnl_student_date ON weekly_networking_logs(student_id, sent_date)"
    )
    conn.commit()
    return conn


def _normalize_target_value(raw: Any, label: str) -> Optional[int]:
    if raw is None or raw == "":
        return None
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise WeeklyTargetsError(f"{label} must be a whole number.") from exc
    if val <= 0:
        return None
    if val > 100:
        raise WeeklyTargetsError(f"{label} must be 100 or fewer per week.")
    return val


def _fetch_weekly_activity_counts(
    conn: sqlite3.Connection,
    student_id: str,
) -> Tuple[Dict[str, int], Dict[str, int]]:
    """
    Aggregate weekly application counts (from `job_applications` tracker) and
    networking message counts (`weekly_networking_logs`, `referral_contacts`, `referral_outreach`).
    Keyed by ISO week string e.g. '2026-W52'.
    """
    app_counts: Dict[str, int] = {}
    net_counts: Dict[str, int] = {}

    if _table_exists(conn, "job_applications"):
        rows = conn.execute(
            "SELECT application_date, created_at FROM job_applications WHERE student_id = ?",
            (student_id,),
        ).fetchall()
        for r in rows:
            dt = _parse_date_prefix(r["application_date"]) or _parse_date_prefix(r["created_at"])
            if dt is not None:
                wk = iso_week_key(dt)
                app_counts[wk] = app_counts.get(wk, 0) + 1

    if _table_exists(conn, "weekly_networking_logs"):
        rows = conn.execute(
            "SELECT sent_date, created_at FROM weekly_networking_logs WHERE student_id = ?",
            (student_id,),
        ).fetchall()
        for r in rows:
            dt = _parse_date_prefix(r["sent_date"]) or _parse_date_prefix(r["created_at"])
            if dt is not None:
                wk = iso_week_key(dt)
                net_counts[wk] = net_counts.get(wk, 0) + 1

    if _table_exists(conn, "referral_contacts"):
        rows = conn.execute(
            """
            SELECT outreach_status, updated_at, created_at
            FROM referral_contacts
            WHERE student_id = ? AND outreach_status IN ('messaged', 'replied', 'referred')
            """,
            (student_id,),
        ).fetchall()
        for r in rows:
            dt = _parse_date_prefix(r["updated_at"]) or _parse_date_prefix(r["created_at"])
            if dt is not None:
                wk = iso_week_key(dt)
                net_counts[wk] = net_counts.get(wk, 0) + 1

    if _table_exists(conn, "referral_outreach"):
        rows = conn.execute(
            """
            SELECT outreach_date, created_at
            FROM referral_outreach
            WHERE user_id = ? AND status != 'drafted'
            """,
            (student_id,),
        ).fetchall()
        for r in rows:
            dt = _parse_date_prefix(r["outreach_date"]) or _parse_date_prefix(r["created_at"])
            if dt is not None:
                wk = iso_week_key(dt)
                net_counts[wk] = net_counts.get(wk, 0) + 1

    return app_counts, net_counts


def compute_weekly_streak(
    *,
    applications_target: Optional[int],
    networking_target: Optional[int],
    app_counts: Dict[str, int],
    net_counts: Dict[str, int],
    reference_date: Optional[date] = None,
    max_lookback_weeks: int = 52,
) -> Tuple[int, bool]:
    """
    Calculate consecutive weeks meeting active targets.
    Crucially, an unfinished current week does NOT reset the streak—the streak
    resets only after a missed completed week.
    Returns `(streak_weeks, current_week_met)`.
    """
    has_app = applications_target is not None and applications_target > 0
    has_net = networking_target is not None and networking_target > 0
    if not has_app and not has_net:
        return 0, False

    def _week_met(wk_key: str) -> bool:
        app_ok = (not has_app) or (app_counts.get(wk_key, 0) >= int(applications_target or 0))
        net_ok = (not has_net) or (net_counts.get(wk_key, 0) >= int(networking_target or 0))
        return app_ok and net_ok

    week_start, _ = get_week_bounds(reference_date)
    current_key = iso_week_key(week_start)
    current_met = _week_met(current_key)

    completed_streak = 0
    for offset in range(1, max_lookback_weeks + 1):
        past_monday = week_start - timedelta(days=7 * offset)
        past_key = iso_week_key(past_monday)
        if _week_met(past_key):
            completed_streak += 1
        else:
            break

    total_streak = completed_streak + (1 if current_met else 0)
    return total_streak, current_met


def _read_notification_prefs(student_id: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Read existing notification settings safely without failing if table is absent."""
    default_prefs = {
        "email": None,
        "email_enabled": True,
        "notify_deadline_reminder": True,
    }
    if db_path:
        conn = _get_db_connection(db_path=db_path)
        try:
            if _table_exists(conn, "email_notification_preferences"):
                row = conn.execute(
                    "SELECT email, email_enabled, notify_deadline_reminder "
                    "FROM email_notification_preferences WHERE student_id = ?",
                    (student_id,),
                ).fetchone()
                if row:
                    return {
                        "email": row["email"],
                        "email_enabled": bool(row["email_enabled"]),
                        "notify_deadline_reminder": bool(row["notify_deadline_reminder"]),
                    }
            return default_prefs
        finally:
            conn.close()

    try:
        from db.users import get_email_notification_preferences

        prefs = get_email_notification_preferences(student_id)
        return {
            "email": prefs.get("email"),
            "email_enabled": bool(prefs.get("email_enabled", True)),
            "notify_deadline_reminder": bool(prefs.get("notify_deadline_reminder", True)),
        }
    except Exception:
        return default_prefs


def save_weekly_targets(
    student_id: str,
    *,
    applications_target: Any = None,
    networking_target: Any = None,
    midweek_reminder_enabled: bool = False,
    reference_date: Optional[date] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Set or update weekly application and networking targets."""
    owner = str(student_id or "").strip() or "default_student"
    app_target = _normalize_target_value(applications_target, "Weekly application target")
    net_target = _normalize_target_value(networking_target, "Weekly networking target")

    if app_target is None and net_target is None:
        raise WeeklyTargetsError(
            "Enter at least one positive weekly target (applications or networking messages), or use Clear Targets."
        )

    now_iso = utc_now_iso()
    conn = _get_db_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO weekly_momentum_targets (
                student_id, applications_target, networking_target,
                midweek_reminder_enabled, last_reminder_week, updated_at
            ) VALUES (?, ?, ?, ?, '', ?)
            ON CONFLICT(student_id) DO UPDATE SET
                applications_target = excluded.applications_target,
                networking_target = excluded.networking_target,
                midweek_reminder_enabled = excluded.midweek_reminder_enabled,
                updated_at = excluded.updated_at
            """,
            (owner, app_target, net_target, int(bool(midweek_reminder_enabled)), now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return get_weekly_momentum_state(
        owner,
        reference_date=reference_date,
        db_path=db_path,
    )


def clear_weekly_targets(
    student_id: str,
    *,
    reference_date: Optional[date] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Clear active weekly targets while keeping tracker and outreach history intact."""
    owner = str(student_id or "").strip() or "default_student"
    now_iso = utc_now_iso()
    conn = _get_db_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO weekly_momentum_targets (
                student_id, applications_target, networking_target,
                midweek_reminder_enabled, last_reminder_week, updated_at
            ) VALUES (?, NULL, NULL, 0, '', ?)
            ON CONFLICT(student_id) DO UPDATE SET
                applications_target = NULL,
                networking_target = NULL,
                midweek_reminder_enabled = 0,
                updated_at = excluded.updated_at
            """,
            (owner, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return get_weekly_momentum_state(
        owner,
        reference_date=reference_date,
        db_path=db_path,
    )


def log_networking_message(
    student_id: str,
    *,
    recipient_name: str = "",
    company: str = "",
    channel: str = "LinkedIn",
    sent_date: Optional[str] = None,
    notes: str = "",
    reference_date: Optional[date] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Log a networking/outreach message toward the weekly networking target."""
    owner = str(student_id or "").strip() or "default_student"
    clean_channel = str(channel or "LinkedIn").strip()
    if clean_channel not in ALLOWED_CHANNELS:
        clean_channel = "LinkedIn"

    parsed_sent = _parse_date_prefix(sent_date) if sent_date else None
    effective_date = (parsed_sent or reference_date or _today_utc()).isoformat()
    log_id = uuid.uuid4().hex[:16]
    now_iso = utc_now_iso()

    conn = _get_db_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO weekly_networking_logs (
                id, student_id, recipient_name, company, channel, sent_date, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log_id,
                owner,
                str(recipient_name or "").strip(),
                str(company or "").strip(),
                clean_channel,
                effective_date,
                str(notes or "").strip(),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return get_weekly_momentum_state(
        owner,
        reference_date=reference_date,
        db_path=db_path,
    )


def get_weekly_momentum_state(
    student_id: str,
    *,
    reference_date: Optional[date] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Return weekly targets, tracker/outreach progress for this week, streak, and reminder status."""
    owner = str(student_id or "").strip() or "default_student"
    week_start, week_end = get_week_bounds(reference_date)
    week_key = iso_week_key(week_start)
    ref = reference_date or _today_utc()

    conn = _get_db_connection(db_path=db_path)
    try:
        t_row = conn.execute(
            "SELECT * FROM weekly_momentum_targets WHERE student_id = ?",
            (owner,),
        ).fetchone()
        app_target = t_row["applications_target"] if t_row else None
        net_target = t_row["networking_target"] if t_row else None
        midweek_enabled = bool(t_row["midweek_reminder_enabled"]) if t_row else False
        last_reminder_week = str(t_row["last_reminder_week"] or "") if t_row else ""

        app_counts, net_counts = _fetch_weekly_activity_counts(conn, owner)

        recent_rows = conn.execute(
            """
            SELECT id, recipient_name, company, channel, sent_date, notes
            FROM weekly_networking_logs
            WHERE student_id = ?
            ORDER BY sent_date DESC, created_at DESC
            LIMIT 8
            """,
            (owner,),
        ).fetchall()
        recent_logs = [dict(r) for r in recent_rows]
    finally:
        conn.close()

    apps_this_week = app_counts.get(week_key, 0)
    net_this_week = net_counts.get(week_key, 0)
    targets_configured = bool((app_target and app_target > 0) or (net_target and net_target > 0))

    streak_weeks, current_week_met = compute_weekly_streak(
        applications_target=app_target,
        networking_target=net_target,
        app_counts=app_counts,
        net_counts=net_counts,
        reference_date=reference_date,
    )

    app_pct = (
        min(100.0, round((apps_this_week / app_target) * 100.0, 1))
        if app_target and app_target > 0
        else 0.0
    )
    net_pct = (
        min(100.0, round((net_this_week / net_target) * 100.0, 1))
        if net_target and net_target > 0
        else 0.0
    )
    is_behind = targets_configured and (not current_week_met)

    notif = _read_notification_prefs(owner, db_path=db_path)
    can_receive_reminders = bool(notif["email_enabled"] and notif["notify_deadline_reminder"])

    return {
        "student_id": owner,
        "week_key": week_key,
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "is_midweek_or_later": ref.weekday() >= 2,
        "targets_configured": targets_configured,
        "applications_target": app_target,
        "networking_target": net_target,
        "applications_this_week": apps_this_week,
        "networking_this_week": net_this_week,
        "applications_pct": app_pct,
        "networking_pct": net_pct,
        "current_week_met": current_week_met,
        "is_behind": is_behind,
        "streak_weeks": streak_weeks,
        "midweek_reminder_enabled": midweek_enabled,
        "last_reminder_week": last_reminder_week,
        "reminder_sent_this_week": last_reminder_week == week_key,
        "notification_settings": {
            "email_enabled": notif["email_enabled"],
            "notify_deadline_reminder": notif["notify_deadline_reminder"],
            "can_receive_reminders": can_receive_reminders,
        },
        "recent_networking_logs": recent_logs,
        "allowed_channels": list(ALLOWED_CHANNELS),
    }


def evaluate_and_send_midweek_reminder(
    student_id: str,
    *,
    reference_date: Optional[date] = None,
    email_sender: Optional[Callable[[str, str, str], bool]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Send a midweek nudge when the student opted in, notification settings allow it,
    it is midweek (Wednesday+) or later, they are behind target, and not already nudged this week.
    """
    state = get_weekly_momentum_state(
        student_id,
        reference_date=reference_date,
        db_path=db_path,
    )
    week_key = state["week_key"]

    if not state["targets_configured"]:
        return {"sent": False, "reason": "no_targets_configured", "week_key": week_key}
    if not state["midweek_reminder_enabled"]:
        return {"sent": False, "reason": "midweek_reminder_disabled", "week_key": week_key}
    if not state["notification_settings"]["can_receive_reminders"]:
        return {"sent": False, "reason": "blocked_by_notification_settings", "week_key": week_key}
    if not state["is_midweek_or_later"]:
        return {"sent": False, "reason": "not_midweek_yet", "week_key": week_key}
    if not state["is_behind"]:
        return {"sent": False, "reason": "target_already_met", "week_key": week_key}
    if state["reminder_sent_this_week"]:
        return {"sent": False, "reason": "already_sent_this_week", "week_key": week_key}

    notif = _read_notification_prefs(state["student_id"], db_path=db_path)
    recipient_email = str(notif.get("email") or "").strip()
    if not recipient_email:
        return {"sent": False, "reason": "no_recipient_email", "week_key": week_key}

    app_line = (
        f"Applications: {state['applications_this_week']} / {state['applications_target']}"
        if state["applications_target"]
        else "Applications target: not set"
    )
    net_line = (
        f"Networking messages: {state['networking_this_week']} / {state['networking_target']}"
        if state["networking_target"]
        else "Networking target: not set"
    )
    subject = f"Midweek placement momentum check ({week_key})"
    body = (
        f"Hi,\n\nHere is your midweek check-in for {state['week_start']} to {state['week_end']}:\n"
        f"- {app_line}\n"
        f"- {net_line}\n"
        f"Current streak: {state['streak_weeks']} week(s).\n\n"
        "Taking one small step today keeps your weekly streak alive!"
    )

    if email_sender is not None:
        delivered = bool(email_sender(recipient_email, subject, body))
    else:
        from utils.email_service import EmailNotificationService

        svc = EmailNotificationService()
        delivered = bool(svc.send_email(recipient_email, subject, body))

    if not delivered:
        return {"sent": False, "reason": "delivery_failed", "week_key": week_key}

    conn = _get_db_connection(db_path=db_path)
    try:
        conn.execute(
            "UPDATE weekly_momentum_targets SET last_reminder_week = ?, updated_at = ? WHERE student_id = ?",
            (week_key, utc_now_iso(), state["student_id"]),
        )
        conn.commit()
    finally:
        conn.close()

    return {"sent": True, "reason": "sent", "week_key": week_key, "subject": subject}
