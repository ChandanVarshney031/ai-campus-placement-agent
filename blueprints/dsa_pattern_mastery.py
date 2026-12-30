import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.dsa_pattern_mastery import (
    PatternMasteryError,
    get_mastery_dashboard,
    record_problem_review,
)

dsa_pattern_mastery_bp = Blueprint("dsa_pattern_mastery", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@dsa_pattern_mastery_bp.route("/dsa-pattern-mastery", methods=["GET"])
def dsa_pattern_mastery_page():
    user_id = _resolve_user_id()
    dashboard = get_mastery_dashboard(user_id)
    return render_template("dsa_pattern_mastery.html", dashboard=dashboard)


@dsa_pattern_mastery_bp.route("/api/dsa-patterns/dashboard", methods=["GET"])
def api_dsa_pattern_dashboard():
    user_id = _resolve_user_id()
    dashboard = get_mastery_dashboard(user_id)
    return jsonify({"success": True, "dashboard": dashboard}), 200


@dsa_pattern_mastery_bp.route("/api/dsa-patterns/review", methods=["POST"])
def api_record_dsa_review():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    problem_id = str(payload.get("problem_id") or "").strip()
    quality = str(payload.get("quality") or "good").strip()
    try:
        review = record_problem_review(user_id, problem_id, quality=quality)
        dashboard = get_mastery_dashboard(user_id)
        return jsonify({"success": True, "review": review, "dashboard": dashboard}), 200
    except PatternMasteryError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
