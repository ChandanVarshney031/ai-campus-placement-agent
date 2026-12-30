import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.session_quality_rating import get_rating_dashboard, submit_session_rating

session_quality_bp = Blueprint("session_quality", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@session_quality_bp.route("/session-quality-rating", methods=["GET"])
def session_quality_page():
    user_id = _resolve_user_id()
    dashboard = get_rating_dashboard(user_id)
    return render_template("session_quality_rating.html", dashboard=dashboard)


@session_quality_bp.route("/api/session-quality/rate", methods=["POST"])
def api_rate_session():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    dashboard = submit_session_rating(user_id, payload)
    return jsonify({"success": True, "dashboard": dashboard}), 201
