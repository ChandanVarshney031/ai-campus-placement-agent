import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.elevator_pitch_trainer import (
    ElevatorPitchError,
    build_pitch_script,
    evaluate_pitch_take,
    get_pitch_history,
    get_shared_take,
)

elevator_pitch_bp = Blueprint("elevator_pitch", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@elevator_pitch_bp.route("/elevator-pitch-trainer", methods=["GET"])
def elevator_pitch_page():
    user_id = _resolve_user_id()
    history = get_pitch_history(user_id)
    default_script = build_pitch_script({})
    return render_template(
        "elevator_pitch_trainer.html",
        history=history,
        default_script=default_script,
    )


@elevator_pitch_bp.route("/elevator-pitch/share/<share_token>", methods=["GET"])
def shared_pitch_page(share_token: str):
    try:
        take = get_shared_take(share_token)
        return jsonify({"success": True, "best_take": take}), 200
    except ElevatorPitchError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@elevator_pitch_bp.route("/api/elevator-pitch/build-script", methods=["POST"])
def api_build_pitch_script():
    payload = request.get_json(silent=True) or {}
    script = build_pitch_script(payload)
    return jsonify({"success": True, "script": script}), 200


@elevator_pitch_bp.route("/api/elevator-pitch/evaluate", methods=["POST"])
def api_evaluate_pitch():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        take = evaluate_pitch_take(user_id, payload)
        return jsonify({"success": True, "take": take}), 201
    except ElevatorPitchError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@elevator_pitch_bp.route("/api/elevator-pitch/history", methods=["GET"])
def api_pitch_history():
    user_id = _resolve_user_id()
    history = get_pitch_history(user_id)
    return jsonify({"success": True, "history": history}), 200
