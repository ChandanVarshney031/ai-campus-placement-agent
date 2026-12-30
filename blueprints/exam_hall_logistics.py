import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.exam_hall_logistics import (
    ExamHallLogisticsError,
    create_drive_logistics,
    list_drive_logistics,
    submit_post_drive_checkin,
    update_drive_checklist,
)

exam_hall_bp = Blueprint("exam_hall", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@exam_hall_bp.route("/exam-hall-logistics", methods=["GET"])
def exam_hall_page():
    user_id = _resolve_user_id()
    drives = list_drive_logistics(user_id)
    return render_template("exam_hall_logistics.html", drives=drives)


@exam_hall_bp.route("/api/exam-hall/drives", methods=["GET", "POST"])
def api_exam_hall_drives():
    user_id = _resolve_user_id()
    if request.method == "GET":
        drives = list_drive_logistics(user_id)
        return jsonify({"success": True, "drives": drives}), 200

    payload = request.get_json(silent=True) or {}
    try:
        drive = create_drive_logistics(user_id, payload)
        return jsonify({"success": True, "drive": drive}), 201
    except ExamHallLogisticsError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@exam_hall_bp.route("/api/exam-hall/drives/<drive_id>/checklist", methods=["PATCH"])
def api_update_drive_checklist(drive_id: str):
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    checklist = payload.get("checklist") or []
    try:
        drive = update_drive_checklist(user_id, drive_id, checklist)
        return jsonify({"success": True, "drive": drive}), 200
    except ExamHallLogisticsError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@exam_hall_bp.route("/api/exam-hall/drives/<drive_id>/checkin", methods=["POST"])
def api_post_drive_checkin(drive_id: str):
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    status = str(payload.get("status") or "attended").strip().lower()
    notes = str(payload.get("notes") or "").strip()
    try:
        drive = submit_post_drive_checkin(user_id, drive_id, status, notes)
        return jsonify({"success": True, "drive": drive}), 200
    except ExamHallLogisticsError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
