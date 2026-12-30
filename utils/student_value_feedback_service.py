"""Student Value Feedback & Platform Improvement Service.

Provides privacy-by-design persistence, ownership enforcement, recommendation
issue reporting, maintainer analytics, and deterministic theme aggregation
across SQLite and PostgreSQL backends.

Privacy guarantees:
- Only stores relational activity identifiers, controlled taxonomies, and
  bounded PII-redacted optional notes.
- Never stores resume content, uploaded files, AI prompts, extracted profiles,
  or full analysis/application records.
- Reuses ``utils.section_feedback.sanitize_short_reason`` for PII redaction.
- Soft-deleted feedback scrubs optional text and is excluded from all student
  views, KPIs, trends, and theme counts.
- Aggregate admin endpoints never expose student IDs, emails, or raw comments,
  and free-text-derived themes enforce a minimum response threshold.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from db.connection import create_connection, is_integrity_error
from utils.section_feedback import EMAIL_RE, PHONE_RE
from utils.utc_datetime import utc_now_iso

logger = logging.getLogger(__name__)

MAX_ACTIVITY_ID_LENGTH = 128
MAX_REFERENCE_LENGTH = 128
MAX_TEXT_LENGTH = 500
MAX_ADMIN_NOTE_LENGTH = 500
DEFAULT_MIN_THEME_THRESHOLD = 3
DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 200

ACTIVITY_TYPES: Dict[str, str] = {
    "resume_analysis": "Resume Analysis",
    "interview_evaluation": "AI Interview Evaluation",
    "interview_practice": "Interview Practice",
    "roadmap_generation": "Study Roadmap Generation",
    "roadmap_task": "Roadmap Task Completion",
    "skill_gap": "Skill-Gap Recommendations",
    "job_recommendation": "Job & Internship Recommendations",
    "application_workflow": "Application Workflow",
    "placement_progress": "Placement Progress Tracker",
}

UP_FOLLOW_UP_CATEGORIES: Dict[str, str] = {
    "clear_useful": "Clear and useful recommendations",
    "personalized_guidance": "Personalized preparation guidance",
    "skill_gap_clarity": "Better understanding of skill gaps",
    "time_saving": "Time-saving suggestions",
    "interview_prep": "Better interview preparation",
    "other": "Other",
}

DOWN_FOLLOW_UP_CATEGORIES: Dict[str, str] = {
    "confusing": "Recommendation was confusing",
    "inaccurate": "Recommendation was inaccurate",
    "irrelevant": "Recommendation was irrelevant",
    "too_difficult": "Too difficult to implement",
    "missing_info": "Missing important information",
    "technical_problem": "Technical problem",
    "other": "Other",
}

REPORT_ISSUE_CATEGORIES: Dict[str, str] = {
    "incorrect": "Incorrect recommendation",
    "confusing": "Confusing explanation",
    "irrelevant": "Irrelevant recommendation",
    "outdated": "Outdated information",
    "unrealistic": "Unrealistic recommendation",
    "missing_context": "Missing context",
    "other": "Other",
}

REPORT_STATUSES: Dict[str, str] = {
    "pending": "Pending",
    "under_review": "Under Review",
    "resolved": "Resolved",
    "dismissed": "Dismissed",
}

VALID_RATINGS = frozenset({"up", "down"})
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Deterministic keyword rules for free-text comment theme clustering
_KEYWORD_THEMES: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("confusing_recommendations", "Confusing Recommendations", ("confusing", "unclear", "vague", "hard to understand")),
    ("impractical_roadmap", "Impractical Roadmap Tasks", ("roadmap", "schedule", "unrealistic", "too much", "timeline")),
    ("skill_gap_accuracy", "Incorrect Skill Gap Suggestions", ("skill gap", "missing skill", "already know", "wrong skill")),
    ("interview_depth", "Interview Feedback Not Detailed Enough", ("interview", "detail", "generic feedback", "rubric")),
    ("application_workflow", "Application Workflow Problems", ("application", "tracker", "button", "save", "submit", "error")),
    ("job_relevance", "Irrelevant Job Matches", ("job match", "irrelevant", "location", "fresher", "intern")),
)

# Maps activity types to owning tables for optional cross-user relational check
_OWNERSHIP_TABLE_MAP: Dict[str, Tuple[str, str]] = {
    "resume_analysis": ("analyses", "student_id"),
    "roadmap_generation": ("analyses", "student_id"),
    "roadmap_task": ("analyses", "student_id"),
    "skill_gap": ("analyses", "student_id"),
    "job_recommendation": ("analyses", "student_id"),
    "application_workflow": ("job_applications", "student_id"),
}

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.:/\-]+$")


class StudentFeedbackError(Exception):
    """Domain validation or authorization error for student value feedback."""

    def __init__(self, message: str, code: str = "validation_error", status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


def _sanitize_bounded_text(raw: Any, max_len: int = MAX_TEXT_LENGTH) -> Optional[str]:
    """Normalize whitespace, redact emails/phones across full text, and cap length."""
    if raw is None:
        return None
    text = " ".join(str(raw).strip().split())
    if not text:
        return None
    text = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = PHONE_RE.sub("[REDACTED_PHONE]", text)
    return text[:max_len] or None


def _validate_activity_type(activity_type: Any) -> str:
    clean = str(activity_type or "").strip().lower()
    if clean not in ACTIVITY_TYPES:
        raise StudentFeedbackError(
            f"Invalid activity_type. Allowed: {', '.join(sorted(ACTIVITY_TYPES.keys()))}."
        )
    return clean


def _validate_ref_id(value: Any, field_name: str, max_len: int = MAX_ACTIVITY_ID_LENGTH) -> str:
    clean = str(value or "").strip()
    if not clean:
        raise StudentFeedbackError(f"{field_name} is required.")
    if len(clean) > max_len or not _SAFE_ID_RE.match(clean):
        raise StudentFeedbackError(
            f"{field_name} must be 1-{max_len} safe identifier characters."
        )
    return clean


def _validate_rating(rating: Any) -> str:
    clean = str(rating or "").strip().lower()
    if clean not in VALID_RATINGS:
        raise StudentFeedbackError("rating must be either 'up' or 'down'.")
    return clean


def _validate_follow_up_category(rating: str, category: Any) -> Optional[str]:
    if category is None or str(category).strip() == "":
        return None
    clean = str(category).strip().lower()
    allowed = UP_FOLLOW_UP_CATEGORIES if rating == "up" else DOWN_FOLLOW_UP_CATEGORIES
    if clean not in allowed:
        raise StudentFeedbackError(
            f"Invalid follow_up_category for '{rating}' rating."
        )
    return clean


def _validate_issue_category(category: Any) -> str:
    clean = str(category or "").strip().lower()
    if clean not in REPORT_ISSUE_CATEGORIES:
        raise StudentFeedbackError(
            f"Invalid issue_category. Allowed: {', '.join(sorted(REPORT_ISSUE_CATEGORIES.keys()))}."
        )
    return clean


def _validate_date_str(value: Optional[str], field_name: str) -> Optional[str]:
    if value is None or str(value).strip() == "":
        return None
    clean = str(value).strip()
    if not DATE_RE.match(clean):
        raise StudentFeedbackError(f"{field_name} must use YYYY-MM-DD format.")
    return clean


def _clamp_limit(limit: Any, default: int = DEFAULT_PAGE_LIMIT) -> int:
    try:
        val = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(MAX_PAGE_LIMIT, val))


def _clamp_offset(offset: Any) -> int:
    try:
        val = int(offset)
    except (TypeError, ValueError):
        return 0
    return max(0, val)


def _open_conn(db_path: Optional[str] = None):
    return create_connection(db_path)


def _verify_activity_ownership(conn: Any, student_id: str, activity_type: str, activity_id: str) -> None:
    """Reject cross-student references when the underlying activity row exists in DB."""
    if activity_type in _OWNERSHIP_TABLE_MAP:
        table, owner_col = _OWNERSHIP_TABLE_MAP[activity_type]
        try:
            row = conn.execute(
                f"SELECT {owner_col} FROM {table} WHERE id = ?",
                (activity_id,),
            ).fetchone()
        except Exception:
            return
        if row is not None:
            owner = str(row[owner_col] or "").strip()
            if owner and owner != "default_student" and owner != student_id:
                raise StudentFeedbackError(
                    "You do not have permission to reference another student's activity.",
                    code="forbidden",
                    status_code=403,
                )
    elif activity_type in {"interview_evaluation", "interview_practice"}:
        try:
            row = conn.execute(
                "SELECT a.student_id FROM interviews i "
                "JOIN analyses a ON a.id = i.analysis_id WHERE i.id = ?",
                (activity_id,),
            ).fetchone()
        except Exception:
            return
        if row is not None:
            owner = str(row["student_id"] or "").strip()
            if owner and owner != "default_student" and owner != student_id:
                raise StudentFeedbackError(
                    "You do not have permission to reference another student's interview.",
                    code="forbidden",
                    status_code=403,
                )


def _serialize_feedback_row(row: Any) -> Dict[str, Any]:
    rating = row["rating"]
    cat_map = UP_FOLLOW_UP_CATEGORIES if rating == "up" else DOWN_FOLLOW_UP_CATEGORIES
    follow_cat = row["follow_up_category"]
    activity_type = row["activity_type"]
    return {
        "id": row["id"],
        "activity_type": activity_type,
        "activity_label": ACTIVITY_TYPES.get(activity_type, activity_type),
        "activity_id": row["activity_id"],
        "rating": rating,
        "follow_up_category": follow_cat,
        "follow_up_category_label": cat_map.get(follow_cat) if follow_cat else None,
        "follow_up_text": row["follow_up_text"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _serialize_report_row(row: Any, *, include_admin_note: bool = False) -> Dict[str, Any]:
    activity_type = row["activity_type"]
    category = row["issue_category"]
    status = row["status"]
    item: Dict[str, Any] = {
        "id": row["id"],
        "activity_type": activity_type,
        "activity_label": ACTIVITY_TYPES.get(activity_type, activity_type),
        "activity_id": row["activity_id"],
        "recommendation_reference": row["recommendation_reference"],
        "issue_category": category,
        "issue_category_label": REPORT_ISSUE_CATEGORIES.get(category, category),
        "explanation": row["explanation"],
        "status": status,
        "status_label": REPORT_STATUSES.get(status, status),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "resolved_at": row["resolved_at"],
    }
    if include_admin_note:
        item["internal_admin_note"] = row["internal_admin_note"]
    return item


def get_feedback_taxonomy() -> Dict[str, Any]:
    """Return controlled taxonomies for frontend rendering without hardcoded drift."""
    return {
        "activity_types": ACTIVITY_TYPES,
        "follow_up_up": UP_FOLLOW_UP_CATEGORIES,
        "follow_up_down": DOWN_FOLLOW_UP_CATEGORIES,
        "issue_categories": REPORT_ISSUE_CATEGORIES,
        "report_statuses": REPORT_STATUSES,
        "max_text_length": MAX_TEXT_LENGTH,
        "privacy_notice": (
            "Your feedback helps us improve the platform. We do not automatically "
            "attach your resume or private resume content."
        ),
    }


def submit_student_feedback(
    *,
    student_id: str,
    activity_type: Any,
    activity_id: Any,
    rating: Any,
    follow_up_category: Any = None,
    follow_up_text: Any = None,
    db_path: Optional[str] = None,
) -> Tuple[Dict[str, Any], bool]:
    """Create or atomically update a student's feedback for `(activity_type, activity_id)`.

    Returns ``(serialized_record, created_bool)``.
    """
    clean_sid = _validate_ref_id(student_id, "student_id")
    clean_type = _validate_activity_type(activity_type)
    clean_aid = _validate_ref_id(activity_id, "activity_id")
    clean_rating = _validate_rating(rating)
    clean_cat = _validate_follow_up_category(clean_rating, follow_up_category)
    clean_text = _sanitize_bounded_text(follow_up_text, MAX_TEXT_LENGTH)
    now_iso = utc_now_iso()

    conn = _open_conn(db_path)
    try:
        _verify_activity_ownership(conn, clean_sid, clean_type, clean_aid)
        existing = conn.execute(
            """
            SELECT * FROM student_value_feedback
            WHERE student_id = ? AND activity_type = ? AND activity_id = ?
            """,
            (clean_sid, clean_type, clean_aid),
        ).fetchone()

        if existing:
            conn.execute(
                """
                UPDATE student_value_feedback
                SET rating = ?,
                    follow_up_category = ?,
                    follow_up_text = ?,
                    updated_at = ?,
                    deleted_at = NULL
                WHERE id = ? AND student_id = ?
                """,
                (clean_rating, clean_cat, clean_text, now_iso, existing["id"], clean_sid),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM student_value_feedback WHERE id = ? AND student_id = ?",
                (existing["id"], clean_sid),
            ).fetchone()
            return _serialize_feedback_row(updated), False

        fb_id = f"svf_{uuid.uuid4().hex[:12]}"
        try:
            conn.execute(
                """
                INSERT INTO student_value_feedback
                    (id, student_id, activity_type, activity_id, rating,
                     follow_up_category, follow_up_text, created_at, updated_at, deleted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (fb_id, clean_sid, clean_type, clean_aid, clean_rating, clean_cat, clean_text, now_iso, now_iso),
            )
            conn.commit()
        except Exception as exc:
            if not is_integrity_error(exc):
                raise
            # Concurrent duplicate submission -> update existing record owned by student
            conn.rollback()
            row = conn.execute(
                """
                SELECT id FROM student_value_feedback
                WHERE student_id = ? AND activity_type = ? AND activity_id = ?
                """,
                (clean_sid, clean_type, clean_aid),
            ).fetchone()
            if not row:
                raise
            conn.execute(
                """
                UPDATE student_value_feedback
                SET rating = ?, follow_up_category = ?, follow_up_text = ?,
                    updated_at = ?, deleted_at = NULL
                WHERE id = ? AND student_id = ?
                """,
                (clean_rating, clean_cat, clean_text, now_iso, row["id"], clean_sid),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM student_value_feedback WHERE id = ? AND student_id = ?",
                (row["id"], clean_sid),
            ).fetchone()
            return _serialize_feedback_row(updated), False

        created = conn.execute(
            "SELECT * FROM student_value_feedback WHERE id = ? AND student_id = ?",
            (fb_id, clean_sid),
        ).fetchone()
        return _serialize_feedback_row(created), True
    finally:
        conn.close()


def list_student_feedback(
    *,
    student_id: str,
    limit: Any = DEFAULT_PAGE_LIMIT,
    offset: Any = 0,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Return active feedback entries strictly owned by ``student_id``."""
    clean_sid = _validate_ref_id(student_id, "student_id")
    safe_limit = _clamp_limit(limit)
    safe_offset = _clamp_offset(offset)

    conn = _open_conn(db_path)
    try:
        total_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM student_value_feedback
            WHERE student_id = ? AND deleted_at IS NULL
            """,
            (clean_sid,),
        ).fetchone()
        rows = conn.execute(
            """
            SELECT * FROM student_value_feedback
            WHERE student_id = ? AND deleted_at IS NULL
            ORDER BY updated_at DESC, created_at DESC
            LIMIT ? OFFSET ?
            """,
            (clean_sid, safe_limit, safe_offset),
        ).fetchall()
        return {
            "items": [_serialize_feedback_row(r) for r in rows],
            "total": int(total_row["cnt"]) if total_row else 0,
            "limit": safe_limit,
            "offset": safe_offset,
        }
    finally:
        conn.close()


def update_student_feedback(
    *,
    student_id: str,
    feedback_id: str,
    rating: Any = None,
    follow_up_category: Any = ...,
    follow_up_text: Any = ...,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Update a student's own active feedback record. Returns ``None`` if not found/owned."""
    clean_sid = _validate_ref_id(student_id, "student_id")
    clean_fid = _validate_ref_id(feedback_id, "feedback_id")

    conn = _open_conn(db_path)
    try:
        existing = conn.execute(
            """
            SELECT * FROM student_value_feedback
            WHERE id = ? AND student_id = ? AND deleted_at IS NULL
            """,
            (clean_fid, clean_sid),
        ).fetchone()
        if not existing:
            return None

        new_rating = _validate_rating(rating) if rating is not None else existing["rating"]
        if follow_up_category is ...:
            raw_cat = existing["follow_up_category"]
            allowed = UP_FOLLOW_UP_CATEGORIES if new_rating == "up" else DOWN_FOLLOW_UP_CATEGORIES
            new_cat = raw_cat if raw_cat in allowed else None
        else:
            new_cat = _validate_follow_up_category(new_rating, follow_up_category)

        new_text = (
            existing["follow_up_text"]
            if follow_up_text is ...
            else _sanitize_bounded_text(follow_up_text, MAX_TEXT_LENGTH)
        )
        now_iso = utc_now_iso()

        conn.execute(
            """
            UPDATE student_value_feedback
            SET rating = ?, follow_up_category = ?, follow_up_text = ?, updated_at = ?
            WHERE id = ? AND student_id = ? AND deleted_at IS NULL
            """,
            (new_rating, new_cat, new_text, now_iso, clean_fid, clean_sid),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM student_value_feedback WHERE id = ? AND student_id = ?",
            (clean_fid, clean_sid),
        ).fetchone()
        return _serialize_feedback_row(updated)
    finally:
        conn.close()


def delete_student_feedback(
    *,
    student_id: str,
    feedback_id: str,
    db_path: Optional[str] = None,
) -> bool:
    """Soft-delete and scrub optional comment text for a student's feedback record."""
    clean_sid = _validate_ref_id(student_id, "student_id")
    clean_fid = _validate_ref_id(feedback_id, "feedback_id")
    now_iso = utc_now_iso()

    conn = _open_conn(db_path)
    try:
        cur = conn.execute(
            """
            UPDATE student_value_feedback
            SET deleted_at = ?, updated_at = ?, follow_up_category = NULL, follow_up_text = NULL
            WHERE id = ? AND student_id = ? AND deleted_at IS NULL
            """,
            (now_iso, now_iso, clean_fid, clean_sid),
        )
        conn.commit()
        return bool(cur.rowcount and cur.rowcount > 0)
    finally:
        conn.close()


def submit_recommendation_report(
    *,
    student_id: str,
    activity_type: Any,
    activity_id: Any,
    recommendation_reference: Any,
    issue_category: Any,
    explanation: Any = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a confusing-recommendation issue report without copying source content."""
    clean_sid = _validate_ref_id(student_id, "student_id")
    clean_type = _validate_activity_type(activity_type)
    clean_aid = _validate_ref_id(activity_id, "activity_id")
    clean_ref = _validate_ref_id(recommendation_reference, "recommendation_reference", MAX_REFERENCE_LENGTH)
    clean_cat = _validate_issue_category(issue_category)
    clean_exp = _sanitize_bounded_text(explanation, MAX_TEXT_LENGTH)
    now_iso = utc_now_iso()
    report_id = f"rir_{uuid.uuid4().hex[:12]}"

    conn = _open_conn(db_path)
    try:
        _verify_activity_ownership(conn, clean_sid, clean_type, clean_aid)
        conn.execute(
            """
            INSERT INTO recommendation_issue_reports
                (id, student_id, activity_type, activity_id, recommendation_reference,
                 issue_category, explanation, status, internal_admin_note,
                 created_at, updated_at, resolved_at, deleted_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, ?, NULL, NULL)
            """,
            (report_id, clean_sid, clean_type, clean_aid, clean_ref, clean_cat, clean_exp, now_iso, now_iso),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM recommendation_issue_reports WHERE id = ? AND student_id = ?",
            (report_id, clean_sid),
        ).fetchone()
        return _serialize_report_row(row, include_admin_note=False)
    finally:
        conn.close()


def list_student_reports(
    *,
    student_id: str,
    limit: Any = DEFAULT_PAGE_LIMIT,
    offset: Any = 0,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """List personal recommendation reports without exposing internal admin notes."""
    clean_sid = _validate_ref_id(student_id, "student_id")
    safe_limit = _clamp_limit(limit)
    safe_offset = _clamp_offset(offset)

    conn = _open_conn(db_path)
    try:
        total_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM recommendation_issue_reports
            WHERE student_id = ? AND deleted_at IS NULL
            """,
            (clean_sid,),
        ).fetchone()
        rows = conn.execute(
            """
            SELECT * FROM recommendation_issue_reports
            WHERE student_id = ? AND deleted_at IS NULL
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            (clean_sid, safe_limit, safe_offset),
        ).fetchall()
        return {
            "items": [_serialize_report_row(r, include_admin_note=False) for r in rows],
            "total": int(total_row["cnt"]) if total_row else 0,
            "limit": safe_limit,
            "offset": safe_offset,
        }
    finally:
        conn.close()


def delete_student_report(
    *,
    student_id: str,
    report_id: str,
    db_path: Optional[str] = None,
) -> bool:
    """Soft-delete and scrub explanation text for a student's own report."""
    clean_sid = _validate_ref_id(student_id, "student_id")
    clean_rid = _validate_ref_id(report_id, "report_id")
    now_iso = utc_now_iso()

    conn = _open_conn(db_path)
    try:
        cur = conn.execute(
            """
            UPDATE recommendation_issue_reports
            SET deleted_at = ?, updated_at = ?, explanation = NULL
            WHERE id = ? AND student_id = ? AND deleted_at IS NULL
            """,
            (now_iso, now_iso, clean_rid, clean_sid),
        )
        conn.commit()
        return bool(cur.rowcount and cur.rowcount > 0)
    finally:
        conn.close()


def list_admin_reports(
    *,
    status: Optional[str] = None,
    activity_type: Optional[str] = None,
    issue_category: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: Any = DEFAULT_PAGE_LIMIT,
    offset: Any = 0,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """List active recommendation reports for authorized maintainers (no student PII)."""
    clauses = ["deleted_at IS NULL"]
    params: List[Any] = []

    if status and status.strip().lower() not in {"all", ""}:
        st = status.strip().lower()
        if st not in REPORT_STATUSES:
            raise StudentFeedbackError("Invalid report status filter.")
        clauses.append("status = ?")
        params.append(st)

    if activity_type and activity_type.strip().lower() not in {"all", ""}:
        clauses.append("activity_type = ?")
        params.append(_validate_activity_type(activity_type))

    if issue_category and issue_category.strip().lower() not in {"all", ""}:
        clauses.append("issue_category = ?")
        params.append(_validate_issue_category(issue_category))

    s_date = _validate_date_str(start_date, "start_date")
    e_date = _validate_date_str(end_date, "end_date")
    if s_date:
        clauses.append("created_at >= ?")
        params.append(f"{s_date}T00:00:00")
    if e_date:
        clauses.append("created_at <= ?")
        params.append(f"{e_date}T23:59:59.999999")

    where_sql = " AND ".join(clauses)
    safe_limit = _clamp_limit(limit)
    safe_offset = _clamp_offset(offset)

    conn = _open_conn(db_path)
    try:
        total_row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM recommendation_issue_reports WHERE {where_sql}",
            tuple(params),
        ).fetchone()
        rows = conn.execute(
            f"""
            SELECT id, activity_type, activity_id, recommendation_reference,
                   issue_category, explanation, status, internal_admin_note,
                   created_at, updated_at, resolved_at
            FROM recommendation_issue_reports
            WHERE {where_sql}
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            tuple(params) + (safe_limit, safe_offset),
        ).fetchall()
        return {
            "items": [_serialize_report_row(r, include_admin_note=True) for r in rows],
            "total": int(total_row["cnt"]) if total_row else 0,
            "limit": safe_limit,
            "offset": safe_offset,
        }
    finally:
        conn.close()


def update_admin_report_status(
    *,
    report_id: str,
    status: Any,
    internal_admin_note: Any = ...,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Update maintainer review status and optional internal note."""
    clean_rid = _validate_ref_id(report_id, "report_id")
    clean_status = str(status or "").strip().lower()
    if clean_status not in REPORT_STATUSES:
        raise StudentFeedbackError(
            f"Invalid status. Allowed: {', '.join(sorted(REPORT_STATUSES.keys()))}."
        )
    now_iso = utc_now_iso()
    resolved_at = now_iso if clean_status in {"resolved", "dismissed"} else None

    conn = _open_conn(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM recommendation_issue_reports WHERE id = ? AND deleted_at IS NULL",
            (clean_rid,),
        ).fetchone()
        if not existing:
            return None

        new_note = (
            existing["internal_admin_note"]
            if internal_admin_note is ...
            else _sanitize_bounded_text(internal_admin_note, MAX_ADMIN_NOTE_LENGTH)
        )
        conn.execute(
            """
            UPDATE recommendation_issue_reports
            SET status = ?, internal_admin_note = ?, updated_at = ?, resolved_at = ?
            WHERE id = ? AND deleted_at IS NULL
            """,
            (clean_status, new_note, now_iso, resolved_at, clean_rid),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM recommendation_issue_reports WHERE id = ?",
            (clean_rid,),
        ).fetchone()
        return _serialize_report_row(updated, include_admin_note=True)
    finally:
        conn.close()


def _build_filter_clauses(
    *,
    activity_type: Optional[str],
    rating: Optional[str],
    issue_category: Optional[str],
    start_date: Optional[str],
    end_date: Optional[str],
    status: Optional[str],
) -> Tuple[str, List[Any], str, List[Any]]:
    fb_clauses = ["deleted_at IS NULL"]
    fb_params: List[Any] = []
    rpt_clauses = ["deleted_at IS NULL"]
    rpt_params: List[Any] = []

    if activity_type and activity_type.strip().lower() not in {"all", ""}:
        a_type = _validate_activity_type(activity_type)
        fb_clauses.append("activity_type = ?")
        fb_params.append(a_type)
        rpt_clauses.append("activity_type = ?")
        rpt_params.append(a_type)

    if rating and rating.strip().lower() not in {"all", ""}:
        clean_rating = _validate_rating(rating)
        fb_clauses.append("rating = ?")
        fb_params.append(clean_rating)

    if issue_category and issue_category.strip().lower() not in {"all", ""}:
        clean_cat = _validate_issue_category(issue_category)
        rpt_clauses.append("issue_category = ?")
        rpt_params.append(clean_cat)

    if status and status.strip().lower() not in {"all", ""}:
        st = status.strip().lower()
        if st not in REPORT_STATUSES:
            raise StudentFeedbackError("Invalid report status filter.")
        rpt_clauses.append("status = ?")
        rpt_params.append(st)

    s_date = _validate_date_str(start_date, "start_date")
    e_date = _validate_date_str(end_date, "end_date")
    if s_date and e_date and s_date > e_date:
        raise StudentFeedbackError("start_date must be on or before end_date.")
    if s_date:
        bound = f"{s_date}T00:00:00"
        fb_clauses.append("created_at >= ?")
        fb_params.append(bound)
        rpt_clauses.append("created_at >= ?")
        rpt_params.append(bound)
    if e_date:
        bound = f"{e_date}T23:59:59.999999"
        fb_clauses.append("created_at <= ?")
        fb_params.append(bound)
        rpt_clauses.append("created_at <= ?")
        rpt_params.append(bound)

    return " AND ".join(fb_clauses), fb_params, " AND ".join(rpt_clauses), rpt_params


def _satisfaction_pct(up: int, down: int) -> Optional[float]:
    denom = up + down
    if denom <= 0:
        return None
    return round((up / denom) * 100.0, 1)


def get_admin_feedback_overview(
    *,
    activity_type: Optional[str] = None,
    rating: Optional[str] = None,
    issue_category: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Return strictly anonymous aggregated feedback and report KPIs for maintainers."""
    fb_where, fb_params, rpt_where, rpt_params = _build_filter_clauses(
        activity_type=activity_type,
        rating=rating,
        issue_category=issue_category,
        start_date=start_date,
        end_date=end_date,
        status=status,
    )

    conn = _open_conn(db_path)
    try:
        fb_rows = conn.execute(
            f"SELECT activity_type, rating, created_at FROM student_value_feedback WHERE {fb_where}",
            tuple(fb_params),
        ).fetchall()
        rpt_rows = conn.execute(
            f"SELECT issue_category, status, created_at FROM recommendation_issue_reports WHERE {rpt_where}",
            tuple(rpt_params),
        ).fetchall()
    finally:
        conn.close()

    up_count = 0
    down_count = 0
    by_activity: Dict[str, Dict[str, int]] = {}
    daily_trend: Dict[str, Dict[str, int]] = {}

    for row in fb_rows:
        r_val = row["rating"]
        if r_val not in VALID_RATINGS:
            continue
        act = row["activity_type"]
        bucket = by_activity.setdefault(act, {"up": 0, "down": 0})
        bucket[r_val] += 1
        if r_val == "up":
            up_count += 1
        else:
            down_count += 1
        day = str(row["created_at"] or "")[:10]
        if DATE_RE.match(day):
            d_bucket = daily_trend.setdefault(day, {"up": 0, "down": 0})
            d_bucket[r_val] += 1

    activity_breakdown = [
        {
            "activity_type": act,
            "activity_label": ACTIVITY_TYPES.get(act, act),
            "up": counts["up"],
            "down": counts["down"],
            "total": counts["up"] + counts["down"],
            "satisfaction_pct": _satisfaction_pct(counts["up"], counts["down"]),
        }
        for act, counts in sorted(
            by_activity.items(),
            key=lambda kv: (kv[1]["up"] + kv[1]["down"], kv[0]),
            reverse=True,
        )
    ]

    status_counts = {key: 0 for key in REPORT_STATUSES}
    issue_counts: Counter[str] = Counter()
    for row in rpt_rows:
        st = row["status"]
        if st in status_counts:
            status_counts[st] += 1
        issue_counts[row["issue_category"]] += 1

    top_issues = [
        {
            "issue_category": cat,
            "issue_category_label": REPORT_ISSUE_CATEGORIES.get(cat, cat),
            "count": count,
        }
        for cat, count in issue_counts.most_common()
    ]

    trend_series = [
        {
            "date": day,
            "up": daily_trend[day]["up"],
            "down": daily_trend[day]["down"],
            "total": daily_trend[day]["up"] + daily_trend[day]["down"],
        }
        for day in sorted(daily_trend.keys())
    ]

    total_feedback = up_count + down_count
    total_reports = sum(status_counts.values())

    return {
        "summary": {
            "total_feedback": total_feedback,
            "thumbs_up": up_count,
            "thumbs_down": down_count,
            "satisfaction_pct": _satisfaction_pct(up_count, down_count),
            "total_reports": total_reports,
            "pending_reports": status_counts["pending"],
        },
        "by_activity": activity_breakdown,
        "daily_trend": trend_series,
        "top_issues": top_issues,
        "report_status_distribution": [
            {"status": st, "label": REPORT_STATUSES[st], "count": status_counts[st]}
            for st in ("pending", "under_review", "resolved", "dismissed")
        ],
    }


def _compute_period_bounds(days: int = 30) -> Tuple[str, str, str]:
    now = datetime.now(timezone.utc)
    current_start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    prior_start = current_start - timedelta(days=days)
    return (
        prior_start.isoformat(),
        current_start.isoformat(),
        now.isoformat(),
    )


def get_admin_feedback_themes(
    *,
    activity_type: Optional[str] = None,
    days: int = 30,
    min_threshold: int = DEFAULT_MIN_THEME_THRESHOLD,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Aggregate deterministic feedback themes without exposing student identities or raw text.

    Free-text-derived keyword themes are suppressed whenever their count falls below
    ``min_threshold`` to prevent re-identification of rare student phrasing.
    """
    safe_days = max(7, min(365, int(days)))
    safe_threshold = max(1, min(50, int(min_threshold)))
    prior_start, current_start, current_end = _compute_period_bounds(safe_days)

    extra_sql = ""
    extra_params: Tuple[Any, ...] = ()
    if activity_type and activity_type.strip().lower() not in {"all", ""}:
        extra_sql = " AND activity_type = ?"
        extra_params = (_validate_activity_type(activity_type),)

    conn = _open_conn(db_path)
    try:
        fb_rows = conn.execute(
            f"""
            SELECT rating, follow_up_category, follow_up_text, created_at
            FROM student_value_feedback
            WHERE deleted_at IS NULL AND created_at >= ? AND created_at <= ?{extra_sql}
            """,
            (prior_start, current_end) + extra_params,
        ).fetchall()
        rpt_rows = conn.execute(
            f"""
            SELECT issue_category, explanation, created_at
            FROM recommendation_issue_reports
            WHERE deleted_at IS NULL AND created_at >= ? AND created_at <= ?{extra_sql}
            """,
            (prior_start, current_end) + extra_params,
        ).fetchall()
    finally:
        conn.close()

    cur_categories: Counter[str] = Counter()
    prev_categories: Counter[str] = Counter()
    cur_keywords: Counter[str] = Counter()
    prev_keywords: Counter[str] = Counter()
    keyword_labels = {k: label for k, label, _ in _KEYWORD_THEMES}

    def _accumulate_keywords(text: Optional[str], counter: Counter[str]) -> None:
        if not text:
            return
        lower = text.lower()
        for key, _label, needles in _KEYWORD_THEMES:
            if any(needle in lower for needle in needles):
                counter[key] += 1

    for row in fb_rows:
        is_current = str(row["created_at"] or "") >= current_start
        cat = row["follow_up_category"]
        if cat:
            cat_label = (
                UP_FOLLOW_UP_CATEGORIES.get(cat, cat)
                if row["rating"] == "up"
                else DOWN_FOLLOW_UP_CATEGORIES.get(cat, cat)
            )
            key = f"{row['rating']}:{cat}:{cat_label}"
            (cur_categories if is_current else prev_categories)[key] += 1
        _accumulate_keywords(row["follow_up_text"], cur_keywords if is_current else prev_keywords)

    for row in rpt_rows:
        is_current = str(row["created_at"] or "") >= current_start
        cat = row["issue_category"]
        label = REPORT_ISSUE_CATEGORIES.get(cat, cat)
        key = f"report:{cat}:{label}"
        (cur_categories if is_current else prev_categories)[key] += 1
        _accumulate_keywords(row["explanation"], cur_keywords if is_current else prev_keywords)

    def _trend(cur_val: int, prev_val: int) -> Dict[str, Any]:
        delta = cur_val - prev_val
        direction = "up" if delta > 0 else ("down" if delta < 0 else "flat")
        return {"previous_count": prev_val, "delta": delta, "direction": direction}

    controlled_themes: List[Dict[str, Any]] = []
    for key, count in cur_categories.most_common():
        source_type, code, label = key.split(":", 2)
        prev_val = prev_categories.get(key, 0)
        controlled_themes.append(
            {
                "theme_key": f"{source_type}_{code}",
                "theme": label,
                "source": "controlled_category",
                "classification": "deterministic",
                "occurrences": count,
                **_trend(count, prev_val),
            }
        )

    keyword_themes: List[Dict[str, Any]] = []
    suppressed_count = 0
    for key, count in cur_keywords.most_common():
        if count < safe_threshold:
            suppressed_count += 1
            continue
        prev_val = prev_keywords.get(key, 0)
        keyword_themes.append(
            {
                "theme_key": f"comment_{key}",
                "theme": keyword_labels[key],
                "source": "comment_keyword",
                "classification": "deterministic",
                "occurrences": count,
                **_trend(count, prev_val),
            }
        )

    return {
        "classification_method": "deterministic",
        "window_days": safe_days,
        "min_threshold": safe_threshold,
        "suppressed_below_threshold": suppressed_count,
        "themes": sorted(
            controlled_themes + keyword_themes,
            key=lambda item: (-item["occurrences"], item["theme"]),
        ),
    }
