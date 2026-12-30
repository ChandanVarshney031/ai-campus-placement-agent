import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.interview_slot_optimizer import (
    InterviewOptimizerError,
    delete_interview_slot,
    import_interview_slot,
    optimize_prep_schedule,
)

interview_optimizer_bp = Blueprint("interview_optimizer", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@interview_optimizer_bp.route("/interview-slot-optimizer", methods=["GET"])
def interview_optimizer_page():
    user_id = _resolve_user_id()
    plan = optimize_prep_schedule(user_id)
    return render_template("interview_slot_optimizer.html", plan=plan)


@interview_optimizer_bp.route("/api/interview-optimizer/slots", methods=["GET", "POST"])
def api_interview_slots():
    user_id = _resolve_user_id()
    if request.method == "GET":
        buffer_minutes = request.args.get("buffer_minutes", 20)
        plan = optimize_prep_schedule(user_id, buffer_minutes=buffer_minutes)
        return jsonify({"success": True, "plan": plan}), 200

    payload = request.get_json(silent=True) or {}
    try:
        slot = import_interview_slot(user_id, payload)
        plan = optimize_prep_schedule(user_id)
        return jsonify({"success": True, "slot": slot, "plan": plan}), 201
    except InterviewOptimizerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@interview_optimizer_bp.route("/api/interview-optimizer/slots/<slot_id>", methods=["DELETE"])
def api_delete_interview_slot(slot_id: str):
    user_id = _resolve_user_id()
    delete_interview_slot(user_id, slot_id)
    plan = optimize_prep_schedule(user_id)
    return jsonify({"success": True, "plan": plan}), 200
