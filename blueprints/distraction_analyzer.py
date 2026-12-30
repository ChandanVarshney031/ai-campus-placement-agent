import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.distraction_analyzer import (
    COUNTERMEASURES,
    get_distraction_analytics,
    log_distraction,
)

distraction_analyzer_bp = Blueprint("distraction_analyzer", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@distraction_analyzer_bp.route("/distraction-analyzer", methods=["GET"])
def distraction_analyzer_page():
    user_id = _resolve_user_id()
    analytics = get_distraction_analytics(user_id)
    return render_template(
        "distraction_analyzer.html",
        analytics=analytics,
        categories=list(COUNTERMEASURES.keys()),
    )


@distraction_analyzer_bp.route("/api/distractions", methods=["GET", "POST"])
def api_distractions():
    user_id = _resolve_user_id()
    if request.method == "GET":
        return jsonify({"success": True, "analytics": get_distraction_analytics(user_id)}), 200

    payload = request.get_json(silent=True) or {}
    entry = log_distraction(user_id, payload)
    return jsonify({"success": True, "entry": entry}), 201
