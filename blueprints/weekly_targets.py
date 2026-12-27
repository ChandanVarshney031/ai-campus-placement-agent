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

from utils.weekly_targets_service import (
    WeeklyTargetsError,
    clear_weekly_targets,
    evaluate_and_send_midweek_reminder,
    get_weekly_momentum_state,
    log_networking_message,
    save_weekly_targets,
)

weekly_targets_bp = Blueprint("weekly_targets", __name__)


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


@weekly_targets_bp.route("/weekly-targets", methods=["GET"])
def weekly_targets_page():
    """Render the Weekly Application & Networking Targets + Streak page (#2706)."""
    student_id = _resolve_student_id()
    state = get_weekly_momentum_state(student_id)
    resp = make_response(render_template("weekly_targets.html", state=state))
    return _no_store(resp)


@weekly_targets_bp.route("/api/weekly-targets/state", methods=["GET"])
def api_weekly_targets_state():
    """Return weekly targets, tracker/outreach counts for this week, streak, and settings."""
    student_id = _resolve_student_id()
    state = get_weekly_momentum_state(student_id)
    return _no_store(jsonify({"success": True, "state": state})), 200


@weekly_targets_bp.route("/api/weekly-targets/targets", methods=["POST", "DELETE"])
def api_manage_weekly_targets():
    """Set, change, or clear weekly application & networking targets."""
    student_id = _resolve_student_id()
    if request.method == "DELETE":
        state = clear_weekly_targets(student_id)
        return _no_store(jsonify({"success": True, "state": state})), 200

    payload = request.get_json(silent=True) or {}
    try:
        state = save_weekly_targets(
            student_id,
            applications_target=payload.get("applications_target"),
            networking_target=payload.get("networking_target"),
            midweek_reminder_enabled=bool(payload.get("midweek_reminder_enabled", False)),
        )
        return _no_store(jsonify({"success": True, "state": state})), 200
    except WeeklyTargetsError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@weekly_targets_bp.route("/api/weekly-targets/clear", methods=["POST"])
def api_clear_weekly_targets():
    """Clear active weekly targets cleanly."""
    student_id = _resolve_student_id()
    state = clear_weekly_targets(student_id)
    return _no_store(jsonify({"success": True, "state": state})), 200


@weekly_targets_bp.route("/api/weekly-targets/networking", methods=["POST"])
def api_log_networking_message():
    """Log an outreach / networking message toward this week's target."""
    student_id = _resolve_student_id()
    payload = request.get_json(silent=True) or {}
    state = log_networking_message(
        student_id,
        recipient_name=str(payload.get("recipient_name") or ""),
        company=str(payload.get("company") or ""),
        channel=str(payload.get("channel") or "LinkedIn"),
        sent_date=payload.get("sent_date"),
        notes=str(payload.get("notes") or ""),
    )
    return _no_store(jsonify({"success": True, "state": state})), 201


@weekly_targets_bp.route("/api/weekly-targets/midweek-reminder", methods=["POST"])
def api_trigger_midweek_reminder():
    """Evaluate and optionally dispatch a midweek reminder respecting notification settings."""
    student_id = _resolve_student_id()
    result = evaluate_and_send_midweek_reminder(student_id)
    return _no_store(jsonify({"success": True, "reminder": result})), 200
