import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.oop_pattern_drills import (
    OOP_DRILLS,
    OOPDrillError,
    get_drill_stats,
    submit_drill_answer,
)

oop_drills_bp = Blueprint("oop_drills", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@oop_drills_bp.route("/oop-pattern-drills", methods=["GET"])
def oop_drills_page():
    user_id = _resolve_user_id()
    stats = get_drill_stats(user_id)
    return render_template("oop_pattern_drills.html", drills=OOP_DRILLS, stats=stats)


@oop_drills_bp.route("/api/oop-drills/submit", methods=["POST"])
def api_submit_oop_drill():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    drill_id = str(payload.get("drill_id") or "").strip()
    selected = str(payload.get("selected_pattern") or "").strip()
    try:
        result = submit_drill_answer(user_id, drill_id, selected)
        return jsonify({"success": True, "result": result}), 201
    except OOPDrillError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
