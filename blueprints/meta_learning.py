import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.meta_learning_assessment import (
    META_QUESTIONS,
    get_meta_learning_profile,
    submit_meta_assessment,
)

meta_learning_bp = Blueprint("meta_learning", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@meta_learning_bp.route("/meta-learning-assessment", methods=["GET"])
def meta_learning_page():
    user_id = _resolve_user_id()
    profile = get_meta_learning_profile(user_id)
    return render_template(
        "meta_learning_assessment.html",
        questions=META_QUESTIONS,
        profile=profile,
    )


@meta_learning_bp.route("/api/meta-learning/submit", methods=["POST"])
def api_submit_meta_assessment():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    answers = payload.get("answers") or {}
    profile = submit_meta_assessment(user_id, answers)
    return jsonify({"success": True, "profile": profile}), 201
