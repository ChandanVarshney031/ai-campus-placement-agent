"""
Coordinator Placement Drive Student Export Blueprint (#2437)
============================================================
Provides coordinator/admin-only routes to preview and export eligible or
registered students for a placement drive with selectable columns, explicit
opt-in for sensitive contact details, and immutable export audit logs.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from flask import (
    Blueprint,
    Response,
    jsonify,
    render_template,
    request,
    session as flask_session,
)

import config
from utils.drive_student_export_service import (
    DEFAULT_PUBLIC_COLUMNS,
    EXPORT_COLUMNS,
    SENSITIVE_COLUMNS,
    DriveStudentExportError,
    create_drive,
    export_drive_students,
    get_column_catalog,
    get_drive_export_audit_logs,
    list_drives,
    normalize_actor_role,
    preview_drive_students,
    seed_sample_drives_if_empty,
    upsert_drive_student,
)
from utils.proxy_security import get_client_ip
from utils.two_factor_policy import is_admin_2fa_required

drive_student_export_bp = Blueprint("drive_student_export", __name__)


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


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
    return "admin"


def _resolve_coordinator_or_admin() -> Tuple[Optional[str], Optional[str]]:
    """
    Returns `(actor_id, role)` strictly for coordinators and administrators,
    or `(None, None)` for unauthorized/student/anonymous requests.
    """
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


def _forbidden_response():
    return (
        jsonify(
            {
                "success": False,
                "error": "Unauthorized: Placement coordinator or administrator access required.",
            }
        ),
        403,
    )


def _extract_selected_columns(payload: Dict[str, Any], from_query: bool = False) -> Optional[List[str]]:
    if from_query:
        repeated = request.args.getlist("columns")
        if repeated:
            cols: List[str] = []
            for item in repeated:
                for part in str(item).split(","):
                    cleaned = part.strip()
                    if cleaned:
                        cols.append(cleaned)
            return cols
        return None

    if "columns" not in payload or payload.get("columns") is None:
        return None
    raw = payload.get("columns")
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    if isinstance(raw, str):
        return [part.strip() for part in raw.split(",") if part.strip()]
    return []


@drive_student_export_bp.route("/admin/drive-exports", methods=["GET"])
def drive_student_export_page():
    """Coordinator and admin workspace to preview & export drive student lists."""
    actor_id, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden_response()

    seed_sample_drives_if_empty()
    drives = list_drives()
    audit_logs = get_drive_export_audit_logs(limit=30)
    return render_template(
        "drive_student_export.html",
        drives=drives,
        columns_catalog=EXPORT_COLUMNS,
        default_columns=list(DEFAULT_PUBLIC_COLUMNS),
        sensitive_columns=sorted(SENSITIVE_COLUMNS),
        audit_logs=audit_logs,
        actor_id=actor_id,
        actor_role=actor_role,
    )


@drive_student_export_bp.route("/api/admin/drive-exports/columns", methods=["GET"])
def api_drive_export_columns():
    """Returns export column catalog and sensitive field classification."""
    _, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden_response()

    return (
        jsonify(
            {
                "success": True,
                "columns": get_column_catalog(),
                "default_columns": list(DEFAULT_PUBLIC_COLUMNS),
                "sensitive_columns": sorted(SENSITIVE_COLUMNS),
            }
        ),
        200,
    )


@drive_student_export_bp.route("/api/admin/drive-exports/drives", methods=["GET", "POST"])
def api_drive_export_drives():
    """Lists drives or creates a new placement drive (Coordinator/Admin only)."""
    actor_id, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden_response()

    if request.method == "GET":
        return jsonify({"success": True, "drives": list_drives()}), 200

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        drive = create_drive(
            company_name=payload.get("company_name", ""),
            role_title=payload.get("role_title", ""),
            drive_date=payload.get("drive_date", ""),
            min_cgpa=payload.get("min_cgpa"),
            allowed_departments=payload.get("allowed_departments"),
            allowed_grad_year=payload.get("allowed_grad_year"),
            max_backlogs=payload.get("max_backlogs"),
            drive_id=payload.get("drive_id"),
            created_by=actor_id or actor_role,
        )
        return jsonify({"success": True, "drive": drive}), 201
    except DriveStudentExportError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@drive_student_export_bp.route("/api/admin/drive-exports/drives/<drive_id>/students", methods=["POST"])
def api_drive_export_upsert_student(drive_id: str):
    """Adds or updates a registered/eligible student record on a drive."""
    _, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden_response()

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        student = upsert_drive_student(
            drive_id=drive_id,
            student_id=payload.get("student_id", ""),
            full_name=payload.get("full_name", ""),
            roll_number=payload.get("roll_number", ""),
            department=payload.get("department", ""),
            grad_year=payload.get("grad_year"),
            cgpa=payload.get("cgpa"),
            active_backlogs=payload.get("active_backlogs", 0),
            skills=payload.get("skills", ""),
            college=payload.get("college", ""),
            registration_status=payload.get("registration_status", "registered"),
            eligible=payload.get("eligible"),
            email=payload.get("email", ""),
            phone=payload.get("phone", ""),
            linkedin_url=payload.get("linkedin_url", ""),
            github_url=payload.get("github_url", ""),
        )
        return jsonify({"success": True, "student": student}), 201
    except DriveStudentExportError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@drive_student_export_bp.route("/api/admin/drive-exports/drives/<drive_id>/preview", methods=["GET"])
def api_preview_drive_student_export(drive_id: str):
    """Previews selected columns for eligible or registered students without exporting."""
    _, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden_response()

    audience = request.args.get("audience", "registered")
    columns = _extract_selected_columns({}, from_query=True)
    include_contact_details = _parse_bool(request.args.get("include_contact_details"))

    try:
        preview = preview_drive_students(
            drive_id=drive_id,
            actor_role=actor_role,
            audience=audience,
            selected_columns=columns,
            include_contact_details=include_contact_details,
        )
        return jsonify({"success": True, **preview}), 200
    except DriveStudentExportError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@drive_student_export_bp.route("/api/admin/drive-exports/drives/<drive_id>/export", methods=["GET", "POST"])
def api_export_drive_students(drive_id: str):
    """
    Exports eligible or registered students for a drive with selected columns,
    sensitive-field opt-in enforcement, and mandatory audit logging.
    """
    actor_id, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden_response()

    if request.method == "GET":
        audience = request.args.get("audience", "registered")
        columns = _extract_selected_columns({}, from_query=True)
        include_contact_details = _parse_bool(request.args.get("include_contact_details"))
        export_format = request.args.get("format", "csv")
        reason = request.args.get("reason", "")
    else:
        payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
        if not isinstance(payload, dict):
            payload = {}
        audience = str(payload.get("audience") or "registered")
        if not request.is_json and "columns" in request.form:
            columns = [c.strip() for c in request.form.getlist("columns") if c.strip()]
        else:
            columns = _extract_selected_columns(payload, from_query=False)
        include_contact_details = _parse_bool(payload.get("include_contact_details"))
        export_format = str(payload.get("format") or "csv")
        reason = str(payload.get("reason") or "")

    try:
        result = export_drive_students(
            drive_id=drive_id,
            actor_id=actor_id or actor_role,
            actor_role=actor_role,
            audience=audience,
            selected_columns=columns,
            include_contact_details=include_contact_details,
            export_format=export_format,
            reason=reason,
            ip_address=get_client_ip() or "",
        )
    except DriveStudentExportError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code

    if result["export_format"] == "json":
        return (
            jsonify(
                {
                    "success": True,
                    "audit_id": result["audit_id"],
                    "drive": result["drive"],
                    "audience": result["audience"],
                    "columns": result["columns"],
                    "column_labels": result["column_labels"],
                    "included_sensitive_fields": result["included_sensitive_fields"],
                    "include_contact_details": result["include_contact_details"],
                    "row_count": result["row_count"],
                    "rows": result["rows"],
                    "exported_at": result["exported_at"],
                }
            ),
            200,
        )

    return Response(
        result["csv_content"],
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{result["filename"]}"',
            "X-Export-Audit-Id": result["audit_id"],
            "Cache-Control": "no-store",
        },
    )


@drive_student_export_bp.route("/api/admin/drive-exports/audit-logs", methods=["GET"])
def api_drive_export_audit_logs():
    """Returns audit logs of placement drive student exports (Coordinator/Admin only)."""
    _, actor_role = _resolve_coordinator_or_admin()
    if not actor_role:
        return _forbidden_response()

    drive_id = request.args.get("drive_id") or None
    limit = request.args.get("limit", default=50, type=int) or 50
    logs = get_drive_export_audit_logs(drive_id=drive_id, limit=limit)
    return jsonify({"success": True, "audit_logs": logs}), 200
