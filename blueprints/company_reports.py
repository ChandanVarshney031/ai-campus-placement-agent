"""Company Information Issue Reporting & Maintainer Review Blueprint.

Student routes:
- POST /api/v1/company-reports
- GET  /api/v1/company-reports/mine

Maintainer/admin routes:
- GET   /admin/company-reports
- GET   /api/v1/admin/company-reports
- GET   /api/v1/admin/company-reports/stats
- GET   /api/v1/admin/company-reports/<report_id>
- PATCH /api/v1/admin/company-reports/<report_id>/status
- PATCH /api/v1/admin/company-reports/<report_id>/notes
"""

from __future__ import annotations

import hmac
import logging
from typing import Optional, Tuple

from flask import (
    Blueprint,
    jsonify,
    render_template,
    request,
    session as flask_session,
)

import config
from utils.company_reports_service import (
    ISSUE_CATEGORIES,
    REPORT_STATUSES,
    CompanyNotFoundError,
    CompanyReportValidationError,
    ReportNotFoundError,
    get_report_detail_admin,
    get_report_stats_admin,
    list_reports_admin,
    list_student_reports,
    submit_company_report,
    update_report_notes_admin,
    update_report_status_admin,
)
from utils.rate_limiter import rate_limit

logger = logging.getLogger(__name__)

company_reports_bp = Blueprint("company_reports", __name__)


def _resolve_session_student() -> Tuple[Optional[str], Optional[Tuple]]:
    """Derive student identity strictly from the authenticated server session."""
    student_id = (flask_session.get("user_id") or flask_session.get("student_id") or "").strip()
    if not student_id:
        return None, (jsonify({"success": False, "error": "Authentication required."}), 401)
    return student_id, None


def _is_admin_authorized() -> bool:
    """Verify maintainer/admin authorization (never bypassed by TESTING flag)."""
    user_obj = flask_session.get("user") if isinstance(flask_session.get("user"), dict) else {}
    admin_session = bool(
        flask_session.get("is_admin")
        or flask_session.get("role") == "admin"
        or user_obj.get("role") == "admin"
    )
    if admin_session:
        return True

    configured_key = str(getattr(config, "ADMIN_SECRET_KEY", "") or "")
    if not configured_key:
        return False

    supplied_key = str(request.headers.get("X-Admin-Key") or "").strip()
    return bool(supplied_key and hmac.compare_digest(supplied_key, configured_key))


def _require_admin() -> Tuple[Optional[str], Optional[Tuple]]:
    if not _is_admin_authorized():
        return None, (
            jsonify({"success": False, "error": "Unauthorized: Administrator access required."}),
            403,
        )
    reviewer_id = str(
        flask_session.get("user_id")
        or flask_session.get("username")
        or (flask_session.get("user") or {}).get("email")
        or "admin"
    ).strip()
    return reviewer_id, None


def _json_payload() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _coerce_bool(val: object) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in {"1", "true", "yes", "on"}


def _no_store(response):
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    return response


@company_reports_bp.route("/api/v1/company-reports", methods=["POST"])
@rate_limit(max_requests=20, window_seconds=60, scope="company_report_submit", is_api=True)
def api_submit_company_report():
    """Submit a private report of incorrect/outdated company information."""
    student_id, auth_err = _resolve_session_student()
    if auth_err is not None:
        return _no_store(auth_err[0]), auth_err[1]

    payload = _json_payload()
    supplied_student_id = str(payload.get("student_id") or request.args.get("student_id") or "").strip()
    if supplied_student_id and supplied_student_id != student_id:
        return _no_store(jsonify({
            "success": False,
            "error": "You cannot submit reports on behalf of another student.",
        })), 403

    try:
        result = submit_company_report(
            student_id=student_id,
            company_id=payload.get("company_id"),
            company_name=payload.get("company_name"),
            issue_category=payload.get("issue_category") or payload.get("category"),
            explanation=payload.get("explanation"),
            reference_url=payload.get("reference_url"),
            confirm_duplicate=_coerce_bool(payload.get("confirm_duplicate")),
        )
    except CompanyNotFoundError as exc:
        return _no_store(jsonify({"success": False, "error": str(exc)})), 404
    except CompanyReportValidationError as exc:
        body = {"success": False, "error": exc.message}
        if exc.field:
            body["field"] = exc.field
        return _no_store(jsonify(body)), exc.status_code
    except Exception:
        logger.exception("Failed to persist company information report.")
        return _no_store(jsonify({
            "success": False,
            "error": "Could not save your report right now. Please try again later.",
        })), 500

    if result.get("possible_duplicate"):
        return _no_store(jsonify({"success": False, **result})), 409

    return _no_store(jsonify({"success": True, **result})), 201


@company_reports_bp.route("/api/v1/company-reports/mine", methods=["GET"])
@rate_limit(max_requests=60, window_seconds=60, scope="company_report_mine", is_api=True)
def api_list_my_company_reports():
    """Return the authenticated student's own reports (without internal maintainer notes)."""
    student_id, auth_err = _resolve_session_student()
    if auth_err is not None:
        return _no_store(auth_err[0]), auth_err[1]

    supplied_student_id = str(request.args.get("student_id") or "").strip()
    if supplied_student_id and supplied_student_id != student_id:
        return _no_store(jsonify({
            "success": False,
            "error": "You cannot access another student's reports.",
        })), 403

    company_id = str(request.args.get("company_id") or "").strip() or None
    try:
        reports = list_student_reports(student_id, company_id=company_id)
    except Exception:
        logger.exception("Failed to load student company reports.")
        return _no_store(jsonify({"success": False, "error": "Unable to load reports."})), 500

    return _no_store(jsonify({"success": True, "reports": reports})), 200


@company_reports_bp.route("/admin/company-reports", methods=["GET"])
def admin_company_reports_view():
    """Render the protected maintainer review dashboard for company reports."""
    if not _is_admin_authorized():
        return _no_store(jsonify({
            "success": False,
            "error": "Unauthorized: Administrator access required.",
        })), 403

    status_filter = str(request.args.get("status") or "all").strip().lower()
    category_filter = str(request.args.get("category") or "all").strip().lower()
    company_filter = str(request.args.get("company") or "").strip()

    try:
        data = list_reports_admin(
            status=status_filter if status_filter != "all" else None,
            category=category_filter if category_filter != "all" else None,
            company=company_filter or None,
        )
    except CompanyReportValidationError:
        data = list_reports_admin()
        status_filter = "all"
        category_filter = "all"
    except Exception:
        logger.exception("Failed to load admin company reports dashboard.")
        data = {
            "reports": [],
            "stats": {"total": 0, "pending": 0, "under_review": 0, "resolved": 0, "dismissed": 0},
        }

    return render_template(
        "admin_company_reports.html",
        reports=data["reports"],
        stats=data["stats"],
        categories=ISSUE_CATEGORIES,
        statuses=REPORT_STATUSES,
        current_status=status_filter,
        current_category=category_filter,
        current_company=company_filter,
    )


@company_reports_bp.route("/api/v1/admin/company-reports/stats", methods=["GET"])
@rate_limit(max_requests=60, window_seconds=60, scope="company_report_admin_read", is_api=True)
def api_admin_company_report_stats():
    """Return aggregate company report status counts for maintainers."""
    _, auth_err = _require_admin()
    if auth_err is not None:
        return _no_store(auth_err[0]), auth_err[1]

    try:
        stats = get_report_stats_admin()
    except Exception:
        logger.exception("Failed to compute company report stats.")
        return _no_store(jsonify({"success": False, "error": "Unable to load report stats."})), 500
    return _no_store(jsonify({"success": True, "stats": stats})), 200


@company_reports_bp.route("/api/v1/admin/company-reports", methods=["GET"])
@rate_limit(max_requests=60, window_seconds=60, scope="company_report_admin_read", is_api=True)
def api_admin_list_company_reports():
    """Return filtered company information reports for authorized maintainers."""
    _, auth_err = _require_admin()
    if auth_err is not None:
        return _no_store(auth_err[0]), auth_err[1]

    try:
        limit = int(request.args.get("limit", 100))
        offset = int(request.args.get("offset", 0))
    except (TypeError, ValueError):
        return _no_store(jsonify({"success": False, "error": "Invalid pagination parameters."})), 400

    try:
        data = list_reports_admin(
            status=request.args.get("status"),
            category=request.args.get("category"),
            company=request.args.get("company"),
            limit=limit,
            offset=offset,
        )
    except CompanyReportValidationError as exc:
        return _no_store(jsonify({"success": False, "error": exc.message, "field": exc.field})), exc.status_code
    except Exception:
        logger.exception("Failed to list company information reports.")
        return _no_store(jsonify({"success": False, "error": "Unable to load reports."})), 500

    return _no_store(jsonify({
        "success": True,
        "reports": data["reports"],
        "stats": data["stats"],
        "categories": ISSUE_CATEGORIES,
        "statuses": REPORT_STATUSES,
    })), 200


@company_reports_bp.route("/api/v1/admin/company-reports/<report_id>", methods=["GET"])
@rate_limit(max_requests=60, window_seconds=60, scope="company_report_admin_read", is_api=True)
def api_admin_get_company_report(report_id: str):
    """Return a single report with audit history for authorized maintainers."""
    _, auth_err = _require_admin()
    if auth_err is not None:
        return _no_store(auth_err[0]), auth_err[1]

    try:
        report = get_report_detail_admin(report_id)
    except ReportNotFoundError as exc:
        return _no_store(jsonify({"success": False, "error": str(exc)})), 404
    except Exception:
        logger.exception("Failed to load company report detail.")
        return _no_store(jsonify({"success": False, "error": "Unable to load report."})), 500

    return _no_store(jsonify({"success": True, "report": report})), 200


@company_reports_bp.route("/api/v1/admin/company-reports/<report_id>/status", methods=["PATCH"])
@rate_limit(max_requests=30, window_seconds=60, scope="company_report_admin_write", is_api=True)
def api_admin_update_company_report_status(report_id: str):
    """Transition a report status (with audit log); never mutates company profiles."""
    reviewer_id, auth_err = _require_admin()
    if auth_err is not None:
        return _no_store(auth_err[0]), auth_err[1]

    payload = _json_payload()
    try:
        updated = update_report_status_admin(
            report_id=report_id,
            new_status=payload.get("status"),
            reviewer_id=reviewer_id,
            maintainer_notes=payload.get("maintainer_notes") if "maintainer_notes" in payload else None,
        )
    except ReportNotFoundError as exc:
        return _no_store(jsonify({"success": False, "error": str(exc)})), 404
    except CompanyReportValidationError as exc:
        return _no_store(jsonify({"success": False, "error": exc.message, "field": exc.field})), exc.status_code
    except Exception:
        logger.exception("Failed to update company report status.")
        return _no_store(jsonify({"success": False, "error": "Unable to update report status."})), 500

    return _no_store(jsonify({
        "success": True,
        "report": updated,
        "stats": get_report_stats_admin(),
    })), 200


@company_reports_bp.route("/api/v1/admin/company-reports/<report_id>/notes", methods=["PATCH"])
@rate_limit(max_requests=30, window_seconds=60, scope="company_report_admin_write", is_api=True)
def api_admin_update_company_report_notes(report_id: str):
    """Add or update internal maintainer review notes (never visible to students)."""
    reviewer_id, auth_err = _require_admin()
    if auth_err is not None:
        return _no_store(auth_err[0]), auth_err[1]

    payload = _json_payload()
    if "maintainer_notes" not in payload and "notes" not in payload:
        return _no_store(jsonify({"success": False, "error": "maintainer_notes is required."})), 400

    notes_val = payload.get("maintainer_notes") if "maintainer_notes" in payload else payload.get("notes")
    try:
        updated = update_report_notes_admin(
            report_id=report_id,
            maintainer_notes=notes_val,
            reviewer_id=reviewer_id,
        )
    except ReportNotFoundError as exc:
        return _no_store(jsonify({"success": False, "error": str(exc)})), 404
    except CompanyReportValidationError as exc:
        return _no_store(jsonify({"success": False, "error": exc.message, "field": exc.field})), exc.status_code
    except Exception:
        logger.exception("Failed to update maintainer notes.")
        return _no_store(jsonify({"success": False, "error": "Unable to save notes."})), 500

    return _no_store(jsonify({"success": True, "report": updated})), 200
