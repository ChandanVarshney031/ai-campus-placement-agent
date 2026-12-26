"""
Campus Drive Registration & Live Coordinator Roster Blueprint (#2436)
===================================================================
Allows placement coordinators/admins to open drive registrations with
deadlines and eligibility rules, monitor live participant counts/lists, and
allows eligible students to register or withdraw before the deadline.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, Optional, Tuple

from flask import (
    Blueprint,
    jsonify,
    render_template,
    request,
    session as flask_session,
)

import config
from utils.drive_registration_service import (
    DriveRegistrationError,
    get_coordinator_drive_roster,
    list_coordinator_drives,
    list_drives_for_student,
    normalize_actor_role,
    open_drive_registration,
    register_for_drive,
    seed_sample_drive_campaigns_if_empty,
    set_drive_registration_open,
    withdraw_from_drive,
)
from utils.two_factor_policy import is_admin_2fa_required

drive_registration_bp = Blueprint("drive_registration", __name__)


def _parse_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _resolve_student_id() -> str:
    user_obj = flask_session.get("user")
    if isinstance(user_obj, dict) and user_obj.get("id"):
        return str(user_obj["id"]).strip()
    if flask_session.get("user_id"):
        return str(flask_session["user_id"]).strip()
    sid = f"stu-{uuid.uuid4().hex[:10]}"
    flask_session["user_id"] = sid
    return sid


def _resolve_coordinator_or_admin() -> Tuple[Optional[str], Optional[str]]:
    if flask_session.get("require_2fa_setup") and is_admin_2fa_required():
        return None, None

    configured_key = getattr(config, "ADMIN_SECRET_KEY", "admin-default-secret-key-2026")
    admin_header = request.headers.get("X-Admin-Key")
    admin_param = request.args.get("admin_key")
    if (admin_header and admin_header == configured_key) or (admin_param and admin_param == configured_key):
        return _resolve_actor_id(), "admin"

    if flask_session.get("is_admin") is True:
        return _resolve_actor_id(), "admin"

    user_obj = flask_session.get("user")
    nested_role = user_obj.get("role") if isinstance(user_obj, dict) else None
    for candidate in (
        flask_session.get("user_role"),
        flask_session.get("role"),
        nested_role,
    ):
        normalized = normalize_actor_role(candidate)
        if normalized:
            return _resolve_actor_id(), normalized
    return None, None


def _resolve_actor_id() -> str:
    user_obj = flask_session.get("user")
    uid = (
        flask_session.get("admin_id")
        or (user_obj.get("id") if isinstance(user_obj, dict) else None)
        or (user_obj.get("email") if isinstance(user_obj, dict) else None)
        or flask_session.get("user_id")
        or flask_session.get("user_name")
        or flask_session.get("user_email")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    if request.headers.get("X-Admin-Key") or request.args.get("admin_key"):
        return "admin_api_key"
    return "coordinator"


def _forbidden():
    return (
        jsonify(
            {
                "success": False,
                "error": "Unauthorized: Placement coordinator or administrator access required.",
            }
        ),
        403,
    )


def _extract_profile_override(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    raw = payload.get("student_profile")
    if isinstance(raw, dict):
        return raw
    fields = ("full_name", "roll_number", "department", "branch", "grad_year", "cgpa", "active_backlogs", "backlogs")
    extracted = {k: payload[k] for k in fields if k in payload and payload[k] not in (None, "")}
    return extracted or None


@drive_registration_bp.route("/drive-registration", methods=["GET"])
def drive_registration_page():
    """Renders campus drive registration portal & live coordinator roster."""
    seed_sample_drive_campaigns_if_empty()
    student_id = _resolve_student_id()
    _, coord_role = _resolve_coordinator_or_admin()
    drives = list_drives_for_student(student_id=student_id)
    return render_template(
        "drive_registration.html",
        drives=drives,
        student_id=student_id,
        is_coordinator=bool(coord_role),
        actor_role=coord_role or "student",
    )


@drive_registration_bp.route("/api/drive-registration/drives", methods=["GET"])
def api_student_list_drives():
    """Lists drives with live counts, deadline state, and rule-by-rule eligibility."""
    student_id = _resolve_student_id()
    profile_override = None
    if any(k in request.args for k in ("cgpa", "department", "grad_year", "active_backlogs")):
        profile_override = {
            k: request.args.get(k)
            for k in ("full_name", "roll_number", "department", "grad_year", "cgpa", "active_backlogs")
            if request.args.get(k) not in (None, "")
        }
    drives = list_drives_for_student(
        student_id=student_id,
        student_profile=profile_override,
    )
    return jsonify({"success": True, "student_id": student_id, "drives": drives}), 200


@drive_registration_bp.route("/api/drive-registration/drives/<drive_id>/register", methods=["POST"])
def api_student_register_drive(drive_id: str):
    """Registers the current eligible student for a drive before its deadline."""
    student_id = _resolve_student_id()
    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        res = register_for_drive(
            drive_id=drive_id,
            student_id=student_id,
            student_profile=_extract_profile_override(payload),
        )
        return jsonify({"success": True, **res}), 200
    except DriveRegistrationError as exc:
        return (
            jsonify(
                {
                    "success": False,
                    "error": exc.message,
                    "reasons": exc.reasons,
                }
            ),
            exc.status_code,
        )


@drive_registration_bp.route("/api/drive-registration/drives/<drive_id>/withdraw", methods=["POST"])
def api_student_withdraw_drive(drive_id: str):
    """Withdraws a registered student before the deadline and stamps withdrawn_at."""
    student_id = _resolve_student_id()
    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        res = withdraw_from_drive(
            drive_id=drive_id,
            student_id=student_id,
            reason=str(payload.get("reason") or ""),
        )
        return jsonify({"success": True, **res}), 200
    except DriveRegistrationError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@drive_registration_bp.route("/api/admin/drive-registration/drives", methods=["GET", "POST"])
def api_coordinator_manage_drives():
    """Coordinator/Admin endpoint to list or open drive registration campaigns."""
    actor_id, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden()

    if request.method == "GET":
        drives = list_coordinator_drives(actor_role=actor_role)
        return jsonify({"success": True, "drives": drives}), 200

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        drive = open_drive_registration(
            company_name=payload.get("company_name", ""),
            role_title=payload.get("role_title", ""),
            drive_date=payload.get("drive_date", ""),
            registration_deadline=payload.get("registration_deadline", ""),
            min_cgpa=payload.get("min_cgpa"),
            allowed_departments=payload.get("allowed_departments"),
            allowed_grad_year=payload.get("allowed_grad_year"),
            max_backlogs=payload.get("max_backlogs"),
            is_open=_parse_bool(payload.get("is_open"), default=True),
            description=str(payload.get("description") or ""),
            drive_id=payload.get("drive_id"),
            actor_id=actor_id or actor_role,
            actor_role=actor_role,
        )
        return jsonify({"success": True, "drive": drive}), 201
    except DriveRegistrationError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@drive_registration_bp.route("/api/admin/drive-registration/drives/<drive_id>/status", methods=["POST"])
def api_coordinator_toggle_drive_status(drive_id: str):
    """Coordinator/Admin endpoint to manually open or close registration."""
    _, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden()

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        drive = set_drive_registration_open(
            drive_id=drive_id,
            is_open=_parse_bool(payload.get("is_open"), default=True),
            actor_role=actor_role,
        )
        return jsonify({"success": True, "drive": drive}), 200
    except DriveRegistrationError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@drive_registration_bp.route("/api/admin/drive-registration/drives/<drive_id>/participants", methods=["GET"])
def api_coordinator_live_participants(drive_id: str):
    """Returns real-time registered participant count, list, and timestamped withdrawals."""
    _, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden()

    try:
        roster = get_coordinator_drive_roster(
            drive_id=drive_id,
            actor_role=actor_role,
        )
        return jsonify({"success": True, **roster}), 200
    except DriveRegistrationError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
