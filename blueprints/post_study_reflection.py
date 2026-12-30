import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.post_study_reflection import (
    REFLECTION_TEMPLATES,
    generate_prompts_for_session,
    list_reflections,
    save_reflection,
)

post_study_reflection_bp = Blueprint("post_study_reflection", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@post_study_reflection_bp.route("/post-study-reflection", methods=["GET"])
def post_study_reflection_page():
    user_id = _resolve_user_id()
    history = list_reflections(user_id)
    return render_template(
        "post_study_reflection.html",
        templates=REFLECTION_TEMPLATES,
        history=history,
    )


@post_study_reflection_bp.route("/api/post-study-reflection/prompts", methods=["POST"])
def api_generate_prompts():
    payload = request.get_json(silent=True) or {}
    topic = str(payload.get("session_topic") or "today's topic")
    template_id = str(payload.get("template_id") or "feynman")
    prompts = generate_prompts_for_session(topic, template_id)
    return jsonify({"success": True, "prompts": prompts}), 200


@post_study_reflection_bp.route("/api/post-study-reflection", methods=["GET", "POST"])
def api_reflections():
    user_id = _resolve_user_id()
    if request.method == "GET":
        return jsonify({"success": True, "history": list_reflections(user_id)}), 200

    payload = request.get_json(silent=True) or {}
    entry = save_reflection(user_id, payload)
    return jsonify({"success": True, "reflection": entry}), 201
