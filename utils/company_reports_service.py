"""
Company Information Issue Reporting & Maintainer Review Service.
================================================================
Stores private student-submitted reports of inaccurate, outdated, or broken
information on company pages and guides, and provides a protected review
workflow for authorized maintainers.

Safety & privacy guarantees:
- Submitting, reviewing, resolving, or dismissing a report NEVER modifies
  ``company_profiles`` or publishes student text on public company pages.
- Student responses never expose ``maintainer_notes``, ``reviewed_by``, or
  any other student's reports.
- Uses parameterized ANSI SQL compatible with SQLite and PostgreSQL.
- Does not create tables inside request handlers; schema lives in
  ``db/migrations.py`` (``029_company_information_reports``).
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from db.connection import get_connection, get_table_columns, transaction

logger = logging.getLogger(__name__)

ISSUE_CATEGORIES: Dict[str, str] = {
    "eligibility_criteria": "Eligibility Criteria",
    "cgpa_academic_requirements": "CGPA / Academic Requirements",
    "required_skills": "Required Skills",
    "interview_rounds": "Interview Rounds",
    "application_link": "Application Link",
    "application_deadline": "Application Deadline",
    "salary_package": "Salary / Package Information",
    "company_description": "Company Description",
    "job_internship_details": "Job / Internship Details",
    "other": "Other",
}

REPORT_STATUSES: Dict[str, str] = {
    "pending": "Pending",
    "under_review": "Under Review",
    "resolved": "Resolved",
    "dismissed": "Dismissed",
}

ALLOWED_STATUS_TRANSITIONS: Dict[str, set[str]] = {
    "pending": {"under_review", "resolved", "dismissed"},
    "under_review": {"pending", "resolved", "dismissed"},
    "resolved": {"under_review"},
    "dismissed": {"under_review"},
}

MIN_EXPLANATION_LENGTH = 10
MAX_EXPLANATION_LENGTH = 1500
MAX_REFERENCE_URL_LENGTH = 500
MAX_MAINTAINER_NOTES_LENGTH = 2000
DEFAULT_DUPLICATE_WINDOW_HOURS = 24
MAX_ADMIN_PAGE_SIZE = 200

_HAS_ALNUM_RE = re.compile(r"[a-zA-Z0-9]{2,}")
_WHITESPACE_RE = re.compile(r"\s+")


class CompanyReportValidationError(ValueError):
    """Raised when a report submission or admin update fails validation."""

    def __init__(self, message: str, field: Optional[str] = None, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.field = field
        self.status_code = status_code


class CompanyNotFoundError(LookupError):
    """Raised when the referenced company does not exist in ``company_profiles``."""


class ReportNotFoundError(LookupError):
    """Raised when a company information report ID does not exist."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _normalize_whitespace(text: Optional[str]) -> str:
    return _WHITESPACE_RE.sub(" ", str(text or "")).strip()


def resolve_company_record(
    *,
    company_id: Optional[str] = None,
    company_name: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, str]]:
    """Resolve an approved company record from ``company_profiles`` without mutating it."""
    clean_id = str(company_id or "").strip()
    clean_name = str(company_name or "").strip()
    if not clean_id and not clean_name:
        return None

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cols = set(get_table_columns(cursor, "company_profiles"))
        if not cols or "id" not in cols or "company_name" not in cols:
            return None

        approval_clause = (
            " AND COALESCE(approval_status, 'approved') = 'approved'"
            if "approval_status" in cols
            else ""
        )

        if clean_id:
            cursor.execute(
                "SELECT id, company_name FROM company_profiles WHERE id = ?" + approval_clause,
                (clean_id,),
            )
            row = cursor.fetchone()
            if row:
                return {"id": str(row[0]), "company_name": str(row[1])}
            # Do not fall back to another company if an explicit invalid company_id was passed.
            return None

        cursor.execute(
            "SELECT id, company_name FROM company_profiles WHERE LOWER(company_name) = LOWER(?)"
            + approval_clause,
            (clean_name,),
        )
        row = cursor.fetchone()
        if row:
            return {"id": str(row[0]), "company_name": str(row[1])}
        return None


def validate_issue_category(category: Optional[str]) -> str:
    """Validate and return canonical issue category slug."""
    slug = str(category or "").strip().lower()
    if slug not in ISSUE_CATEGORIES:
        raise CompanyReportValidationError(
            "Please select a valid issue category.",
            field="issue_category",
        )
    return slug


def validate_explanation(explanation: Optional[str], category_slug: str) -> str:
    """Validate explanation length, trimming, and meaningful content."""
    raw = _normalize_whitespace(explanation)
    is_required = category_slug == "other"

    if not raw:
        if is_required:
            raise CompanyReportValidationError(
                "Please provide a short explanation when selecting the 'Other' category.",
                field="explanation",
            )
        return ""

    if len(raw) < MIN_EXPLANATION_LENGTH:
        raise CompanyReportValidationError(
            f"Explanation must be at least {MIN_EXPLANATION_LENGTH} characters long.",
            field="explanation",
        )
    if len(raw) > MAX_EXPLANATION_LENGTH:
        raise CompanyReportValidationError(
            f"Explanation cannot exceed {MAX_EXPLANATION_LENGTH} characters.",
            field="explanation",
        )
    if not _HAS_ALNUM_RE.search(raw):
        raise CompanyReportValidationError(
            "Please provide a meaningful explanation describing what is incorrect or outdated.",
            field="explanation",
        )
    return raw


def validate_reference_url(reference_url: Optional[str]) -> Optional[str]:
    """Validate optional HTTP/HTTPS reference URL without fetching or opening it."""
    raw = str(reference_url or "").strip()
    if not raw:
        return None
    if len(raw) > MAX_REFERENCE_URL_LENGTH:
        raise CompanyReportValidationError(
            f"Reference URL cannot exceed {MAX_REFERENCE_URL_LENGTH} characters.",
            field="reference_url",
        )
    if any(ch.isspace() for ch in raw):
        raise CompanyReportValidationError(
            "Reference URL must not contain spaces.",
            field="reference_url",
        )
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise CompanyReportValidationError(
            "Reference URL must start with http:// or https:// and include a valid domain.",
            field="reference_url",
        )
    return raw


def _row_to_dict(cursor: Any, row: Any) -> Dict[str, Any]:
    if isinstance(row, dict):
        return dict(row)
    try:
        return dict(row)
    except Exception:
        columns = [col[0] for col in cursor.description]
        return dict(zip(columns, row))


def _format_student_report(row: Dict[str, Any]) -> Dict[str, Any]:
    """Public-to-owner projection: omits maintainer_notes, reviewed_by, and other student data."""
    cat_slug = str(row.get("issue_category") or "")
    status_slug = str(row.get("status") or "pending")
    return {
        "id": str(row.get("id") or ""),
        "company_id": str(row.get("company_id") or ""),
        "company_name": str(row.get("company_name_snapshot") or ""),
        "issue_category": cat_slug,
        "issue_category_label": ISSUE_CATEGORIES.get(cat_slug, cat_slug),
        "explanation": str(row.get("explanation") or ""),
        "reference_url": row.get("reference_url") or None,
        "status": status_slug,
        "status_label": REPORT_STATUSES.get(status_slug, status_slug),
        "created_at": str(row.get("created_at") or ""),
        "updated_at": str(row.get("updated_at") or ""),
    }


def _format_admin_report(
    row: Dict[str, Any],
    status_history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Maintainer projection including review metadata and internal notes."""
    data = _format_student_report(row)
    data["student_id"] = str(row.get("student_id") or "")
    data["maintainer_notes"] = row.get("maintainer_notes") or ""
    data["reviewed_by"] = row.get("reviewed_by") or None
    data["reviewed_at"] = row.get("reviewed_at") or None
    if status_history is not None:
        data["status_history"] = status_history
    return data


def find_recent_similar_report(
    *,
    student_id: str,
    company_id: str,
    issue_category: str,
    window_hours: int = DEFAULT_DUPLICATE_WINDOW_HOURS,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return the student's most recent matching report within ``window_hours``, if any."""
    cutoff_iso = (
        datetime.now(timezone.utc) - timedelta(hours=max(1, int(window_hours)))
    ).replace(microsecond=0).isoformat()

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, company_id, company_name_snapshot, issue_category, explanation,
                   reference_url, status, created_at, updated_at
            FROM company_information_reports
            WHERE student_id = ?
              AND company_id = ?
              AND issue_category = ?
              AND created_at >= ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (student_id, company_id, issue_category, cutoff_iso),
        )
        row = cursor.fetchone()
        if not row:
            return None
        return _format_student_report(_row_to_dict(cursor, row))


def submit_company_report(
    *,
    student_id: str,
    company_id: Optional[str] = None,
    company_name: Optional[str] = None,
    issue_category: Optional[str] = None,
    explanation: Optional[str] = None,
    reference_url: Optional[str] = None,
    confirm_duplicate: bool = False,
    duplicate_window_hours: int = DEFAULT_DUPLICATE_WINDOW_HOURS,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate and persist a student company information issue report.

    Returns either:
    - ``{"created": False, "possible_duplicate": True, "recent_report": ..., "message": ...}``
    - ``{"created": True, "report": <student-safe report dict>, "message": ...}``
    """
    clean_student_id = str(student_id or "").strip()
    if not clean_student_id:
        raise CompanyReportValidationError("Authentication required.", status_code=401)

    company = resolve_company_record(
        company_id=company_id,
        company_name=company_name,
        db_path=db_path,
    )
    if not company:
        raise CompanyNotFoundError("The specified company profile could not be found.")

    clean_category = validate_issue_category(issue_category)
    clean_explanation = validate_explanation(explanation, clean_category)
    clean_url = validate_reference_url(reference_url)

    if not confirm_duplicate:
        recent = find_recent_similar_report(
            student_id=clean_student_id,
            company_id=company["id"],
            issue_category=clean_category,
            window_hours=duplicate_window_hours,
            db_path=db_path,
        )
        if recent is not None:
            return {
                "created": False,
                "possible_duplicate": True,
                "requires_confirmation": True,
                "recent_report": recent,
                "message": (
                    "You have recently submitted a similar report. "
                    "Would you like to review it before submitting another?"
                ),
            }

    now_iso = _utc_now_iso()
    report_id = f"cir-{uuid.uuid4().hex[:12]}"
    history_id = f"crsh-{uuid.uuid4().hex[:12]}"

    with transaction(db_path) as cursor:
        cursor.execute(
            """
            INSERT INTO company_information_reports (
                id, student_id, company_id, company_name_snapshot,
                issue_category, explanation, reference_url,
                status, maintainer_notes, reviewed_by, reviewed_at,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', NULL, NULL, NULL, ?, ?)
            """,
            (
                report_id,
                clean_student_id,
                company["id"],
                company["company_name"],
                clean_category,
                clean_explanation,
                clean_url,
                now_iso,
                now_iso,
            ),
        )
        cursor.execute(
            """
            INSERT INTO company_report_status_history (
                id, report_id, previous_status, new_status, changed_by, changed_at
            ) VALUES (?, ?, NULL, 'pending', ?, ?)
            """,
            (history_id, report_id, clean_student_id, now_iso),
        )

    saved_row = {
        "id": report_id,
        "company_id": company["id"],
        "company_name_snapshot": company["company_name"],
        "issue_category": clean_category,
        "explanation": clean_explanation,
        "reference_url": clean_url,
        "status": "pending",
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    return {
        "created": True,
        "possible_duplicate": False,
        "report": _format_student_report(saved_row),
        "message": (
            "Your report has been submitted to the maintainer team for review. "
            "It has not been published or applied to the company guide."
        ),
    }


def list_student_reports(
    student_id: str,
    *,
    company_id: Optional[str] = None,
    limit: int = 50,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return only the authenticated student's own reports (no maintainer notes)."""
    clean_student_id = str(student_id or "").strip()
    if not clean_student_id:
        return []

    conditions = ["student_id = ?"]
    params: List[Any] = [clean_student_id]
    if company_id and str(company_id).strip():
        conditions.append("company_id = ?")
        params.append(str(company_id).strip())

    params.append(max(1, min(int(limit), 100)))
    sql = (
        "SELECT id, company_id, company_name_snapshot, issue_category, explanation, "
        "reference_url, status, created_at, updated_at "
        "FROM company_information_reports "
        "WHERE " + " AND ".join(conditions) + " "
        "ORDER BY created_at DESC LIMIT ?"
    )
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        return [_format_student_report(_row_to_dict(cursor, r)) for r in cursor.fetchall()]


def get_report_stats_admin(db_path: Optional[str] = None) -> Dict[str, int]:
    """Aggregate report counts grouped by status."""
    stats = {
        "total": 0,
        "pending": 0,
        "under_review": 0,
        "resolved": 0,
        "dismissed": 0,
    }
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT status, COUNT(*) FROM company_information_reports GROUP BY status"
        )
        for row in cursor.fetchall():
            status_key = str(row[0] or "").strip().lower()
            count = int(row[1] or 0)
            if status_key in stats:
                stats[status_key] = count
            stats["total"] += count
    return stats


def list_reports_admin(
    *,
    status: Optional[str] = None,
    category: Optional[str] = None,
    company: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """List reports with optional filters plus aggregate status stats for maintainers."""
    conditions: List[str] = []
    params: List[Any] = []

    clean_status = str(status or "").strip().lower()
    if clean_status and clean_status != "all":
        if clean_status not in REPORT_STATUSES:
            raise CompanyReportValidationError("Invalid status filter.", field="status")
        conditions.append("status = ?")
        params.append(clean_status)

    clean_cat = str(category or "").strip().lower()
    if clean_cat and clean_cat != "all":
        if clean_cat not in ISSUE_CATEGORIES:
            raise CompanyReportValidationError("Invalid category filter.", field="category")
        conditions.append("issue_category = ?")
        params.append(clean_cat)

    clean_company = str(company or "").strip()
    if clean_company:
        like_term = f"%{clean_company.lower().replace('%', '').replace('_', '')}%"
        conditions.append("(LOWER(company_name_snapshot) LIKE ? OR company_id = ?)")
        params.extend([like_term, clean_company])

    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    bounded_limit = max(1, min(int(limit), MAX_ADMIN_PAGE_SIZE))
    bounded_offset = max(0, int(offset))

    sql = (
        "SELECT id, student_id, company_id, company_name_snapshot, issue_category, "
        "explanation, reference_url, status, maintainer_notes, reviewed_by, reviewed_at, "
        "created_at, updated_at "
        "FROM company_information_reports"
        + where_sql
        + " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    )
    query_params = [*params, bounded_limit, bounded_offset]

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(sql, query_params)
        reports = [_format_admin_report(_row_to_dict(cursor, r)) for r in cursor.fetchall()]

    return {
        "reports": reports,
        "stats": get_report_stats_admin(db_path=db_path),
    }


def get_report_detail_admin(report_id: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Fetch a single report and its status transition history for maintainers."""
    clean_id = str(report_id or "").strip()
    if not clean_id:
        raise ReportNotFoundError("Report not found.")

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, student_id, company_id, company_name_snapshot, issue_category,
                   explanation, reference_url, status, maintainer_notes, reviewed_by,
                   reviewed_at, created_at, updated_at
            FROM company_information_reports
            WHERE id = ?
            """,
            (clean_id,),
        )
        row = cursor.fetchone()
        if not row:
            raise ReportNotFoundError("Report not found.")

        cursor.execute(
            """
            SELECT id, previous_status, new_status, changed_by, changed_at
            FROM company_report_status_history
            WHERE report_id = ?
            ORDER BY changed_at DESC
            """,
            (clean_id,),
        )
        history = [
            {
                "id": str(h[0]),
                "previous_status": str(h[1]) if h[1] is not None else None,
                "previous_status_label": REPORT_STATUSES.get(str(h[1]), str(h[1])) if h[1] else None,
                "new_status": str(h[2]),
                "new_status_label": REPORT_STATUSES.get(str(h[2]), str(h[2])),
                "changed_by": str(h[3]),
                "changed_at": str(h[4]),
            }
            for h in cursor.fetchall()
        ]
        return _format_admin_report(_row_to_dict(cursor, row), status_history=history)


def _validate_maintainer_notes(notes: Optional[str]) -> str:
    clean_notes = str(notes or "").strip()
    if len(clean_notes) > MAX_MAINTAINER_NOTES_LENGTH:
        raise CompanyReportValidationError(
            f"Maintainer notes cannot exceed {MAX_MAINTAINER_NOTES_LENGTH} characters.",
            field="maintainer_notes",
        )
    return clean_notes


def update_report_status_admin(
    *,
    report_id: str,
    new_status: str,
    reviewer_id: str,
    maintainer_notes: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate and apply a maintainer status transition with audit trail logging."""
    clean_id = str(report_id or "").strip()
    clean_status = str(new_status or "").strip().lower()
    clean_reviewer = str(reviewer_id or "").strip() or "admin"

    if clean_status not in REPORT_STATUSES:
        raise CompanyReportValidationError(
            "Invalid report status. Allowed values: pending, under_review, resolved, dismissed.",
            field="status",
        )

    clean_notes: Optional[str] = None
    if maintainer_notes is not None:
        clean_notes = _validate_maintainer_notes(maintainer_notes)

    now_iso = _utc_now_iso()
    with transaction(db_path) as cursor:
        cursor.execute(
            "SELECT status FROM company_information_reports WHERE id = ?",
            (clean_id,),
        )
        row = cursor.fetchone()
        if not row:
            raise ReportNotFoundError("Report not found.")

        previous_status = str(row[0] or "pending").strip().lower()
        if clean_status == previous_status:
            raise CompanyReportValidationError(
                f"Report is already marked as {REPORT_STATUSES.get(previous_status, previous_status)}.",
                field="status",
            )
        allowed = ALLOWED_STATUS_TRANSITIONS.get(previous_status, set())
        if clean_status not in allowed:
            raise CompanyReportValidationError(
                f"Cannot transition report from {REPORT_STATUSES.get(previous_status, previous_status)} "
                f"to {REPORT_STATUSES.get(clean_status, clean_status)}.",
                field="status",
            )

        if clean_notes is not None:
            cursor.execute(
                """
                UPDATE company_information_reports
                SET status = ?, maintainer_notes = ?, reviewed_by = ?,
                    reviewed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (clean_status, clean_notes, clean_reviewer, now_iso, now_iso, clean_id),
            )
        else:
            cursor.execute(
                """
                UPDATE company_information_reports
                SET status = ?, reviewed_by = ?, reviewed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (clean_status, clean_reviewer, now_iso, now_iso, clean_id),
            )

        cursor.execute(
            """
            INSERT INTO company_report_status_history (
                id, report_id, previous_status, new_status, changed_by, changed_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (f"crsh-{uuid.uuid4().hex[:12]}", clean_id, previous_status, clean_status, clean_reviewer, now_iso),
        )

    return get_report_detail_admin(clean_id, db_path=db_path)


def update_report_notes_admin(
    *,
    report_id: str,
    maintainer_notes: Optional[str],
    reviewer_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Update internal maintainer review notes without modifying public company content."""
    clean_id = str(report_id or "").strip()
    clean_reviewer = str(reviewer_id or "").strip() or "admin"
    clean_notes = _validate_maintainer_notes(maintainer_notes)
    now_iso = _utc_now_iso()

    with transaction(db_path) as cursor:
        cursor.execute(
            """
            UPDATE company_information_reports
            SET maintainer_notes = ?, reviewed_by = ?, reviewed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (clean_notes, clean_reviewer, now_iso, now_iso, clean_id),
        )
        if cursor.rowcount == 0:
            raise ReportNotFoundError("Report not found.")

    return get_report_detail_admin(clean_id, db_path=db_path)
