from __future__ import annotations

from flask import Blueprint, Response, jsonify, render_template, request

from utils.admin_audit_log_service import (
    AdminAuditError,
    export_admin_audit_events_csv,
    list_admin_audit_events,
)

admin_audit_log_bp = Blueprint("admin_audit_log", __name__)


def _check_admin_authorized() -> bool:
    from routes.admin import _is_admin_request_authorized

    return _is_admin_request_authorized()


@admin_audit_log_bp.route("/admin/audit-log", methods=["GET"])
def admin_audit_log_page():
    """Render admin-only searchable/filterable unified admin audit log (#2955)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    user_filter = request.args.get("user") or ""
    action_filter = request.args.get("action") or ""
    record_type_filter = request.args.get("record_type") or ""
    date_from = request.args.get("date_from") or ""
    date_to = request.args.get("date_to") or ""
    limit = request.args.get("limit", 100, type=int)

    try:
        listing = list_admin_audit_events(
            user_filter=user_filter,
            action_filter=action_filter,
            record_type_filter=record_type_filter,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
        )
        error_message = ""
    except AdminAuditError as exc:
        listing = list_admin_audit_events(limit=limit)
        error_message = exc.message

    return render_template(
        "admin_audit_log.html",
        listing=listing,
        error_message=error_message,
    )


@admin_audit_log_bp.route("/api/admin/audit-log", methods=["GET"])
def api_list_admin_audit_log():
    """Return filtered admin audit log entries (administrators only)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    try:
        listing = list_admin_audit_events(
            user_filter=request.args.get("user") or "",
            action_filter=request.args.get("action") or "",
            record_type_filter=request.args.get("record_type") or "",
            date_from=request.args.get("date_from") or "",
            date_to=request.args.get("date_to") or "",
            limit=request.args.get("limit", 100, type=int),
        )
        return jsonify({"success": True, **listing}), 200
    except AdminAuditError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@admin_audit_log_bp.route("/admin/audit-log/export.csv", methods=["GET"])
@admin_audit_log_bp.route("/api/admin/audit-log/export.csv", methods=["GET"])
def api_export_admin_audit_log_csv():
    """Export filtered admin audit events as CSV (strictly restricted to administrators)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    try:
        csv_body, _count = export_admin_audit_events_csv(
            user_filter=request.args.get("user") or "",
            action_filter=request.args.get("action") or "",
            record_type_filter=request.args.get("record_type") or "",
            date_from=request.args.get("date_from") or "",
            date_to=request.args.get("date_to") or "",
            limit=request.args.get("limit", 1000, type=int),
        )
    except AdminAuditError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code

    return Response(
        csv_body,
        status=200,
        mimetype="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="admin_audit_log.csv"',
            "Cache-Control": "private, no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )
