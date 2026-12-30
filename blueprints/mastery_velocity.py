import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.mastery_velocity import (
    DOMAINS,
    MasteryVelocityError,
    get_velocity_dashboard,
    record_mastery_event,
)

mastery_velocity_bp = Blueprint("mastery_velocity", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@mastery_velocity_bp.route("/mastery-velocity", methods=["GET"])
def mastery_velocity_page():
    user_id = _resolve_user_id()
    dashboard = get_velocity_dashboard(user_id)
    return render_template("mastery_velocity.html", dashboard=dashboard, domains=DOMAINS)


@mastery_velocity_bp.route("/api/mastery-velocity", methods=["GET", "POST"])
def api_mastery_velocity():
    user_id = _resolve_user_id()
    if request.method == "GET":
        return jsonify({"success": True, "dashboard": get_velocity_dashboard(user_id)}), 200

    payload = request.get_json(silent=True) or {}
    try:
        ev = record_mastery_event(user_id, payload)
        return jsonify({"success": True, "event": ev}), 201
    except MasteryVelocityError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
