import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.vark_learning_style import (
    VARK_QUESTIONS,
    VARKError,
    get_vark_profile,
    submit_vark_assessment,
)

vark_quiz_bp = Blueprint("vark_quiz", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@vark_quiz_bp.route("/vark-quiz", methods=["GET"])
def vark_quiz_page():
    user_id = _resolve_user_id()
    profile = get_vark_profile(user_id)
    return render_template(
        "vark_quiz.html",
        questions=VARK_QUESTIONS,
        profile=profile,
    )


@vark_quiz_bp.route("/api/vark/profile", methods=["GET"])
def api_get_vark_profile():
    user_id = _resolve_user_id()
    return jsonify({"success": True, "profile": get_vark_profile(user_id)}), 200


@vark_quiz_bp.route("/api/vark/submit", methods=["POST"])
def api_submit_vark():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        profile = submit_vark_assessment(user_id, payload)
        return jsonify({"success": True, "profile": profile}), 201
    except VARKError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
