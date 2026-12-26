"""
Weekly Coordinator Engagement & Readiness Email Digest Service (#2435)
======================================================================
Builds privacy-preserving aggregated engagement and readiness metrics
(active students, analyses run, mock interviews completed, and overall
readiness trend with zero student names), lets admins configure schedule day
and opt-in/unsubscribe recipients, enforces per-week idempotent delivery,
and isolates per-recipient send failures without blocking remaining emails.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import logging
import os
import re
import secrets
import sqlite3
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import parse_utc_datetime, utc_now

logger = logging.getLogger(__name__)

VALID_DAYS_OF_WEEK: Tuple[str, ...] = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
DAY_INDEX_BY_NAME: Dict[str, int] = {day: idx for idx, day in enumerate(VALID_DAYS_OF_WEEK)}
ALLOWED_ADMIN_ROLES = frozenset({"admin", "coordinator"})


class WeeklyDigestError(Exception):
    """Domain validation or authorization error for weekly coordinator digests."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def normalize_actor_role(raw_role: Any) -> Optional[str]:
    cleaned = str(raw_role or "").strip().lower()
    if cleaned in ("admin", "administrator"):
        return "admin"
    if cleaned in ("coordinator", "placement_coordinator", "faculty_coordinator"):
        return "coordinator"
    return None


def _require_admin_or_coordinator(actor_role: Any) -> str:
    normalized = normalize_actor_role(actor_role)
    if normalized not in ALLOWED_ADMIN_ROLES:
        raise WeeklyDigestError(
            "Forbidden: administrator or coordinator access required.",
            status_code=403,
        )
    return normalized


def _clean_text(value: Any, max_len: int = 200) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").strip())
    return cleaned[:max_len]


def _resolve_now(now: Optional[Any]) -> dt.datetime:
    if now is None:
        return utc_now()
    parsed, _ = parse_utc_datetime(now)
    if parsed is None:
        raise WeeklyDigestError("Invalid reference timestamp.", status_code=400)
    return parsed


def compute_iso_week_key(ref_now: dt.datetime) -> str:
    """Returns canonical ISO week identifier like '2026-W52'."""
    iso = ref_now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_weekly_digest_schema(conn)
    return conn


def ensure_weekly_digest_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS weekly_digest_settings (
            id TEXT PRIMARY KEY,
            enabled INTEGER NOT NULL DEFAULT 1,
            day_of_week TEXT NOT NULL DEFAULT 'monday',
            send_hour_utc INTEGER NOT NULL DEFAULT 8,
            updated_by TEXT NOT NULL DEFAULT 'system',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS weekly_digest_recipients (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            name TEXT DEFAULT '',
            role TEXT NOT NULL DEFAULT 'coordinator',
            subscribed INTEGER NOT NULL DEFAULT 1,
            unsubscribe_token TEXT NOT NULL UNIQUE,
            unsubscribed_at TEXT DEFAULT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS weekly_digest_deliveries (
            id TEXT PRIMARY KEY,
            week_key TEXT NOT NULL,
            recipient_email TEXT NOT NULL COLLATE NOCASE,
            status TEXT NOT NULL,
            error_message TEXT DEFAULT '',
            metrics_json TEXT NOT NULL DEFAULT '{}',
            attempted_at TEXT NOT NULL,
            sent_at TEXT DEFAULT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_weekly_digest_sent_idempotent
        ON weekly_digest_deliveries(week_key, recipient_email)
        WHERE status = 'sent'
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_weekly_digest_week ON weekly_digest_deliveries(week_key, attempted_at DESC)"
    )


def get_digest_settings(*, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Returns global weekly digest enablement & schedule settings."""
    conn = _get_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM weekly_digest_settings WHERE id = 'default'"
        ).fetchone()
        if not row:
            now_iso = utc_now().isoformat()
            with conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO weekly_digest_settings (
                        id, enabled, day_of_week, send_hour_utc, updated_by, updated_at
                    ) VALUES ('default', 1, 'monday', 8, 'system', ?)
                    """,
                    (now_iso,),
                )
            row = conn.execute(
                "SELECT * FROM weekly_digest_settings WHERE id = 'default'"
            ).fetchone()
        return {
            "enabled": bool(row["enabled"]),
            "day_of_week": row["day_of_week"],
            "send_hour_utc": int(row["send_hour_utc"]),
            "updated_by": row["updated_by"],
            "updated_at": row["updated_at"],
        }
    finally:
        conn.close()


def update_digest_settings(
    *,
    actor_id: str,
    actor_role: str,
    enabled: Optional[bool] = None,
    day_of_week: Optional[str] = None,
    send_hour_utc: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Allows admins/coordinators to enable, disable, and set the weekly send day/hour."""
    normalized_role = _require_admin_or_coordinator(actor_role)
    current = get_digest_settings(db_path=db_path)

    next_enabled = current["enabled"] if enabled is None else bool(enabled)
    next_day = current["day_of_week"]
    if day_of_week is not None:
        cleaned_day = str(day_of_week).strip().lower()
        if cleaned_day not in DAY_INDEX_BY_NAME:
            raise WeeklyDigestError(
                f"day_of_week must be one of: {', '.join(VALID_DAYS_OF_WEEK)}.",
                status_code=400,
            )
        next_day = cleaned_day

    next_hour = current["send_hour_utc"]
    if send_hour_utc is not None:
        try:
            parsed_hour = int(send_hour_utc)
        except (TypeError, ValueError) as exc:
            raise WeeklyDigestError("send_hour_utc must be an integer between 0 and 23.", status_code=400) from exc
        if parsed_hour < 0 or parsed_hour > 23:
            raise WeeklyDigestError("send_hour_utc must be between 0 and 23.", status_code=400)
        next_hour = parsed_hour

    now_iso = utc_now().isoformat()
    clean_actor = _clean_text(actor_id, 120) or normalized_role

    conn = _get_db_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO weekly_digest_settings (
                    id, enabled, day_of_week, send_hour_utc, updated_by, updated_at
                ) VALUES ('default', ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    enabled = excluded.enabled,
                    day_of_week = excluded.day_of_week,
                    send_hour_utc = excluded.send_hour_utc,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at
                """,
                (1 if next_enabled else 0, next_day, next_hour, clean_actor, now_iso),
            )
    finally:
        conn.close()

    return get_digest_settings(db_path=db_path)


def upsert_digest_recipient(
    *,
    email: str,
    name: str = "",
    role: str = "coordinator",
    subscribed: bool = True,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Registers or updates a coordinator/admin email recipient for weekly digests."""
    clean_email = _clean_text(email, 160).lower()
    if not clean_email or "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise WeeklyDigestError("A valid recipient email address is required.", status_code=400)

    clean_name = _clean_text(name, 120)
    clean_role = normalize_actor_role(role) or "coordinator"
    now_iso = utc_now().isoformat()
    rec_id = f"wdr_{uuid.uuid4().hex[:12]}"
    token = secrets.token_urlsafe(24)

    conn = _get_db_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO weekly_digest_recipients (
                    id, email, name, role, subscribed, unsubscribe_token,
                    unsubscribed_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    name = CASE WHEN excluded.name != '' THEN excluded.name ELSE weekly_digest_recipients.name END,
                    role = excluded.role,
                    subscribed = excluded.subscribed,
                    unsubscribed_at = CASE WHEN excluded.subscribed = 1 THEN NULL ELSE excluded.unsubscribed_at END,
                    updated_at = excluded.updated_at
                """,
                (
                    rec_id,
                    clean_email,
                    clean_name,
                    clean_role,
                    1 if subscribed else 0,
                    token,
                    None if subscribed else now_iso,
                    now_iso,
                    now_iso,
                ),
            )
        row = conn.execute(
            "SELECT * FROM weekly_digest_recipients WHERE email = ?",
            (clean_email,),
        ).fetchone()
    finally:
        conn.close()

    return _row_to_recipient(row)


def _row_to_recipient(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"] or "",
        "role": row["role"],
        "subscribed": bool(row["subscribed"]),
        "unsubscribe_token": row["unsubscribe_token"],
        "unsubscribed_at": row["unsubscribed_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_digest_recipients(*, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_db_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM weekly_digest_recipients ORDER BY created_at ASC, email ASC"
        ).fetchall()
        return [_row_to_recipient(r) for r in rows]
    finally:
        conn.close()


def unsubscribe_digest_recipient(
    *,
    token: Optional[str] = None,
    email: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Unsubscribes a coordinator/admin by secure token or email."""
    clean_token = _clean_text(token, 128)
    clean_email = _clean_text(email, 160).lower()
    if not clean_token and not clean_email:
        raise WeeklyDigestError("Unsubscribe token or email is required.", status_code=400)

    now_iso = utc_now().isoformat()
    conn = _get_db_connection(db_path)
    try:
        if clean_token:
            row = conn.execute(
                "SELECT * FROM weekly_digest_recipients WHERE unsubscribe_token = ?",
                (clean_token,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM weekly_digest_recipients WHERE email = ?",
                (clean_email,),
            ).fetchone()

        if not row:
            raise WeeklyDigestError("Digest recipient not found.", status_code=404)

        with conn:
            conn.execute(
                """
                UPDATE weekly_digest_recipients
                SET subscribed = 0, unsubscribed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now_iso, now_iso, row["id"]),
            )
        updated = conn.execute(
            "SELECT * FROM weekly_digest_recipients WHERE id = ?",
            (row["id"],),
        ).fetchone()
    finally:
        conn.close()

    return _row_to_recipient(updated)


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return bool(row)


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {str(r[1]) for r in rows}


def _extract_score_from_analysis(raw_json: Any) -> Optional[float]:
    if not raw_json:
        return None
    if isinstance(raw_json, dict):
        data = raw_json
    elif isinstance(raw_json, str):
        try:
            data = json.loads(raw_json)
        except json.JSONDecodeError:
            return None
    else:
        return None

    if not isinstance(data, dict):
        return None

    for key in ("ats_score", "match_score", "overall_score", "readiness_score", "score"):
        val = data.get(key)
        if val is not None:
            try:
                num = float(val)
                if 0.0 <= num <= 100.0:
                    return num
            except (TypeError, ValueError):
                pass
    ats = data.get("ats_analysis")
    if isinstance(ats, dict):
        for key in ("score", "overall_score", "ats_score"):
            val = ats.get(key)
            if val is not None:
                try:
                    num = float(val)
                    if 0.0 <= num <= 100.0:
                        return num
                except (TypeError, ValueError):
                    pass
    return None


def compute_weekly_digest_metrics(
    *,
    now: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Computes privacy-preserving aggregate counts and readiness trend across the
    trailing 7 days vs the prior 7-day baseline. Zero student names or emails
    are queried or returned.
    """
    ref_now = _resolve_now(now)
    current_start = ref_now - dt.timedelta(days=7)
    previous_start = ref_now - dt.timedelta(days=14)
    week_key = compute_iso_week_key(ref_now)

    active_current_ids: set[str] = set()
    active_previous_ids: set[str] = set()
    analyses_current = 0
    analyses_previous = 0
    analyses_total = 0
    interviews_current = 0
    interviews_previous = 0
    interviews_total = 0
    scores_current: List[float] = []
    scores_previous: List[float] = []

    conn = _get_db_connection(db_path)
    try:
        if _table_exists(conn, "analyses"):
            cols = _table_columns(conn, "analyses")
            select_fields = ["id", "student_id", "created_at"]
            has_results = "results_json" in cols
            if has_results:
                select_fields.append("results_json")

            rows = conn.execute(
                f"SELECT {', '.join(select_fields)} FROM analyses"
            ).fetchall()
            analyses_total = len(rows)
            analysis_student_map: Dict[str, str] = {}
            analysis_time_map: Dict[str, Optional[dt.datetime]] = {}

            for r in rows:
                aid = str(r["id"])
                sid = str(r["student_id"] or "").strip()
                if sid:
                    analysis_student_map[aid] = sid
                ts, _ = parse_utc_datetime(r["created_at"])
                analysis_time_map[aid] = ts
                score = _extract_score_from_analysis(r["results_json"]) if has_results else None

                if ts is not None:
                    if current_start <= ts <= ref_now:
                        analyses_current += 1
                        if sid:
                            active_current_ids.add(sid)
                        if score is not None:
                            scores_current.append(score)
                    elif previous_start <= ts < current_start:
                        analyses_previous += 1
                        if sid:
                            active_previous_ids.add(sid)
                        if score is not None:
                            scores_previous.append(score)

            if _table_exists(conn, "interviews"):
                i_cols = _table_columns(conn, "interviews")
                i_select = ["analysis_id", "completed"]
                if "created_at" in i_cols:
                    i_select.append("created_at")
                if "completed_at" in i_cols:
                    i_select.append("completed_at")

                i_rows = conn.execute(
                    f"SELECT {', '.join(i_select)} FROM interviews"
                ).fetchall()
                for ir in i_rows:
                    if not ir["completed"]:
                        continue
                    interviews_total += 1
                    aid = str(ir["analysis_id"] or "")
                    sid = analysis_student_map.get(aid, "")
                    raw_ts = None
                    if "completed_at" in i_cols and ir["completed_at"]:
                        raw_ts = ir["completed_at"]
                    elif "created_at" in i_cols and ir["created_at"]:
                        raw_ts = ir["created_at"]
                    ts, _ = parse_utc_datetime(raw_ts) if raw_ts else (analysis_time_map.get(aid), True)
                    if ts is not None:
                        if current_start <= ts <= ref_now:
                            interviews_current += 1
                            if sid:
                                active_current_ids.add(sid)
                        elif previous_start <= ts < current_start:
                            interviews_previous += 1
                            if sid:
                                active_previous_ids.add(sid)

        if _table_exists(conn, "preparation_activity_log"):
            act_rows = conn.execute(
                "SELECT student_id, activity_date, created_at FROM preparation_activity_log"
            ).fetchall()
            for ar in act_rows:
                sid = str(ar["student_id"] or "").strip()
                if not sid:
                    continue
                ts, _ = parse_utc_datetime(ar["created_at"] or ar["activity_date"])
                if ts is not None:
                    if current_start <= ts <= ref_now:
                        active_current_ids.add(sid)
                    elif previous_start <= ts < current_start:
                        active_previous_ids.add(sid)
    finally:
        conn.close()

    avg_current = round(sum(scores_current) / len(scores_current), 1) if scores_current else None
    avg_previous = round(sum(scores_previous) / len(scores_previous), 1) if scores_previous else None

    if avg_current is not None and avg_previous is not None:
        delta = round(avg_current - avg_previous, 1)
        if delta >= 1.5:
            direction = "up"
            trend_summary = f"Up +{delta:.1f} pts ({avg_previous:.1f} -> {avg_current:.1f})"
        elif delta <= -1.5:
            direction = "down"
            trend_summary = f"Down {delta:.1f} pts ({avg_previous:.1f} -> {avg_current:.1f})"
        else:
            direction = "stable"
            trend_summary = f"Steady ({delta:+.1f} pts; avg {avg_current:.1f}/100)"
    elif avg_current is not None:
        delta = None
        direction = "baseline"
        trend_summary = f"Average readiness {avg_current:.1f}/100 (no prior week baseline)"
    else:
        delta = None
        direction = "no_data"
        trend_summary = "No scored analyses recorded in this 7-day window"

    return {
        "week_key": week_key,
        "window_start": current_start.isoformat(),
        "window_end": ref_now.isoformat(),
        "active_students": len(active_current_ids),
        "active_students_delta": len(active_current_ids) - len(active_previous_ids),
        "analyses_run": analyses_current,
        "analyses_run_delta": analyses_current - analyses_previous,
        "analyses_total": analyses_total,
        "mock_interviews_completed": interviews_current,
        "mock_interviews_delta": interviews_current - interviews_previous,
        "mock_interviews_total": interviews_total,
        "readiness_avg_score": avg_current,
        "readiness_previous_avg_score": avg_previous,
        "readiness_trend_delta": delta,
        "readiness_trend_direction": direction,
        "readiness_trend_summary": trend_summary,
    }


def render_weekly_digest_email(
    metrics: Dict[str, Any],
    *,
    unsubscribe_url: str,
) -> Tuple[str, str, str]:
    """
    Renders subject, HTML body, and plain-text body using ONLY aggregated metrics
    (zero student names or individual PII).
    """
    week_key = html.escape(str(metrics.get("week_key") or ""))
    active = int(metrics.get("active_students", 0))
    analyses = int(metrics.get("analyses_run", 0))
    interviews = int(metrics.get("mock_interviews_completed", 0))
    trend_summary = str(metrics.get("readiness_trend_summary") or "Stable")

    subject = f"Weekly Placement Readiness & Engagement Digest ({metrics.get('week_key')})"
    body_html = f"""
    <p>Here is your anonymized weekly summary of student preparation activity for <strong>{week_key}</strong>.</p>
    <table style="width:100%; border-collapse:collapse; margin:16px 0;">
      <tr>
        <td style="padding:10px; border:1px solid #e2e8f0;"><strong>Active Students (7d)</strong></td>
        <td style="padding:10px; border:1px solid #e2e8f0;">{active}</td>
      </tr>
      <tr>
        <td style="padding:10px; border:1px solid #e2e8f0;"><strong>Resume Analyses Run (7d)</strong></td>
        <td style="padding:10px; border:1px solid #e2e8f0;">{analyses}</td>
      </tr>
      <tr>
        <td style="padding:10px; border:1px solid #e2e8f0;"><strong>Mock Interviews Completed (7d)</strong></td>
        <td style="padding:10px; border:1px solid #e2e8f0;">{interviews}</td>
      </tr>
      <tr>
        <td style="padding:10px; border:1px solid #e2e8f0;"><strong>Overall Readiness Trend</strong></td>
        <td style="padding:10px; border:1px solid #e2e8f0;">{html.escape(trend_summary)}</td>
      </tr>
    </table>
    <p style="font-size:12px; color:#64748b;">
      All numbers above are aggregated cohort totals. No individual student names or records are included.
    </p>
    <p style="font-size:12px;">
      <a href="{html.escape(unsubscribe_url)}">Unsubscribe from weekly coordinator digests</a>
    </p>
    """

    plain_text = (
        f"Weekly Placement Readiness & Engagement Digest ({metrics.get('week_key')})\n\n"
        f"- Active Students (7d): {active}\n"
        f"- Resume Analyses Run (7d): {analyses}\n"
        f"- Mock Interviews Completed (7d): {interviews}\n"
        f"- Overall Readiness Trend: {trend_summary}\n\n"
        "Aggregated cohort figures only (no student names).\n"
        f"Unsubscribe: {unsubscribe_url}\n"
    )

    try:
        from utils.email_service import EmailNotificationService

        svc = EmailNotificationService()
        html_doc = svc._format_html_layout(
            title=subject,
            headline=f"Weekly Cohort Digest ({metrics.get('week_key')})",
            body_content=body_html,
            unsubscribe_url=unsubscribe_url,
        )
    except Exception:
        html_doc = f"<html><body><h1>{html.escape(subject)}</h1>{body_html}</body></html>"

    return subject, html_doc, plain_text


def _default_send_email(
    recipient_email: str,
    subject: str,
    html_content: str,
    plain_text: str,
) -> bool:
    from utils.email_service import EmailNotificationService

    return EmailNotificationService().send_email(
        recipient_email=recipient_email,
        subject=subject,
        html_content=html_content,
        plain_text=plain_text,
    )


def send_weekly_digest_batch(
    *,
    actor_role: str = "admin",
    force: bool = False,
    respect_schedule: bool = True,
    base_url: str = "http://localhost:5000",
    send_fn: Optional[Callable[[str, str, str, str], bool]] = None,
    now: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Sends the weekly aggregated coordinator digest once per ISO week per
    subscribed recipient. Failures on individual recipients are logged and
    recorded without blocking deliveries to other recipients.
    """
    _require_admin_or_coordinator(actor_role)
    ref_now = _resolve_now(now)
    week_key = compute_iso_week_key(ref_now)
    settings = get_digest_settings(db_path=db_path)

    if not settings["enabled"] and not force:
        return {
            "week_key": week_key,
            "dispatched": False,
            "reason": "disabled",
            "sent_count": 0,
            "skipped_count": 0,
            "failed_count": 0,
            "results": [],
        }

    expected_weekday = DAY_INDEX_BY_NAME.get(settings["day_of_week"], 0)
    if respect_schedule and not force and ref_now.weekday() != expected_weekday:
        return {
            "week_key": week_key,
            "dispatched": False,
            "reason": "not_scheduled_day",
            "scheduled_day": settings["day_of_week"],
            "sent_count": 0,
            "skipped_count": 0,
            "failed_count": 0,
            "results": [],
        }

    metrics = compute_weekly_digest_metrics(now=ref_now, db_path=db_path)
    sender = send_fn or _default_send_email
    recipients = [r for r in list_digest_recipients(db_path=db_path) if r["subscribed"]]

    sent_count = 0
    skipped_count = 0
    failed_count = 0
    results: List[Dict[str, Any]] = []
    clean_base = (base_url or "http://localhost:5000").rstrip("/")

    conn = _get_db_connection(db_path)
    try:
        for rec in recipients:
            email = rec["email"]
            existing_sent = conn.execute(
                """
                SELECT id FROM weekly_digest_deliveries
                WHERE week_key = ? AND recipient_email = ? AND status = 'sent'
                """,
                (week_key, email),
            ).fetchone()
            if existing_sent:
                skipped_count += 1
                results.append({"email": email, "status": "skipped_already_sent"})
                continue

            unsub_url = f"{clean_base}/api/admin/weekly-digest/unsubscribe?token={rec['unsubscribe_token']}"
            subject, html_doc, plain_text = render_weekly_digest_email(
                metrics,
                unsubscribe_url=unsub_url,
            )

            attempted_at = utc_now().isoformat()
            delivery_id = f"wdd_{uuid.uuid4().hex[:12]}"
            err_msg = ""
            ok = False
            try:
                ok = bool(sender(email, subject, html_doc, plain_text))
                if not ok:
                    err_msg = "Email transport returned False"
            except Exception as exc:
                err_msg = _clean_text(str(exc), 300) or exc.__class__.__name__
                logger.error(f"Weekly digest send failed for {email}: {err_msg}")
                ok = False

            if ok:
                try:
                    with conn:
                        conn.execute(
                            """
                            INSERT INTO weekly_digest_deliveries (
                                id, week_key, recipient_email, status, error_message,
                                metrics_json, attempted_at, sent_at
                            ) VALUES (?, ?, ?, 'sent', '', ?, ?, ?)
                            """,
                            (
                                delivery_id,
                                week_key,
                                email,
                                json.dumps(metrics),
                                attempted_at,
                                attempted_at,
                            ),
                        )
                    sent_count += 1
                    results.append({"email": email, "status": "sent", "delivery_id": delivery_id})
                except sqlite3.IntegrityError:
                    skipped_count += 1
                    results.append({"email": email, "status": "skipped_already_sent"})
            else:
                if not err_msg:
                    err_msg = "Delivery failed"
                logger.error(f"Recording weekly digest failure for {email}: {err_msg}")
                with conn:
                    conn.execute(
                        """
                        INSERT INTO weekly_digest_deliveries (
                            id, week_key, recipient_email, status, error_message,
                            metrics_json, attempted_at, sent_at
                        ) VALUES (?, ?, ?, 'failed', ?, ?, ?, NULL)
                        """,
                        (
                            delivery_id,
                            week_key,
                            email,
                            err_msg,
                            json.dumps(metrics),
                            attempted_at,
                        ),
                    )
                failed_count += 1
                results.append({"email": email, "status": "failed", "error": err_msg, "delivery_id": delivery_id})
    finally:
        conn.close()

    return {
        "week_key": week_key,
        "dispatched": True,
        "metrics": metrics,
        "sent_count": sent_count,
        "skipped_count": skipped_count,
        "failed_count": failed_count,
        "results": results,
    }


def get_digest_delivery_logs(
    *,
    week_key: Optional[str] = None,
    limit: int = 50,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    safe_limit = max(1, min(int(limit or 50), 200))
    conn = _get_db_connection(db_path)
    try:
        if week_key:
            rows = conn.execute(
                """
                SELECT * FROM weekly_digest_deliveries
                WHERE week_key = ?
                ORDER BY attempted_at DESC
                LIMIT ?
                """,
                (_clean_text(week_key, 24), safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM weekly_digest_deliveries
                ORDER BY attempted_at DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
    finally:
        conn.close()

    return [
        {
            "id": r["id"],
            "week_key": r["week_key"],
            "recipient_email": r["recipient_email"],
            "status": r["status"],
            "error_message": r["error_message"] or "",
            "attempted_at": r["attempted_at"],
            "sent_at": r["sent_at"],
        }
        for r in rows
    ]
