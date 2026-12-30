import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.cognitive_load_estimator import (
    TOPIC_DIFFICULTY,
    estimate_session_load,
    get_load_dashboard,
)

cognitive_load_bp = Blueprint("cognitive_load", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@cognitive_load_bp.route("/cognitive-load-estimator", methods=["GET"])
def cognitive_load_page():
    user_id = _resolve_user_id()
    dashboard = get_load_dashboard(user_id)
    return render_template(
        "cognitive_load_estimator.html",
        topics=TOPIC_DIFFICULTY,
        dashboard=dashboard,
    )


@cognitive_load_bp.route("/api/cognitive-load/estimate", methods=["POST"])
def api_estimate_cognitive_load():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    result = estimate_session_load(user_id, payload)
    return jsonify({"success": True, "estimate": result}), 201
