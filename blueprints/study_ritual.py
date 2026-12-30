import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.study_ritual_debrief import (
    StudyRitualError,
    get_ritual_dashboard,
    save_ritual_prompts,
    submit_debrief,
)

study_ritual_bp = Blueprint("study_ritual", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@study_ritual_bp.route("/study-rituals", methods=["GET"])
def study_rituals_page():
    user_id = _resolve_user_id()
    dashboard = get_ritual_dashboard(user_id)
    return render_template("study_ritual_debrief.html", dashboard=dashboard)


@study_ritual_bp.route("/api/study-rituals/prompts", methods=["POST"])
def api_save_ritual_prompts():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    prompts = payload.get("prompts") or []
    if isinstance(prompts, str):
        prompts = [line.strip() for line in prompts.splitlines() if line.strip()]
    try:
        saved = save_ritual_prompts(user_id, prompts)
        return jsonify({"success": True, "prompts": saved}), 200
    except StudyRitualError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@study_ritual_bp.route("/api/study-rituals/debrief", methods=["POST"])
def api_submit_debrief():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        debrief = submit_debrief(user_id, payload)
        return jsonify({"success": True, "debrief": debrief}), 201
    except StudyRitualError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
