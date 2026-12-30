import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.sleep_quality_tracker import get_sleep_dashboard, log_sleep_entry

sleep_tracker_bp = Blueprint("sleep_tracker", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@sleep_tracker_bp.route("/sleep-quality-tracker", methods=["GET"])
def sleep_tracker_page():
    user_id = _resolve_user_id()
    dashboard = get_sleep_dashboard(user_id)
    return render_template("sleep_quality_tracker.html", dashboard=dashboard)


@sleep_tracker_bp.route("/api/sleep-tracker/log", methods=["POST"])
def api_log_sleep():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    dashboard = log_sleep_entry(user_id, payload)
    return jsonify({"success": True, "dashboard": dashboard}), 201


@sleep_tracker_bp.route("/api/sleep-tracker/wearable-sync", methods=["POST"])
def api_wearable_sync():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    payload.setdefault("source", "apple_health")
    dashboard = log_sleep_entry(user_id, payload)
    return jsonify({"success": True, "dashboard": dashboard}), 201
