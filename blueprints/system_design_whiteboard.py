import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.system_design_whiteboard import (
    PATTERN_TEMPLATES,
    WhiteboardError,
    evaluate_whiteboard_submission,
    list_review_history,
)

system_design_bp = Blueprint("system_design", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@system_design_bp.route("/system-design-whiteboard", methods=["GET"])
def system_design_whiteboard_page():
    user_id = _resolve_user_id()
    history = list_review_history(user_id)
    return render_template(
        "system_design_whiteboard.html",
        templates=PATTERN_TEMPLATES,
        history=history,
    )


@system_design_bp.route("/api/system-design/review", methods=["POST"])
def api_evaluate_whiteboard():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        review = evaluate_whiteboard_submission(user_id, payload)
        return jsonify({"success": True, "review": review}), 201
    except WhiteboardError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@system_design_bp.route("/api/system-design/history", methods=["GET"])
def api_whiteboard_history():
    user_id = _resolve_user_id()
    history = list_review_history(user_id)
    return jsonify({"success": True, "history": history}), 200
