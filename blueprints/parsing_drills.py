import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.parsing_drills import (
    ParsingDrillError,
    list_parsing_exercises,
    verify_parsing_output,
)

parsing_drills_bp = Blueprint("parsing_drills", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@parsing_drills_bp.route("/parsing-drills", methods=["GET"])
def parsing_drills_page():
    fmt = request.args.get("format")
    track = request.args.get("track")
    exercises = list_parsing_exercises(fmt=fmt, track=track)
    return render_template("parsing_drills.html", exercises=exercises)


@parsing_drills_bp.route("/api/parsing-drills/verify", methods=["POST"])
def api_verify_parsing():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    exercise_id = str(payload.get("exercise_id") or "").strip()
    user_output = str(payload.get("output") or "")
    elapsed = int(payload.get("elapsed_seconds", 0))
    try:
        result = verify_parsing_output(user_id, exercise_id, user_output, elapsed_seconds=elapsed)
        return jsonify({"success": True, "result": result}), 200
    except ParsingDrillError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
