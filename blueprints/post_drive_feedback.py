"""
Post-Drive Anonymous Student Feedback & Coordinator Summary Blueprint (#2438)
=============================================================================
Lets registered students submit anonymous post-drive feedback once per drive
and provides coordinators with threshold-gated averages, free-text themes,
invite dispatch, and per-drive form enable/disable toggles.
"""

from __future__ import annotations

from typing import Optional

from flask import (
    Blueprint,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session as flask_session,
    url_for,
)

from utils.post_drive_feedback_service import (
    DEFAULT_MIN_RESPONSES,
    DIMENSION_LABELS,
    RATING_DIMENSIONS,
    PostDriveFeedbackError,
    create_placement_drive,
    get_drive_feedback_summary,
    list_drives_for_student,
    send_post_drive_feedback_invites,
    set_drive_feedback_enabled,
    submit_anonymous_drive_feedback,
)

post_drive_feedback_bp = Blueprint("post_drive_feedback", __name__)


def _check_admin_authorized() -> bool:
    from routes.admin import _is_admin_request_authorized

    return _is_admin_request_authorized()


def _resolve_student_id() -> Optional[str]:
    user_obj = flask_session.get("user")
    uid = (
        flask_session.get("user_id")
        or (user_obj.get("id") if isinstance(user_obj, dict) else None)
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    if current_app.config.get("TESTING") and not current_app.config.get("ENFORCE_LOGIN_IN_TESTS"):
        return "default_student"
    return None


@post_drive_feedback_bp.route("/post-drive-feedback", methods=["GET"])
def post_drive_feedback_page():
    """Render anonymous student feedback form and (for coordinators) aggregated summaries."""
    student_id = _resolve_student_id()
    if not student_id:
        return redirect(url_for("login", next=request.path))

    db_path = current_app.config.get("DATABASE_PATH")
    is_coordinator = _check_admin_authorized()
    drives = list_drives_for_student(student_id=student_id, auto_seed=True, db_path=db_path)

    coordinator_summaries = {}
    if is_coordinator:
        for d in drives:
            coordinator_summaries[d["id"]] = get_drive_feedback_summary(
                d["id"],
                min_responses=DEFAULT_MIN_RESPONSES,
                db_path=db_path,
            )

    return render_template(
        "post_drive_feedback.html",
        drives=drives,
        rating_dimensions=RATING_DIMENSIONS,
        dimension_labels=DIMENSION_LABELS,
        min_responses=DEFAULT_MIN_RESPONSES,
        is_coordinator=is_coordinator,
        coordinator_summaries=coordinator_summaries,
    )


@post_drive_feedback_bp.route("/api/post-drive-feedback/drives", methods=["GET"])
def api_list_post_drive_feedback_drives():
    """List drives with feedback open/disabled and one-per-student submission status."""
    student_id = _resolve_student_id()
    if not student_id:
        return jsonify({"success": False, "message": "Authentication required."}), 401

    db_path = current_app.config.get("DATABASE_PATH")
    drives = list_drives_for_student(student_id=student_id, auto_seed=True, db_path=db_path)
    return jsonify({"success": True, "drives": drives}), 200


@post_drive_feedback_bp.route("/api/post-drive-feedback/drives/<drive_id>/submit", methods=["POST"])
def api_submit_post_drive_feedback(drive_id: str):
    """Submit anonymous feedback once per registered student per drive."""
    student_id = _resolve_student_id()
    if not student_id:
        return jsonify({"success": False, "message": "Authentication required."}), 401

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        receipt = submit_anonymous_drive_feedback(
            drive_id=drive_id,
            student_id=student_id,
            payload=payload,
            db_path=db_path,
        )
    except PostDriveFeedbackError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify(
        {
            "success": True,
            "message": "Anonymous feedback submitted. Thank you for helping improve future campus drives.",
            **receipt,
        }
    ), 201


@post_drive_feedback_bp.route("/api/admin/post-drive-feedback/drives", methods=["POST"])
def api_admin_create_drive():
    """Create a campus placement drive with feedback enabled/disabled (Coordinator/Admin)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Coordinator access required."}), 403

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    raw_enabled = payload.get("feedback_enabled", True)
    enabled = (
        raw_enabled
        if isinstance(raw_enabled, bool)
        else str(raw_enabled).strip().lower() in ("1", "true", "yes", "on")
    )
    reg = payload.get("registered_student_ids")
    if isinstance(reg, str):
        reg = [s.strip() for s in reg.split(",") if s.strip()]

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        drive = create_placement_drive(
            company_name=payload.get("company_name", ""),
            role_title=payload.get("role_title", ""),
            drive_date=payload.get("drive_date"),
            feedback_enabled=enabled,
            registered_student_ids=reg,
            db_path=db_path,
        )
    except PostDriveFeedbackError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, "drive": drive}), 201


@post_drive_feedback_bp.route("/api/admin/post-drive-feedback/drives/<drive_id>/toggle", methods=["POST"])
def api_admin_toggle_drive_feedback(drive_id: str):
    """Enable or disable the feedback form for a specific drive (Coordinator/Admin)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Coordinator access required."}), 403

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    raw_enabled = payload.get("enabled")
    if raw_enabled is None:
        return jsonify({"success": False, "message": "Field 'enabled' (boolean) is required."}), 400
    enabled = (
        raw_enabled
        if isinstance(raw_enabled, bool)
        else str(raw_enabled).strip().lower() in ("1", "true", "yes", "on")
    )

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        drive = set_drive_feedback_enabled(drive_id, enabled, db_path=db_path)
    except PostDriveFeedbackError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, "drive": drive}), 200


@post_drive_feedback_bp.route("/api/admin/post-drive-feedback/drives/<drive_id>/send-invites", methods=["POST"])
def api_admin_send_drive_feedback_invites(drive_id: str):
    """Dispatch short anonymous feedback invitations to registered students (Coordinator/Admin)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Coordinator access required."}), 403

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        res = send_post_drive_feedback_invites(drive_id, db_path=db_path)
    except PostDriveFeedbackError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, **res}), 200


@post_drive_feedback_bp.route("/api/admin/post-drive-feedback/drives/<drive_id>/summary", methods=["GET"])
def api_admin_drive_feedback_summary(drive_id: str):
    """Return strictly threshold-gated aggregated averages and themes (Coordinator/Admin)."""
    if not _check_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Coordinator access required."}), 403

    raw_min = request.args.get("min_responses")
    min_resp = int(raw_min) if raw_min and raw_min.isdigit() else DEFAULT_MIN_RESPONSES
    db_path = current_app.config.get("DATABASE_PATH")

    try:
        summary = get_drive_feedback_summary(
            drive_id,
            min_responses=min_resp,
            db_path=db_path,
        )
    except PostDriveFeedbackError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, **summary}), 200
