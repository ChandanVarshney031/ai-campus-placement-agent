import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.coding_interview_debrief import (
    DEBRIEF_TEMPLATES,
    CodingDebriefError,
    create_debrief_entry,
    get_debrief_dashboard,
    mark_thank_you_sent,
)

coding_debrief_bp = Blueprint("coding_debrief", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@coding_debrief_bp.route("/coding-debrief-journal", methods=["GET"])
def coding_debrief_page():
    user_id = _resolve_user_id()
    dashboard = get_debrief_dashboard(user_id)
    return render_template(
        "coding_debrief_journal.html",
        templates=DEBRIEF_TEMPLATES,
        dashboard=dashboard,
    )


@coding_debrief_bp.route("/api/coding-debrief", methods=["GET", "POST"])
def api_coding_debrief():
    user_id = _resolve_user_id()
    if request.method == "GET":
        return jsonify({"success": True, "dashboard": get_debrief_dashboard(user_id)}), 200

    payload = request.get_json(silent=True) or {}
    try:
        entry = create_debrief_entry(user_id, payload)
        return jsonify({"success": True, "entry": entry}), 201
    except CodingDebriefError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@coding_debrief_bp.route("/api/coding-debrief/<debrief_id>/thank-you", methods=["POST"])
def api_mark_thank_you(debrief_id: str):
    user_id = _resolve_user_id()
    try:
        res = mark_thank_you_sent(user_id, debrief_id)
        return jsonify({"success": True, "result": res}), 200
    except CodingDebriefError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
