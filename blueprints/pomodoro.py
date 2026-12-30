import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.pomodoro_timer import get_pomodoro_dashboard, log_pomodoro_session

pomodoro_bp = Blueprint("pomodoro", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@pomodoro_bp.route("/pomodoro-timer", methods=["GET"])
def pomodoro_page():
    user_id = _resolve_user_id()
    dashboard = get_pomodoro_dashboard(user_id)
    return render_template("pomodoro_timer.html", dashboard=dashboard)


@pomodoro_bp.route("/api/pomodoro/log", methods=["POST"])
def api_log_pomodoro():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    dashboard = log_pomodoro_session(user_id, payload)
    return jsonify({"success": True, "dashboard": dashboard}), 201
