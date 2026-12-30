"""Student Value Feedback & Platform Improvement Blueprint.

Provides:
- Student-scoped versioned APIs under ``/api/v1/feedback``
- Student feedback & report history page at ``/my-feedback``
- Maintainer-only analytics APIs under ``/api/v1/admin/feedback``
- Maintainer analytics dashboard at ``/admin/student-feedback``

All student operations derive ``student_id`` strictly from the authenticated
server-side session and reject cross-user access attempts.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Tuple

from flask import (
    Blueprint,
    current_app,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session as flask_session,
    url_for,
)

from utils.api_error_schema import (
    build_api_error,
    internal_server_error,
    not_found_error,
    unauthorized_error,
)
from utils.demo_mode import is_demo_session
from utils.rate_limiter import rate_limit
from utils.student_value_feedback_service import (
    StudentFeedbackError,
    delete_student_feedback,
    delete_student_report,
    get_admin_feedback_overview,
    get_admin_feedback_themes,
    get_feedback_taxonomy,
    list_admin_reports,
    list_student_feedback,
    list_student_reports,
    submit_recommendation_report,
    submit_student_feedback,
    update_admin_report_status,
    update_student_feedback,
)

logger = logging.getLogger(__name__)

student_value_feedback_bp = Blueprint("student_value_feedback", __name__)


def _no_store(response: Any) -> Any:
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


def _resolve_db_path() -> Optional[str]:
    if current_app.config.get("USE_APP_DB_PATH") and current_app.config.get("DATABASE_PATH"):
        return str(current_app.config["DATABASE_PATH"])
    return None


def _resolve_session_student() -> Tuple[Optional[str], bool]:
    """Return ``(student_id, is_demo)`` strictly from server-side session."""
    if is_demo_session(flask_session):
        return None, True
    user_obj = flask_session.get("user")
    if isinstance(user_obj, dict) and user_obj.get("id"):
        return str(user_obj["id"]).strip() or None, False
    raw_uid = flask_session.get("user_id")
    if raw_uid and str(raw_uid).strip():
        return str(raw_uid).strip(), False
    return None, False


def _is_admin_authorized() -> bool:
    from routes.admin import _is_admin_request_authorized

    return _is_admin_request_authorized()


def _reject_client_student_id(session_student_id: str, payload: Optional[Dict[str, Any]] = None):
    req_sid = (request.args.get("student_id") or "").strip()
    if not req_sid and isinstance(payload, dict) and payload.get("student_id"):
        req_sid = str(payload.get("student_id")).strip()
    if req_sid and req_sid != session_student_id:
        return build_api_error(
            "forbidden",
            "You may only access or modify your own feedback records.",
            http_status=403,
        )
    return None


def _json_payload() -> Dict[str, Any]:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _require_student_api(payload: Optional[Dict[str, Any]] = None):
    student_id, is_demo = _resolve_session_student()
    if is_demo:
        return None, _no_store(
            make_response(
                jsonify(
                    build_api_error(
                        "demo_mode_read_only",
                        "Sign in with a student account to submit or manage feedback.",
                        http_status=403,
                    )[0]
                ),
                403,
            )
        )
    if not student_id:
        err, status = unauthorized_error("Please sign in to submit or manage feedback.")
        return None, _no_store(make_response(jsonify(err), status))
    mismatch = _reject_client_student_id(student_id, payload)
    if mismatch:
        err, status = mismatch
        return None, _no_store(make_response(jsonify(err), status))
    return student_id, None


def _require_admin_api():
    if not _is_admin_authorized():
        err, status = build_api_error(
            "forbidden",
            "Administrator authorization is required.",
            http_status=403,
        )
        return _no_store(make_response(jsonify(err), status))
    return None


def _handle_domain_error(exc: StudentFeedbackError):
    err, status = build_api_error(exc.code, exc.message, http_status=exc.status_code)
    return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/my-feedback", methods=["GET"])
def my_feedback_page():
    """Student-facing page to inspect, edit, and delete feedback and issue reports."""
    student_id, is_demo = _resolve_session_student()
    if is_demo:
        return _no_store(
            make_response(
                render_template(
                    "my_feedback.html",
                    is_demo=True,
                    taxonomy=get_feedback_taxonomy(),
                )
            )
        )
    if not student_id:
        return redirect(url_for("login", next=request.path))
    return _no_store(
        make_response(
            render_template(
                "my_feedback.html",
                is_demo=False,
                taxonomy=get_feedback_taxonomy(),
            )
        )
    )


@student_value_feedback_bp.route("/admin/student-feedback", methods=["GET"])
def admin_student_feedback_page():
    """Maintainer-only analytics and recommendation-report triage dashboard."""
    if not _is_admin_authorized():
        err, status = build_api_error(
            "forbidden",
            "Administrator access required.",
            http_status=403,
        )
        return _no_store(make_response(jsonify(err), status))
    return _no_store(
        make_response(
            render_template(
                "admin_student_feedback.html",
                taxonomy=get_feedback_taxonomy(),
            )
        )
    )


@student_value_feedback_bp.route("/api/v1/feedback/meta", methods=["GET"])
def api_feedback_meta():
    """Public controlled taxonomies and privacy notice for UI components."""
    return _no_store(make_response(jsonify({"ok": True, **get_feedback_taxonomy()}), 200))


@student_value_feedback_bp.route("/api/v1/feedback", methods=["POST"])
@rate_limit(max_requests=30, window_seconds=60, scope="svf_submit", is_api=True)
def api_submit_feedback():
    payload = _json_payload()
    student_id, err_resp = _require_student_api(payload)
    if err_resp:
        return err_resp

    try:
        # Strict allow-list: ignores resume_text, prompt, files, analysis payloads, student_id
        record, created = submit_student_feedback(
            student_id=student_id,
            activity_type=payload.get("activity_type"),
            activity_id=payload.get("activity_id"),
            rating=payload.get("rating"),
            follow_up_category=payload.get("follow_up_category"),
            follow_up_text=payload.get("follow_up_text"),
            db_path=_resolve_db_path(),
        )
        status_code = 201 if created else 200
        return _no_store(
            make_response(
                jsonify({"ok": True, "created": created, "feedback": record}),
                status_code,
            )
        )
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error submitting student value feedback")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/feedback/mine", methods=["GET"])
@rate_limit(max_requests=60, window_seconds=60, scope="svf_mine", is_api=True)
def api_list_my_feedback():
    student_id, err_resp = _require_student_api()
    if err_resp:
        return err_resp
    try:
        data = list_student_feedback(
            student_id=student_id,
            limit=request.args.get("limit", 50),
            offset=request.args.get("offset", 0),
            db_path=_resolve_db_path(),
        )
        return _no_store(make_response(jsonify({"ok": True, **data}), 200))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error listing student feedback")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/feedback/<feedback_id>", methods=["PUT"])
@rate_limit(max_requests=30, window_seconds=60, scope="svf_update", is_api=True)
def api_update_feedback(feedback_id: str):
    payload = _json_payload()
    student_id, err_resp = _require_student_api(payload)
    if err_resp:
        return err_resp

    try:
        updated = update_student_feedback(
            student_id=student_id,
            feedback_id=feedback_id,
            rating=payload.get("rating"),
            follow_up_category=payload["follow_up_category"] if "follow_up_category" in payload else ...,
            follow_up_text=payload["follow_up_text"] if "follow_up_text" in payload else ...,
            db_path=_resolve_db_path(),
        )
        if not updated:
            err, status = not_found_error("Feedback record")
            return _no_store(make_response(jsonify(err), status))
        return _no_store(make_response(jsonify({"ok": True, "feedback": updated}), 200))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error updating student feedback")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/feedback/<feedback_id>", methods=["DELETE"])
@rate_limit(max_requests=30, window_seconds=60, scope="svf_delete", is_api=True)
def api_delete_feedback(feedback_id: str):
    student_id, err_resp = _require_student_api()
    if err_resp:
        return err_resp

    try:
        deleted = delete_student_feedback(
            student_id=student_id,
            feedback_id=feedback_id,
            db_path=_resolve_db_path(),
        )
        if not deleted:
            err, status = not_found_error("Feedback record")
            return _no_store(make_response(jsonify(err), status))
        return _no_store(make_response(jsonify({"ok": True, "deleted": True}), 200))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error deleting student feedback")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/feedback/recommendation-report", methods=["POST"])
@rate_limit(max_requests=20, window_seconds=60, scope="svf_report", is_api=True)
def api_submit_recommendation_report():
    payload = _json_payload()
    student_id, err_resp = _require_student_api(payload)
    if err_resp:
        return err_resp

    try:
        report = submit_recommendation_report(
            student_id=student_id,
            activity_type=payload.get("activity_type"),
            activity_id=payload.get("activity_id"),
            recommendation_reference=payload.get("recommendation_reference"),
            issue_category=payload.get("issue_category"),
            explanation=payload.get("explanation"),
            db_path=_resolve_db_path(),
        )
        return _no_store(make_response(jsonify({"ok": True, "report": report}), 201))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error submitting recommendation issue report")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/feedback/reports/mine", methods=["GET"])
@rate_limit(max_requests=60, window_seconds=60, scope="svf_reports_mine", is_api=True)
def api_list_my_reports():
    student_id, err_resp = _require_student_api()
    if err_resp:
        return err_resp
    try:
        data = list_student_reports(
            student_id=student_id,
            limit=request.args.get("limit", 50),
            offset=request.args.get("offset", 0),
            db_path=_resolve_db_path(),
        )
        return _no_store(make_response(jsonify({"ok": True, **data}), 200))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error listing student reports")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/feedback/reports/<report_id>", methods=["DELETE"])
@rate_limit(max_requests=30, window_seconds=60, scope="svf_report_del", is_api=True)
def api_delete_my_report(report_id: str):
    student_id, err_resp = _require_student_api()
    if err_resp:
        return err_resp
    try:
        deleted = delete_student_report(
            student_id=student_id,
            report_id=report_id,
            db_path=_resolve_db_path(),
        )
        if not deleted:
            err, status = not_found_error("Recommendation report")
            return _no_store(make_response(jsonify(err), status))
        return _no_store(make_response(jsonify({"ok": True, "deleted": True}), 200))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error deleting student report")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/admin/feedback/overview", methods=["GET"])
def api_admin_feedback_overview():
    denied = _require_admin_api()
    if denied:
        return denied
    try:
        data = get_admin_feedback_overview(
            activity_type=request.args.get("activity_type"),
            rating=request.args.get("rating"),
            issue_category=request.args.get("issue_category"),
            start_date=request.args.get("start_date"),
            end_date=request.args.get("end_date"),
            status=request.args.get("status"),
            db_path=_resolve_db_path(),
        )
        return _no_store(make_response(jsonify({"ok": True, **data}), 200))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error loading admin feedback overview")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/admin/feedback/themes", methods=["GET"])
def api_admin_feedback_themes():
    denied = _require_admin_api()
    if denied:
        return denied
    try:
        raw_days = request.args.get("days", 30)
        raw_threshold = request.args.get("min_threshold", 3)
        data = get_admin_feedback_themes(
            activity_type=request.args.get("activity_type"),
            days=int(raw_days),
            min_threshold=int(raw_threshold),
            db_path=_resolve_db_path(),
        )
        return _no_store(make_response(jsonify({"ok": True, **data}), 200))
    except (TypeError, ValueError):
        err, status = build_api_error("validation_error", "days and min_threshold must be integers.", 400)
        return _no_store(make_response(jsonify(err), status))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error loading admin feedback themes")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/admin/feedback/reports", methods=["GET"])
def api_admin_feedback_reports():
    denied = _require_admin_api()
    if denied:
        return denied
    try:
        data = list_admin_reports(
            status=request.args.get("status"),
            activity_type=request.args.get("activity_type"),
            issue_category=request.args.get("issue_category"),
            start_date=request.args.get("start_date"),
            end_date=request.args.get("end_date"),
            limit=request.args.get("limit", 50),
            offset=request.args.get("offset", 0),
            db_path=_resolve_db_path(),
        )
        return _no_store(make_response(jsonify({"ok": True, **data}), 200))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error listing admin feedback reports")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@student_value_feedback_bp.route("/api/v1/admin/feedback/reports/<report_id>", methods=["PATCH"])
def api_admin_update_report(report_id: str):
    denied = _require_admin_api()
    if denied:
        return denied
    payload = _json_payload()
    try:
        updated = update_admin_report_status(
            report_id=report_id,
            status=payload.get("status"),
            internal_admin_note=payload["internal_admin_note"] if "internal_admin_note" in payload else ...,
            db_path=_resolve_db_path(),
        )
        if not updated:
            err, status = not_found_error("Recommendation report")
            return _no_store(make_response(jsonify(err), status))
        return _no_store(make_response(jsonify({"ok": True, "report": updated}), 200))
    except StudentFeedbackError as exc:
        return _handle_domain_error(exc)
    except Exception:
        logger.exception("Unexpected error updating report status")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))
