import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.caffeine_alertness import (
    BEVERAGE_MG,
    get_caffeine_dashboard,
    log_caffeine_intake,
)

caffeine_optimizer_bp = Blueprint("caffeine_optimizer", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@caffeine_optimizer_bp.route("/caffeine-alertness-optimizer", methods=["GET"])
def caffeine_optimizer_page():
    user_id = _resolve_user_id()
    dashboard = get_caffeine_dashboard(user_id)
    return render_template(
        "caffeine_optimizer.html",
        beverages=BEVERAGE_MG,
        dashboard=dashboard,
    )


@caffeine_optimizer_bp.route("/api/caffeine-optimizer/log", methods=["POST"])
def api_log_caffeine():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    dashboard = log_caffeine_intake(user_id, payload)
    return jsonify({"success": True, "dashboard": dashboard}), 201
