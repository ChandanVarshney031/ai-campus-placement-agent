import uuid
from flask import Blueprint, Response, jsonify, render_template, request, session

from utils.digital_footprint_audit import (
    AUDIT_CATEGORIES,
    DigitalFootprintError,
    export_reaudit_ics,
    get_latest_audit_report,
    get_reaudit_reminder,
    set_reaudit_reminder,
    submit_audit_findings,
    toggle_checklist_item,
)

digital_footprint_bp = Blueprint("digital_footprint", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@digital_footprint_bp.route("/digital-footprint-audit", methods=["GET"])
def digital_footprint_page():
    user_id = _resolve_user_id()
    report = get_latest_audit_report(user_id)
    reminder = get_reaudit_reminder(user_id)
    return render_template(
        "digital_footprint_audit.html",
        categories=AUDIT_CATEGORIES,
        report=report,
        reminder=reminder,
    )


@digital_footprint_bp.route("/api/digital-footprint/audit", methods=["GET", "POST"])
def api_digital_footprint_audit():
    user_id = _resolve_user_id()
    if request.method == "GET":
        report = get_latest_audit_report(user_id)
        return jsonify({"success": True, "report": report}), 200

    payload = request.get_json(silent=True) or {}
    try:
        report = submit_audit_findings(user_id, payload)
        return jsonify({"success": True, "report": report}), 201
    except DigitalFootprintError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@digital_footprint_bp.route("/api/digital-footprint/checklist/<item_id>", methods=["PATCH"])
def api_toggle_checklist_item(item_id: str):
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    completed = payload.get("completed") if "completed" in payload else None
    try:
        item = toggle_checklist_item(
            user_id,
            item_id,
            completed=bool(completed) if completed is not None else None,
        )
        return jsonify({"success": True, "item": item}), 200
    except DigitalFootprintError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@digital_footprint_bp.route("/api/digital-footprint/reminder", methods=["GET", "POST"])
def api_reaudit_reminder():
    user_id = _resolve_user_id()
    if request.method == "GET":
        reminder = get_reaudit_reminder(user_id)
        return jsonify({"success": True, "reminder": reminder}), 200

    payload = request.get_json(silent=True) or {}
    cadence_days = payload.get("cadence_days", 90)
    email_opt_in = bool(payload.get("email_opt_in", False))
    reminder = set_reaudit_reminder(user_id, cadence_days=cadence_days, email_opt_in=email_opt_in)
    return jsonify({"success": True, "reminder": reminder}), 200


@digital_footprint_bp.route("/api/digital-footprint/reminder/ics", methods=["GET"])
def api_export_reaudit_ics():
    user_id = _resolve_user_id()
    ics_content = export_reaudit_ics(user_id)
    return Response(
        ics_content,
        mimetype="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="digital_footprint_reaudit.ics"'
        },
    )
