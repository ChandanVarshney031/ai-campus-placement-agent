import uuid
from flask import Blueprint, jsonify, render_template, session

from utils.streak_freeze import (
    StreakFreezeError,
    activate_streak_freeze,
    get_streak_status,
    resume_streak,
)

streak_freeze_bp = Blueprint("streak_freeze", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@streak_freeze_bp.route("/study-streak-freeze", methods=["GET"])
def streak_freeze_page():
    user_id = _resolve_user_id()
    status = get_streak_status(user_id)
    return render_template("streak_freeze.html", status=status)


@streak_freeze_bp.route("/api/streak-freeze/activate", methods=["POST"])
def api_activate_freeze():
    user_id = _resolve_user_id()
    try:
        status = activate_streak_freeze(user_id)
        return jsonify({"success": True, "status": status}), 200
    except StreakFreezeError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@streak_freeze_bp.route("/api/streak-freeze/resume", methods=["POST"])
def api_resume_streak():
    user_id = _resolve_user_id()
    status = resume_streak(user_id)
    return jsonify({"success": True, "status": status}), 200
