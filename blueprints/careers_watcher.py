from __future__ import annotations

from flask import (
    Blueprint,
    g,
    jsonify,
    make_response,
    render_template,
    request,
    session as flask_session,
)

from utils.careers_page_watch_service import (
    CareersWatchError,
    add_careers_watch,
    delete_careers_watch,
    get_student_watches_state,
    mark_watch_notifications_read,
    run_due_careers_watch_checks,
    set_careers_watch_status,
)

careers_watcher_bp = Blueprint("careers_watcher", __name__)


def _resolve_student_id() -> str:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return "default_student"


def _no_store(resp):
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp


@careers_watcher_bp.route("/careers-watcher", methods=["GET"])
def careers_watcher_page():
    """Render the Target Company Careers Page Watcher page (#2704)."""
    student_id = _resolve_student_id()
    state = get_student_watches_state(student_id)
    resp = make_response(render_template("careers_watcher.html", state=state))
    return _no_store(resp)


@careers_watcher_bp.route("/api/careers-watcher/watches", methods=["GET", "POST"])
def api_careers_watches():
    """List watched careers pages or add a new target company URL."""
    student_id = _resolve_student_id()
    if request.method == "GET":
        state = get_student_watches_state(student_id)
        return _no_store(jsonify({"success": True, **state})), 200

    payload = request.get_json(silent=True) or {}
    try:
        state = add_careers_watch(
            student_id,
            company_name=str(payload.get("company_name") or ""),
            careers_url=str(payload.get("careers_url") or ""),
            role_keywords=str(payload.get("role_keywords") or ""),
        )
        return _no_store(jsonify({"success": True, **state})), 201
    except CareersWatchError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@careers_watcher_bp.route("/api/careers-watcher/watches/<watch_id>", methods=["PATCH", "DELETE"])
def api_manage_careers_watch(watch_id: str):
    """Pause, resume, or delete a watched careers page owned by the student."""
    student_id = _resolve_student_id()
    try:
        if request.method == "DELETE":
            state = delete_careers_watch(student_id, watch_id)
            return _no_store(jsonify({"success": True, **state})), 200

        payload = request.get_json(silent=True) or {}
        state = set_careers_watch_status(
            student_id,
            watch_id,
            str(payload.get("status") or ""),
        )
        return _no_store(jsonify({"success": True, **state})), 200
    except CareersWatchError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@careers_watcher_bp.route("/api/careers-watcher/check-now", methods=["POST"])
def api_run_careers_watch_checks():
    """Run active careers page checks respecting robots.txt and 1/hour/host limit."""
    student_id = _resolve_student_id()
    summary = run_due_careers_watch_checks(student_id=student_id)
    state = get_student_watches_state(student_id)
    return _no_store(jsonify({"success": True, "summary": summary, **state})), 200


@careers_watcher_bp.route("/api/careers-watcher/notifications/read", methods=["POST"])
def api_mark_careers_notifications_read():
    """Mark all careers page change notifications read for this student."""
    student_id = _resolve_student_id()
    state = mark_watch_notifications_read(student_id)
    return _no_store(jsonify({"success": True, **state})), 200
