"""Placement Preparation Progress Tracker Blueprint.

Serves the centralized student preparation progress dashboard and versioned
read-only JSON APIs scoped strictly to the authenticated student (or clearly
labeled synthetic demo data in demo mode).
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
    validation_error,
)
from utils.demo_mode import is_demo_session
from utils.placement_progress_service import (
    build_placement_progress,
    sync_roadmap_task_progress,
)
from utils.rate_limiter import rate_limit

logger = logging.getLogger(__name__)

placement_progress_bp = Blueprint("placement_progress", __name__)


def _no_store(response: Any) -> Any:
    """Prevent caching of private student preparation metrics."""
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


def _resolve_session_student() -> Tuple[Optional[str], bool]:
    """Return `(student_id, is_demo)` strictly from server-side session state."""
    if is_demo_session(flask_session):
        return "demo_visitor", True

    user_obj = flask_session.get("user")
    if isinstance(user_obj, dict) and user_obj.get("id"):
        return str(user_obj["id"]).strip() or None, False

    raw_uid = flask_session.get("user_id")
    if raw_uid and str(raw_uid).strip():
        return str(raw_uid).strip(), False

    return None, False


def _reject_cross_student_param(
    session_student_id: str,
    payload: Optional[Dict[str, Any]] = None,
) -> Optional[Tuple[Dict[str, Any], int]]:
    """Reject requests that explicitly attempt to query another student's ID."""
    req_sid = (request.args.get("student_id") or "").strip()
    if not req_sid and isinstance(payload, dict) and payload.get("student_id"):
        req_sid = str(payload.get("student_id")).strip()
    if req_sid and req_sid != session_student_id:
        return build_api_error(
            "forbidden",
            "You may only access your own placement progress data.",
            http_status=403,
        )
    return None


def _parse_int_arg(name: str, default: int) -> int:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _request_progress_data(
    student_id: str,
    *,
    is_demo: bool,
) -> Dict[str, Any]:
    date_range = request.args.get("range", "all")
    week_period = request.args.get("week", "last_7_days")
    category = request.args.get("category", "all")
    limit = _parse_int_arg("limit", 50)
    offset = _parse_int_arg("offset", 0)
    browser_tz = (flask_session.get("user_timezone") or "").strip() or None
    db_path = current_app.config.get("DATABASE_PATH")

    # Let service use default DB resolution unless tests override DATABASE_PATH to a temp file
    effective_db_path = str(db_path) if db_path and current_app.config.get("USE_APP_DB_PATH") else None

    return build_placement_progress(
        student_id=student_id,
        date_range=date_range,
        week_period=week_period,
        timeline_category=category,
        limit=limit,
        offset=offset,
        browser_timezone=browser_tz,
        db_path=effective_db_path,
        is_demo=is_demo,
    )


def _authorize_api_request(
    payload: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[str], bool, Optional[Tuple[Any, int]]]:
    student_id, is_demo = _resolve_session_student()
    if not student_id:
        err_payload, status = unauthorized_error("Authentication required.")
        return None, False, (_no_store(jsonify(err_payload)), status)

    mismatch = _reject_cross_student_param(student_id, payload=payload)
    if mismatch is not None:
        err_payload, status = mismatch
        return None, False, (_no_store(jsonify(err_payload)), status)

    return student_id, is_demo, None


@placement_progress_bp.route("/placement-progress", methods=["GET"])
def placement_progress_view():
    """Render the centralized Placement Preparation Progress Tracker dashboard."""
    student_id, is_demo = _resolve_session_student()
    if not student_id:
        return redirect(url_for("login", next="/placement-progress"))

    mismatch = _reject_cross_student_param(student_id)
    if mismatch is not None:
        return _no_store(make_response("Forbidden: cannot view another student's progress.", 403))

    initial_range = (request.args.get("range") or "all").strip().lower()
    initial_week = (request.args.get("week") or "last_7_days").strip().lower()
    initial_category = (request.args.get("category") or "all").strip().lower()

    resp = make_response(
        render_template(
            "placement_progress.html",
            is_demo=is_demo,
            initial_range=initial_range,
            initial_week=initial_week,
            initial_category=initial_category,
            user_name=flask_session.get("user_name") or ("Demo Visitor" if is_demo else "Student"),
        )
    )
    return _no_store(resp)


@placement_progress_bp.route("/api/v1/placement-progress/overview", methods=["GET"])
@rate_limit(scope="placement_progress", max_requests=60, window_seconds=60, is_api=True)
def api_placement_progress_overview():
    """Return full student-scoped placement progress overview across all modules."""
    student_id, is_demo, err_resp = _authorize_api_request()
    if err_resp is not None:
        return err_resp
    assert student_id is not None

    try:
        data = _request_progress_data(student_id, is_demo=is_demo)
        return _no_store(jsonify({"success": True, **data})), 200
    except Exception:
        logger.exception("Failed building placement progress overview")
        payload, status = internal_server_error(request.headers.get("X-Request-ID"))
        return _no_store(jsonify(payload)), status


@placement_progress_bp.route("/api/v1/placement-progress/history", methods=["GET"])
@rate_limit(scope="placement_progress", max_requests=60, window_seconds=60, is_api=True)
def api_placement_progress_history():
    """Return historical trend records and activity timeline filtered by module/category."""
    student_id, is_demo, err_resp = _authorize_api_request()
    if err_resp is not None:
        return err_resp
    assert student_id is not None

    module = (request.args.get("module") or "all").strip().lower()
    try:
        data = _request_progress_data(student_id, is_demo=is_demo)
        if module == "resume":
            history_payload: Dict[str, Any] = {"resume": data["resume"]}
        elif module == "interviews":
            history_payload = {"interviews": data["interviews"]}
        elif module == "coding":
            history_payload = {"coding": data["coding"]}
        elif module == "aptitude":
            history_payload = {"aptitude": data["aptitude"]}
        elif module == "timeline":
            history_payload = {
                "recent_activities": data["recent_activities"],
                "timeline_categories": data["timeline_categories"],
            }
        else:
            history_payload = {
                "resume": data["resume"],
                "interviews": data["interviews"],
                "coding": data["coding"],
                "aptitude": data["aptitude"],
                "recent_activities": data["recent_activities"],
                "timeline_categories": data["timeline_categories"],
            }
        from utils.pagination_helper import build_pagination_headers, parse_list_limit_params

        limit_params = parse_list_limit_params(request.args)
        response_payload: Dict[str, Any] = {
            "success": True,
            "is_demo": data["is_demo"],
            "date_range": data["date_range"],
            "module": module,
            "pagination": {
                "limit": limit_params.limit,
                "default_limit": limit_params.default_limit,
                "max_limit": limit_params.max_limit,
                "offset": limit_params.offset,
                "clamped": limit_params.was_clamped,
                **({"notice": limit_params.clamp_reason} if limit_params.clamp_reason else {}),
            },
            **history_payload,
        }
        if limit_params.clamp_reason:
            response_payload["limit_notice"] = limit_params.clamp_reason
        resp = _no_store(jsonify(response_payload))
        for hk, hv in build_pagination_headers(limit_params).items():
            resp.headers[hk] = hv
        return resp, 200
    except Exception:
        logger.exception("Failed building placement progress history")
        payload, status = internal_server_error(request.headers.get("X-Request-ID"))
        return _no_store(jsonify(payload)), status


@placement_progress_bp.route("/api/v1/placement-progress/weekly", methods=["GET"])
@rate_limit(scope="placement_progress", max_requests=60, window_seconds=60, is_api=True)
def api_placement_progress_weekly():
    """Return weekly activity summary and comparison against the prior 7-day window."""
    student_id, is_demo, err_resp = _authorize_api_request()
    if err_resp is not None:
        return err_resp
    assert student_id is not None

    try:
        data = _request_progress_data(student_id, is_demo=is_demo)
        return _no_store(
            jsonify(
                {
                    "success": True,
                    "is_demo": data["is_demo"],
                    "timezone": data["timezone"],
                    "weekly": data["weekly"],
                }
            )
        ), 200
    except Exception:
        logger.exception("Failed building weekly placement progress summary")
        payload, status = internal_server_error(request.headers.get("X-Request-ID"))
        return _no_store(jsonify(payload)), status


@placement_progress_bp.route("/api/v1/placement-progress/insights", methods=["GET"])
@rate_limit(scope="placement_progress", max_requests=60, window_seconds=60, is_api=True)
def api_placement_progress_insights():
    """Return deterministic, record-traceable insights and overall dimension breakdown."""
    student_id, is_demo, err_resp = _authorize_api_request()
    if err_resp is not None:
        return err_resp
    assert student_id is not None

    try:
        data = _request_progress_data(student_id, is_demo=is_demo)
        return _no_store(
            jsonify(
                {
                    "success": True,
                    "is_demo": data["is_demo"],
                    "overall": data["overall"],
                    "insights": data["insights"],
                }
            )
        ), 200
    except Exception:
        logger.exception("Failed building placement progress insights")
        payload, status = internal_server_error(request.headers.get("X-Request-ID"))
        return _no_store(jsonify(payload)), status


@placement_progress_bp.route("/api/v1/placement-progress/roadmap/sync", methods=["POST"])
@rate_limit(scope="placement_progress_sync", max_requests=30, window_seconds=60, is_api=True)
def api_placement_progress_roadmap_sync():
    """Persist localStorage roadmap task completions for an analysis owned by the student."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        err_payload, status = validation_error("A valid JSON request body is required.")
        return _no_store(jsonify(err_payload)), status

    student_id, is_demo, err_resp = _authorize_api_request(payload=payload)
    if err_resp is not None:
        return err_resp
    assert student_id is not None

    if is_demo:
        err_payload, status = build_api_error(
            "demo_read_only",
            "Roadmap syncing is disabled in demo mode.",
            http_status=403,
        )
        return _no_store(jsonify(err_payload)), status

    analysis_id = str(payload.get("analysis_id") or "").strip()
    if not analysis_id:
        err_payload, status = validation_error("analysis_id is required.", field="analysis_id")
        return _no_store(jsonify(err_payload)), status

    completed_task_ids = payload.get("completed_task_ids")
    if not isinstance(completed_task_ids, list):
        err_payload, status = validation_error(
            "completed_task_ids must be a list of task ID strings.",
            field="completed_task_ids",
        )
        return _no_store(jsonify(err_payload)), status

    replace = bool(payload.get("replace", False))
    db_path = current_app.config.get("DATABASE_PATH")
    effective_db_path = str(db_path) if db_path and current_app.config.get("USE_APP_DB_PATH") else None

    try:
        synced = sync_roadmap_task_progress(
            student_id=student_id,
            analysis_id=analysis_id,
            completed_task_ids=completed_task_ids,
            replace=replace,
            db_path=effective_db_path,
        )
        return _no_store(jsonify({"success": True, "roadmap": synced})), 200
    except ValueError as exc:
        err_payload, status = validation_error(str(exc))
        return _no_store(jsonify(err_payload)), status
    except LookupError:
        err_payload, status = not_found_error("Analysis")
        return _no_store(jsonify(err_payload)), status
    except PermissionError as exc:
        err_payload, status = build_api_error("forbidden", str(exc), http_status=403)
        return _no_store(jsonify(err_payload)), status
    except RuntimeError as exc:
        err_payload, status = build_api_error("service_unavailable", str(exc), http_status=503)
        return _no_store(jsonify(err_payload)), status
    except Exception:
        logger.exception("Failed syncing roadmap task progress")
        err_payload, status = internal_server_error(request.headers.get("X-Request-ID"))
        return _no_store(jsonify(err_payload)), status
