import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.habit_stacking import (
    HabitStackError,
    create_implementation_intention,
    list_intentions_dashboard,
    record_adherence_checkin,
)

habit_stacking_bp = Blueprint("habit_stacking", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@habit_stacking_bp.route("/habit-stacking", methods=["GET"])
def habit_stacking_page():
    user_id = _resolve_user_id()
    dashboard = list_intentions_dashboard(user_id)
    return render_template("habit_stacking.html", dashboard=dashboard)


@habit_stacking_bp.route("/api/habit-stacking/intentions", methods=["GET", "POST"])
def api_habit_intentions():
    user_id = _resolve_user_id()
    if request.method == "GET":
        return jsonify({"success": True, "dashboard": list_intentions_dashboard(user_id)}), 200

    payload = request.get_json(silent=True) or {}
    try:
        item = create_implementation_intention(user_id, payload)
        return jsonify({"success": True, "intention": item}), 201
    except HabitStackError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@habit_stacking_bp.route("/api/habit-stacking/intentions/<intention_id>/checkin", methods=["POST"])
def api_habit_checkin(intention_id: str):
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    completed = bool(payload.get("completed", True))
    try:
        res = record_adherence_checkin(user_id, intention_id, completed=completed)
        return jsonify({"success": True, "result": res}), 200
    except HabitStackError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
