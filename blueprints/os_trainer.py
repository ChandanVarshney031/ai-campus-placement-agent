import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.os_concepts_trainer import (
    OS_LESSONS,
    OS_QUIZ,
    OSTrainerError,
    record_os_srs_review,
    simulate_paging,
)

os_trainer_bp = Blueprint("os_trainer", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@os_trainer_bp.route("/os-concepts-trainer", methods=["GET"])
def os_concepts_page():
    return render_template("os_concepts_trainer.html", lessons=OS_LESSONS, quiz=OS_QUIZ)


@os_trainer_bp.route("/api/os-trainer/simulate-paging", methods=["POST"])
def api_simulate_paging():
    payload = request.get_json(silent=True) or {}
    ref = str(payload.get("reference_string") or "")
    frames = int(payload.get("frames", 3))
    policy = str(payload.get("policy") or "lru")
    try:
        result = simulate_paging(ref, frames=frames, policy=policy)
        return jsonify({"success": True, "simulation": result}), 200
    except OSTrainerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@os_trainer_bp.route("/api/os-trainer/srs", methods=["POST"])
def api_os_srs():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    topic_id = str(payload.get("topic_id") or "paging")
    quality = str(payload.get("quality") or "good")
    res = record_os_srs_review(user_id, topic_id, quality=quality)
    return jsonify({"success": True, "srs": res}), 200
