"""
Anonymous Campus CTC Benchmarks & Moderation Blueprint (#2386)
============================================================
Allows students to submit anonymous `(company, role, year, fixed, variable)` CTC
reports, view aggregated ranges only after `min_reports` submissions, send
statistical outliers to an admin moderation queue, and let admins approve or
remove reports.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from utils.ctc_benchmarks_service import (
    DEFAULT_MIN_REPORTS,
    CtcBenchmarkError,
    list_aggregated_ctc_benchmarks,
    list_ctc_moderation_queue,
    moderate_ctc_report,
    submit_anonymous_ctc_report,
)

ctc_benchmarks_bp = Blueprint("ctc_benchmarks", __name__)


def _check_admin_authorized() -> bool:
    from routes.admin import _is_admin_request_authorized

    return _is_admin_request_authorized()


@ctc_benchmarks_bp.route("/ctc-benchmarks", methods=["GET"])
def ctc_benchmarks_page():
    """Render anonymous campus CTC submission form and threshold-gated ranges."""
    company = (request.args.get("company") or "").strip()
    role = (request.args.get("role") or "").strip()
    raw_year = (request.args.get("year") or "").strip()
    year_filter = int(raw_year) if raw_year.isdigit() else None

    summary = list_aggregated_ctc_benchmarks(
        company_filter=company,
        role_filter=role,
        year_filter=year_filter,
        min_reports=DEFAULT_MIN_REPORTS,
        is_admin=_check_admin_authorized(),
        apply_privacy_counters=True,
    )
    return render_template(
        "ctc_benchmarks.html",
        summary=summary,
        company_filter=company,
        role_filter=role,
        year_filter=raw_year,
    )


@ctc_benchmarks_bp.route("/api/ctc-benchmarks", methods=["GET"])
def api_list_ctc_benchmarks():
    """Return aggregated CTC benchmarks once minimum report count is satisfied."""
    company = (request.args.get("company") or "").strip()
    role = (request.args.get("role") or "").strip()
    raw_year = (request.args.get("year") or "").strip()
    year_filter = int(raw_year) if raw_year.isdigit() else None

    summary = list_aggregated_ctc_benchmarks(
        company_filter=company,
        role_filter=role,
        year_filter=year_filter,
        min_reports=DEFAULT_MIN_REPORTS,
        is_admin=_check_admin_authorized(),
        apply_privacy_counters=True,
    )
    return jsonify({"success": True, **summary}), 200


@ctc_benchmarks_bp.route("/api/ctc-benchmarks/submit", methods=["POST"])
def api_submit_ctc_benchmark():
    """Accept an anonymous `(company, role, year, fixed_lpa, variable_lpa)` report."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    try:
        receipt = submit_anonymous_ctc_report(payload)
    except CtcBenchmarkError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    msg = (
        "Anonymous CTC report submitted and queued for outlier review."
        if receipt["flagged_for_review"]
        else "Anonymous CTC report submitted."
    )
    return jsonify({"success": True, "message": msg, "report": receipt}), 201


@ctc_benchmarks_bp.route("/admin/ctc-moderation", methods=["GET"])
def admin_ctc_moderation_view():
    """Render admin moderation queue for flagged CTC outliers and reports."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    status_filter = (request.args.get("status") or "flagged").strip().lower()
    queue = list_ctc_moderation_queue(status_filter=status_filter)
    return render_template("admin_ctc_moderation.html", queue=queue)


@ctc_benchmarks_bp.route("/api/admin/ctc-reports", methods=["GET"])
def api_admin_list_ctc_reports():
    """Return flagged outlier reports and moderation queue counts (Admin only)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    status_filter = (request.args.get("status") or "flagged").strip().lower()
    try:
        queue = list_ctc_moderation_queue(status_filter=status_filter)
    except CtcBenchmarkError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, "queue": queue}), 200


@ctc_benchmarks_bp.route("/api/admin/ctc-reports/<report_id>/action", methods=["POST"])
def api_admin_moderate_ctc_report(report_id: str):
    """Approve or remove a submitted/flagged CTC report (Admin only)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        result = moderate_ctc_report(
            report_id=report_id,
            action=str(payload.get("action") or ""),
        )
    except CtcBenchmarkError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, **result}), 200


@ctc_benchmarks_bp.route("/api/admin/ctc-reports/<report_id>", methods=["DELETE"])
def api_admin_delete_ctc_report(report_id: str):
    """Remove a submitted CTC report directly via DELETE (Admin only)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    try:
        result = moderate_ctc_report(report_id=report_id, action="remove")
    except CtcBenchmarkError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, **result}), 200
