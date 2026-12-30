import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.pre_study_ritual_generator import (
    RITUAL_TEMPLATES,
    get_ritual_stats,
    log_ritual_completion,
)

pre_study_ritual_bp = Blueprint("pre_study_ritual", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@pre_study_ritual_bp.route("/pre-study-ritual-generator", methods=["GET"])
def pre_study_ritual_page():
    user_id = _resolve_user_id()
    stats = get_ritual_stats(user_id)
    return render_template(
        "pre_study_ritual.html",
        templates=RITUAL_TEMPLATES,
        stats=stats,
    )


@pre_study_ritual_bp.route("/api/pre-study-ritual/log", methods=["POST"])
def api_log_ritual():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    stats = log_ritual_completion(user_id, payload)
    return jsonify({"success": True, "stats": stats}), 201
