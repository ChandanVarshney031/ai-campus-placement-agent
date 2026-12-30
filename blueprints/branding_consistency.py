import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.branding_consistency_checker import (
    SOURCES,
    BrandingConsistencyError,
    get_latest_consistency_report,
    get_recheck_cadence,
    run_consistency_audit,
    set_recheck_cadence,
    toggle_fix_item,
)

branding_consistency_bp = Blueprint("branding_consistency", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@branding_consistency_bp.route("/branding-consistency", methods=["GET"])
def branding_consistency_page():
    user_id = _resolve_user_id()
    report = get_latest_consistency_report(user_id)
    cadence = get_recheck_cadence(user_id)
    return render_template(
        "branding_consistency.html",
        sources=SOURCES,
        report=report,
        cadence=cadence,
    )


@branding_consistency_bp.route("/api/branding-consistency/audit", methods=["GET", "POST"])
def api_branding_consistency_audit():
    user_id = _resolve_user_id()
    if request.method == "GET":
        report = get_latest_consistency_report(user_id)
        return jsonify({"success": True, "report": report}), 200

    payload = request.get_json(silent=True) or {}
    try:
        report = run_consistency_audit(user_id, payload)
        return jsonify({"success": True, "report": report}), 201
    except BrandingConsistencyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@branding_consistency_bp.route("/api/branding-consistency/fixes/<fix_id>", methods=["PATCH"])
def api_toggle_branding_fix(fix_id: str):
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    completed = payload.get("completed") if "completed" in payload else None
    try:
        fix = toggle_fix_item(
            user_id,
            fix_id,
            completed=bool(completed) if completed is not None else None,
        )
        return jsonify({"success": True, "fix": fix}), 200
    except BrandingConsistencyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@branding_consistency_bp.route("/api/branding-consistency/cadence", methods=["GET", "POST"])
def api_branding_cadence():
    user_id = _resolve_user_id()
    if request.method == "GET":
        cadence = get_recheck_cadence(user_id)
        return jsonify({"success": True, "cadence": cadence}), 200

    payload = request.get_json(silent=True) or {}
    cadence_days = payload.get("cadence_days", 60)
    cadence = set_recheck_cadence(user_id, cadence_days=cadence_days)
    return jsonify({"success": True, "cadence": cadence}), 200
