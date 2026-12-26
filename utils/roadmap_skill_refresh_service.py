"""
Roadmap Skill Practice, Confidence & Spaced Refresh Scheduler (#2327).
======================================================================
Tracks each roadmap skill's ``last_practised_date`` and ``confidence_rating``
(1-5), computes a deterministic spaced refresh schedule using intervals
``(1, 3, 7, 14)`` days, surfaces what needs refreshing today (including overdue
skills from missed days), attaches refresh metadata to roadmap weeks, and
dispatches reminders strictly through existing notification channels when the
user has explicitly opted in.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from db.connection import get_connection, transaction
from db.users import get_email_notification_preferences, get_user_by_id
from utils.sql_safety import placeholder_list

logger = logging.getLogger(__name__)

SPACED_INTERVAL_DAYS: Tuple[int, ...] = (1, 3, 7, 14)
MIN_CONFIDENCE_RATING = 1
MAX_CONFIDENCE_RATING = 5
_MAX_SKILL_LEN = 120
_MAX_NOTES_LEN = 500
SKILL_REFRESH_PUSH_CATEGORY = "roadmap_skill_refresh"

CONFIDENCE_LABELS: Dict[int, str] = {
    1: "Very Shaky",
    2: "Needs Review",
    3: "Moderate",
    4: "Confident",
    5: "Strong",
}


class SkillRefreshValidationError(ValueError):
    """Raised when skill refresh payload fields fail validation."""


def canonical_skill_key(skill_name: Any) -> str:
    """Normalizes a skill label into a stable lookup key."""
    cleaned = re.sub(r"\s+", " ", str(skill_name or "")).strip().lower()
    return cleaned


def clean_skill_name(skill_name: Any) -> str:
    """Normalizes whitespace and validates length for a roadmap skill name."""
    cleaned = re.sub(r"\s+", " ", str(skill_name or "")).strip()
    if not cleaned:
        raise SkillRefreshValidationError("skill_name is required.")
    if len(cleaned) > _MAX_SKILL_LEN:
        raise SkillRefreshValidationError(
            f"skill_name must be at most {_MAX_SKILL_LEN} characters."
        )
    return cleaned


def validate_confidence_rating(rating: Any) -> int:
    """Validates integer confidence rating in [1, 5], rejecting booleans."""
    if isinstance(rating, bool) or rating is None:
        raise SkillRefreshValidationError("confidence_rating must be an integer between 1 and 5.")
    try:
        parsed = int(rating)
    except (TypeError, ValueError) as exc:
        raise SkillRefreshValidationError("confidence_rating must be an integer between 1 and 5.") from exc
    if parsed < MIN_CONFIDENCE_RATING or parsed > MAX_CONFIDENCE_RATING:
        raise SkillRefreshValidationError("confidence_rating must be between 1 and 5.")
    return parsed


def parse_iso_date(value: Any, *, default_today: Optional[date] = None) -> date:
    """Parses a `date`, `datetime`, or `YYYY-MM-DD` / ISO-8601 string into `date`."""
    if value is None or str(value).strip() == "":
        return default_today if default_today is not None else datetime.now(timezone.utc).date()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    if len(raw) >= 10:
        candidate = raw[:10]
        try:
            return date.fromisoformat(candidate)
        except ValueError as exc:
            raise SkillRefreshValidationError(
                f"Invalid date '{raw}'. Expected YYYY-MM-DD format."
            ) from exc
    raise SkillRefreshValidationError(f"Invalid date '{raw}'. Expected YYYY-MM-DD format.")


def compute_next_schedule(
    *,
    confidence_rating: int,
    practised_date: date,
    previous_interval_index: Optional[int] = None,
    previous_interval_days: Optional[int] = None,
    previous_next_review_date: Optional[date] = None,
    intervals: Sequence[int] = SPACED_INTERVAL_DAYS,
) -> Dict[str, Any]:
    """
    Computes the next ``(interval_index, interval_days, next_review_date)`` step
    along ``intervals`` (default ``(1, 3, 7, 14)`` days):

    - First practice (``previous_interval_index is None``):
      - Confidence 1-3 -> step 0 (1 day)
      - Confidence 4   -> step 1 (3 days)
      - Confidence 5   -> step 2 (7 days)
    - Subsequent practice:
      - Confidence <= 2 -> resets to step 0 (1 day)
      - Confidence == 3 -> holds current step, or steps back 1 level when severely
        overdue (``days_overdue >= previous_interval_days``)
      - Confidence >= 4 -> advances 1 step up to ``len(intervals) - 1`` (14 days max)
    """
    rating = validate_confidence_rating(confidence_rating)
    schedule = tuple(max(1, int(d)) for d in intervals)
    if not schedule:
        schedule = SPACED_INTERVAL_DAYS
    max_idx = len(schedule) - 1

    days_overdue = 0
    if previous_next_review_date is not None:
        days_overdue = max(0, (practised_date - previous_next_review_date).days)

    if previous_interval_index is None:
        if rating <= 3:
            next_idx = 0
        elif rating == 4:
            next_idx = min(1, max_idx)
        else:
            next_idx = min(2, max_idx)
    else:
        cur_idx = max(0, min(int(previous_interval_index), max_idx))
        prev_days = (
            int(previous_interval_days)
            if previous_interval_days is not None
            else schedule[cur_idx]
        )
        if rating <= 2:
            next_idx = 0
        elif rating == 3:
            if days_overdue >= prev_days and cur_idx > 0:
                next_idx = cur_idx - 1
            else:
                next_idx = cur_idx
        else:
            next_idx = min(cur_idx + 1, max_idx)

    next_days = schedule[next_idx]
    next_review = practised_date + timedelta(days=next_days)
    return {
        "interval_index": next_idx,
        "interval_days": next_days,
        "next_review_date": next_review.isoformat(),
        "prior_days_overdue": days_overdue,
    }


def evaluate_skill_refresh_state(
    *,
    skill_name: str,
    last_practised_date: str,
    confidence_rating: int,
    next_review_date: str,
    interval_days: int,
    interval_index: int = 0,
    practice_count: int = 1,
    notes: str = "",
    last_reminded_date: Optional[str] = None,
    reference_date: Optional[Any] = None,
) -> Dict[str, Any]:
    """Evaluates whether a stored skill is due today, overdue (missed days), or fresh."""
    ref_dt = parse_iso_date(reference_date)
    practised_dt = parse_iso_date(last_practised_date, default_today=ref_dt)
    next_dt = parse_iso_date(next_review_date, default_today=ref_dt)
    rating = validate_confidence_rating(confidence_rating)

    raw_since = (ref_dt - practised_dt).days
    days_since = max(0, raw_since)
    days_overdue = (ref_dt - next_dt).days
    missed_days = max(0, days_overdue)
    due_in_days = max(0, -days_overdue)
    is_due = days_overdue >= 0

    if days_overdue > 0:
        status = "overdue"
    elif days_overdue == 0:
        status = "due_today"
    else:
        status = "fresh"

    # Lower confidence + more missed days -> higher urgency priority
    priority_score = (missed_days * 10) + ((MAX_CONFIDENCE_RATING + 1 - rating) * 8) + (5 if is_due else 0)

    return {
        "skill_name": skill_name,
        "skill_key": canonical_skill_key(skill_name),
        "last_practised_date": practised_dt.isoformat(),
        "confidence_rating": rating,
        "confidence_label": CONFIDENCE_LABELS.get(rating, "Moderate"),
        "interval_index": int(interval_index),
        "interval_days": int(interval_days),
        "next_review_date": next_dt.isoformat(),
        "practice_count": max(1, int(practice_count or 1)),
        "days_since_practised": days_since,
        "days_overdue": days_overdue,
        "missed_days": missed_days,
        "due_in_days": due_in_days,
        "is_due": is_due,
        "status": status,
        "priority_score": priority_score,
        "notes": notes or "",
        "last_reminded_date": last_reminded_date,
    }


def ensure_roadmap_skill_practice_schema(conn: Optional[sqlite3.Connection] = None) -> None:
    """Idempotently creates ``roadmap_skill_practice`` table and index."""
    if conn is None:
        with get_connection() as managed_conn:
            ensure_roadmap_skill_practice_schema(managed_conn)
        return

    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS roadmap_skill_practice (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            skill_name TEXT NOT NULL,
            skill_key TEXT NOT NULL,
            last_practised_date TEXT NOT NULL,
            confidence_rating INTEGER NOT NULL DEFAULT 3,
            interval_index INTEGER NOT NULL DEFAULT 0,
            interval_days INTEGER NOT NULL DEFAULT 1,
            next_review_date TEXT NOT NULL,
            practice_count INTEGER NOT NULL DEFAULT 1,
            last_reminded_date TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(student_id, skill_key)
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_roadmap_skill_practice_student "
        "ON roadmap_skill_practice(student_id, next_review_date ASC)"
    )
    conn.commit()


def record_skill_practice(
    *,
    student_id: str,
    skill_name: str,
    confidence_rating: Any,
    practised_date: Optional[Any] = None,
    notes: str = "",
    intervals: Sequence[int] = SPACED_INTERVAL_DAYS,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Stores or updates a roadmap skill's ``last_practised_date`` and ``confidence_rating``,
    advancing/resetting its spaced refresh interval (1, 3, 7, 14 days).
    """
    sid = str(student_id or "").strip()
    if not sid:
        raise SkillRefreshValidationError("student_id is required.")

    display_name = clean_skill_name(skill_name)
    skill_key = canonical_skill_key(display_name)
    rating = validate_confidence_rating(confidence_rating)
    practised_dt = parse_iso_date(practised_date)
    clean_notes = re.sub(r"\s+", " ", str(notes or "")).strip()[:_MAX_NOTES_LEN]

    with transaction(db_path) as cursor:
        ensure_roadmap_skill_practice_schema(cursor.connection)
        cursor.execute(
            """
            SELECT id, interval_index, interval_days, next_review_date, practice_count
            FROM roadmap_skill_practice
            WHERE student_id = ? AND skill_key = ?
            """,
            (sid, skill_key),
        )
        existing = cursor.fetchone()

        prev_idx: Optional[int] = None
        prev_days: Optional[int] = None
        prev_next_dt: Optional[date] = None
        practice_count = 1
        row_id = f"rsk_{uuid.uuid4().hex[:12]}"

        if existing is not None:
            ex = dict(existing)
            row_id = str(ex["id"])
            prev_idx = int(ex["interval_index"])
            prev_days = int(ex["interval_days"])
            prev_next_dt = parse_iso_date(ex["next_review_date"], default_today=practised_dt)
            practice_count = int(ex["practice_count"] or 0) + 1

        sched = compute_next_schedule(
            confidence_rating=rating,
            practised_date=practised_dt,
            previous_interval_index=prev_idx,
            previous_interval_days=prev_days,
            previous_next_review_date=prev_next_dt,
            intervals=intervals,
        )

        cursor.execute(
            """
            INSERT INTO roadmap_skill_practice (
                id, student_id, skill_name, skill_key, last_practised_date,
                confidence_rating, interval_index, interval_days, next_review_date,
                practice_count, last_reminded_date, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT(student_id, skill_key) DO UPDATE SET
                skill_name = excluded.skill_name,
                last_practised_date = excluded.last_practised_date,
                confidence_rating = excluded.confidence_rating,
                interval_index = excluded.interval_index,
                interval_days = excluded.interval_days,
                next_review_date = excluded.next_review_date,
                practice_count = excluded.practice_count,
                last_reminded_date = NULL,
                notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE roadmap_skill_practice.notes END,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                row_id,
                sid,
                display_name,
                skill_key,
                practised_dt.isoformat(),
                rating,
                sched["interval_index"],
                sched["interval_days"],
                sched["next_review_date"],
                practice_count,
                clean_notes,
            ),
        )

    evaluated = evaluate_skill_refresh_state(
        skill_name=display_name,
        last_practised_date=practised_dt.isoformat(),
        confidence_rating=rating,
        next_review_date=sched["next_review_date"],
        interval_days=sched["interval_days"],
        interval_index=sched["interval_index"],
        practice_count=practice_count,
        notes=clean_notes,
        reference_date=practised_dt,
    )
    evaluated["id"] = row_id
    return evaluated


def list_student_skill_practices(
    student_id: str,
    *,
    reference_date: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Lists all recorded roadmap skill practice entries for ``student_id``."""
    sid = str(student_id or "").strip()
    if not sid:
        return []

    ref_dt = parse_iso_date(reference_date)
    with get_connection(db_path) as conn:
        ensure_roadmap_skill_practice_schema(conn)
        rows = conn.execute(
            """
            SELECT * FROM roadmap_skill_practice
            WHERE student_id = ?
            ORDER BY next_review_date ASC, confidence_rating ASC, skill_name ASC
            """,
            (sid,),
        ).fetchall()

    items: List[Dict[str, Any]] = []
    for row in rows:
        rec = dict(row)
        item = evaluate_skill_refresh_state(
            skill_name=str(rec["skill_name"]),
            last_practised_date=str(rec["last_practised_date"]),
            confidence_rating=int(rec["confidence_rating"]),
            next_review_date=str(rec["next_review_date"]),
            interval_days=int(rec["interval_days"]),
            interval_index=int(rec["interval_index"]),
            practice_count=int(rec.get("practice_count") or 1),
            notes=str(rec.get("notes") or ""),
            last_reminded_date=rec.get("last_reminded_date"),
            reference_date=ref_dt,
        )
        item["id"] = str(rec["id"])
        items.append(item)
    return items


def get_today_refresh_proposal(
    student_id: str,
    *,
    roadmap_skills: Optional[Iterable[str]] = None,
    reference_date: Optional[Any] = None,
    max_items: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Returns today's spaced refresh proposal:
    - ``due_today``: due & overdue practised skills ordered by missed days & low confidence
    - ``upcoming``: practised skills not yet due
    - ``unpractised``: roadmap skills with no practice entry yet
    - ``by_skill_key``: lookup map keyed by canonical skill key
    """
    ref_dt = parse_iso_date(reference_date)
    tracked = list_student_skill_practices(
        student_id,
        reference_date=ref_dt,
        db_path=db_path,
    )

    due_items = [item for item in tracked if item["is_due"]]
    due_items.sort(
        key=lambda item: (
            -item["missed_days"],
            item["confidence_rating"],
            -item["days_since_practised"],
            item["skill_name"].lower(),
        )
    )
    if max_items is not None and max_items > 0:
        proposed = due_items[:max_items]
    else:
        proposed = due_items

    upcoming_items = [item for item in tracked if not item["is_due"]]
    upcoming_items.sort(
        key=lambda item: (item["due_in_days"], item["confidence_rating"], item["skill_name"].lower())
    )

    by_key: Dict[str, Dict[str, Any]] = {item["skill_key"]: item for item in tracked}
    unpractised: List[str] = []
    seen_unpractised: set = set()
    for raw_skill in (roadmap_skills or []):
        name = re.sub(r"\s+", " ", str(raw_skill or "")).strip()
        key = canonical_skill_key(name)
        if not name or not key:
            continue
        if key not in by_key and key not in seen_unpractised:
            seen_unpractised.add(key)
            unpractised.append(name)

    overdue_count = sum(1 for item in due_items if item["status"] == "overdue")
    due_today_only_count = sum(1 for item in due_items if item["status"] == "due_today")

    return {
        "student_id": str(student_id or "").strip(),
        "reference_date": ref_dt.isoformat(),
        "intervals_days": list(SPACED_INTERVAL_DAYS),
        "due_today": proposed,
        "total_due": len(due_items),
        "overdue_count": overdue_count,
        "due_today_count": due_today_only_count,
        "upcoming": upcoming_items,
        "fresh_count": len(upcoming_items),
        "unpractised_skills": unpractised,
        "unpractised_count": len(unpractised),
        "tracked_count": len(tracked),
        "tracked_skills": tracked,
        "by_skill_key": by_key,
    }


def attach_skill_refresh_to_roadmap(
    roadmap_plan: Optional[List[Dict[str, Any]]],
    student_id: str,
    *,
    reference_date: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Attaches spaced refresh metadata (``last_practised_date``, ``confidence_rating``,
    ``next_review_date``, ``missed_days``, ``is_due``, ``refresh_status``) onto each
    week's ``skill_statuses`` list and returns the student's refresh proposal summary.
    """
    roadmap_skills: List[str] = []
    if isinstance(roadmap_plan, list):
        for wk in roadmap_plan:
            if isinstance(wk, dict) and isinstance(wk.get("skills"), list):
                for s in wk["skills"]:
                    if str(s or "").strip():
                        roadmap_skills.append(str(s).strip())

    proposal = get_today_refresh_proposal(
        student_id,
        roadmap_skills=roadmap_skills,
        reference_date=reference_date,
        db_path=db_path,
    )
    by_key = proposal["by_skill_key"]

    if isinstance(roadmap_plan, list):
        for week in roadmap_plan:
            if not isinstance(week, dict):
                continue
            raw_skills = week.get("skills") if isinstance(week.get("skills"), list) else []
            existing_statuses = week.get("skill_statuses")
            status_map: Dict[str, Dict[str, Any]] = {}
            if isinstance(existing_statuses, list):
                for entry in existing_statuses:
                    if isinstance(entry, dict) and entry.get("skill"):
                        status_map[canonical_skill_key(entry["skill"])] = entry

            updated_statuses: List[Dict[str, Any]] = []
            seen_keys = set()
            for raw_skill in raw_skills:
                skill_name = str(raw_skill or "").strip()
                key = canonical_skill_key(skill_name)
                if not skill_name or key in seen_keys:
                    continue
                seen_keys.add(key)

                entry = dict(
                    status_map.get(
                        key,
                        {
                            "skill": skill_name,
                            "status": "unlinked",
                            "max_progress_pct": 0,
                            "completed_count": 0,
                            "total_courses": 0,
                            "completed_courses": [],
                        },
                    )
                )
                practice = by_key.get(key)
                if practice:
                    entry.update(
                        {
                            "last_practised_date": practice["last_practised_date"],
                            "confidence_rating": practice["confidence_rating"],
                            "confidence_label": practice["confidence_label"],
                            "interval_days": practice["interval_days"],
                            "next_review_date": practice["next_review_date"],
                            "days_since_practised": practice["days_since_practised"],
                            "missed_days": practice["missed_days"],
                            "is_due": practice["is_due"],
                            "refresh_status": practice["status"],
                        }
                    )
                else:
                    entry.update(
                        {
                            "last_practised_date": None,
                            "confidence_rating": None,
                            "confidence_label": None,
                            "interval_days": None,
                            "next_review_date": None,
                            "days_since_practised": None,
                            "missed_days": 0,
                            "is_due": False,
                            "refresh_status": "unpractised",
                        }
                    )
                updated_statuses.append(entry)
            week["skill_statuses"] = updated_statuses

    return proposal


def dispatch_skill_refresh_reminders(
    *,
    student_id: Optional[str] = None,
    reference_date: Optional[Any] = None,
    email_service: Optional[Any] = None,
    push_sender: Optional[Callable[..., Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Sends spaced skill refresh reminders via existing channels (**Email** via
    ``EmailNotificationService`` and **Web Push** via ``web_push_service``) strictly
    when the user has explicitly opted in (``notify_skill_refresh=True`` plus the
    corresponding channel flag ``email_enabled`` or ``push_enabled``).
    """
    from utils.email_service import EmailNotificationService
    from utils.web_push_service import build_safe_push_payload, get_push_preferences, send_push_to_user

    ref_dt = parse_iso_date(reference_date)
    ref_iso = ref_dt.isoformat()
    email_svc = email_service or EmailNotificationService()

    with get_connection(db_path) as conn:
        ensure_roadmap_skill_practice_schema(conn)
        if student_id:
            target_students = [str(student_id).strip()]
        else:
            rows = conn.execute(
                "SELECT DISTINCT student_id FROM roadmap_skill_practice WHERE next_review_date <= ?",
                (ref_iso,),
            ).fetchall()
            target_students = [str(r[0]) for r in rows if str(r[0]).strip()]

    sent_email_count = 0
    sent_push_count = 0
    skipped_not_opted_in = 0
    skipped_already_reminded = 0
    skipped_no_due_skills = 0
    details: List[Dict[str, Any]] = []

    for sid in target_students:
        proposal = get_today_refresh_proposal(sid, reference_date=ref_dt, db_path=db_path)
        due_skills = proposal["due_today"]
        if not due_skills:
            skipped_no_due_skills += 1
            details.append({"student_id": sid, "status": "skipped", "reason": "no_due_skills"})
            continue

        unreminded = [
            item for item in due_skills if item.get("last_reminded_date") != ref_iso
        ]
        if not unreminded:
            skipped_already_reminded += 1
            details.append({"student_id": sid, "status": "skipped", "reason": "already_reminded_today"})
            continue

        email_prefs = get_email_notification_preferences(sid)
        opted_in_refresh = bool(email_prefs.get("notify_skill_refresh", False))
        email_channel_on = opted_in_refresh and bool(email_prefs.get("email_enabled", True))

        with get_connection(db_path) as conn:
            push_prefs = get_push_preferences(sid, conn=conn)
        push_channel_on = opted_in_refresh and bool(push_prefs.get("push_enabled", False))

        if not email_channel_on and not push_channel_on:
            skipped_not_opted_in += 1
            details.append({"student_id": sid, "status": "skipped", "reason": "not_opted_in"})
            continue

        delivered_channels: List[str] = []

        if email_channel_on:
            user_info = get_user_by_id(sid)
            recipient_email = str(
                email_prefs.get("email") or (user_info and user_info.get("email")) or ""
            ).strip()
            student_name = str((user_info and user_info.get("name")) or sid)
            if recipient_email and "@" in recipient_email:
                try:
                    from utils.notification_policy_service import evaluate_notification_delivery

                    policy_res = evaluate_notification_delivery(
                        sid,
                        category="streak_reminders",
                        channel="email",
                        defer_payload={"due_skills_count": len(unreminded), "reference_date": ref_iso},
                        db_path=db_path,
                    )
                    if not policy_res["allowed"]:
                        ok = False
                    else:
                        ok = email_svc.send_skill_refresh_reminder_email(
                            recipient_email=recipient_email,
                            student_name=student_name,
                            due_skills=unreminded,
                            reference_date=ref_iso,
                            locale=email_prefs.get("output_language", "en"),
                        )
                    if ok:
                        sent_email_count += 1
                        delivered_channels.append("email")
                except Exception as exc:
                    logger.warning("Skill refresh email send failed for %s: %s", sid, exc)

        if push_channel_on:
            try:
                push_payload = build_safe_push_payload(
                    event_type="skill_refresh_reminder",
                    days_remaining=len(unreminded),
                    target_url="/",
                )
                with get_connection(db_path) as conn:
                    push_res = send_push_to_user(
                        user_id=sid,
                        payload=push_payload,
                        category=SKILL_REFRESH_PUSH_CATEGORY,
                        now_dt=datetime(ref_dt.year, ref_dt.month, ref_dt.day, 10, 0, tzinfo=timezone.utc),
                        push_sender=push_sender,
                        conn=conn,
                    )
                if push_res.get("sent_count", 0) > 0:
                    sent_push_count += 1
                    delivered_channels.append("web_push")
            except Exception as exc:
                logger.warning("Skill refresh push send failed for %s: %s", sid, exc)

        if delivered_channels:
            skill_keys = [item["skill_key"] for item in unreminded]
            with transaction(db_path) as cursor:
                placeholders = placeholder_list(len(skill_keys))
                cursor.execute(
                    f"UPDATE roadmap_skill_practice SET last_reminded_date = ? "
                    f"WHERE student_id = ? AND skill_key IN ({placeholders})",
                    [ref_iso, sid] + skill_keys,
                )
            details.append(
                {
                    "student_id": sid,
                    "status": "sent",
                    "channels": delivered_channels,
                    "skill_count": len(unreminded),
                }
            )
        else:
            details.append(
                {
                    "student_id": sid,
                    "status": "skipped",
                    "reason": "no_reachable_channel_target",
                }
            )

    return {
        "reference_date": ref_iso,
        "checked_students": len(target_students),
        "sent_email_count": sent_email_count,
        "sent_push_count": sent_push_count,
        "skipped_not_opted_in": skipped_not_opted_in,
        "skipped_already_reminded": skipped_already_reminded,
        "skipped_no_due_skills": skipped_no_due_skills,
        "details": details,
    }
