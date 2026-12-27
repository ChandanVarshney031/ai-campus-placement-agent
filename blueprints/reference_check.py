from __future__ import annotations

from typing import Optional

from flask import (
    Blueprint,
    g,
    jsonify,
    make_response,
    render_template,
    request,
    session as flask_session,
)

from utils.reference_check_service import (
    ReferenceCheckError,
    delete_private_referee,
    generate_referee_briefing_note,
    get_reference_check_state,
    save_private_referee,
    save_reference_checklist_progress,
    update_private_referee_status,
)

reference_check_bp = Blueprint("reference_check", __name__)


def _resolve_student_id() -> Optional[str]:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


def _no_store_response(response):
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


@reference_check_bp.route("/reference-check", methods=["GET"])
def reference_check_page():
    """Render the Referee Guide, Briefing Note Generator, and Private Tracker (#2709)."""
    student_id = _resolve_student_id()
    state = get_reference_check_state(student_id=student_id, session_store=flask_session)
    resp = make_response(render_template("reference_check.html", state=state))
    return _no_store_response(resp)


@reference_check_bp.route("/api/reference-check/state", methods=["GET"])
def api_reference_check_state():
    """Return guide data and private checklist/referee confirmation state."""
    student_id = _resolve_student_id()
    state = get_reference_check_state(student_id=student_id, session_store=flask_session)
    return _no_store_response(jsonify({"success": True, **state})), 200


@reference_check_bp.route("/api/reference-check/briefing", methods=["POST"])
def api_generate_referee_briefing():
    """Generate a tailored briefing note from role and referee details."""
    payload = request.get_json(silent=True) or {}
    try:
        briefing = generate_referee_briefing_note(payload)
        return _no_store_response(jsonify({"success": True, "briefing": briefing})), 200
    except ReferenceCheckError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@reference_check_bp.route("/api/reference-check/checklist", methods=["POST"])
def api_save_reference_checklist():
    """Persist ticked referee confirmation checklist items privately for the student."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"success": False, "message": "JSON object payload is required."}), 400

    student_id = _resolve_student_id()
    checked_ids = payload.get("checked_ids")
    try:
        state = save_reference_checklist_progress(
            checked_ids=checked_ids if checked_ids is not None else [],
            student_id=student_id,
            session_store=flask_session,
        )
        return _no_store_response(jsonify({"success": True, **state})), 200
    except ReferenceCheckError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@reference_check_bp.route("/api/reference-check/referees", methods=["POST"])
def api_save_private_referee():
    """Save a private referee and generated briefing note scoped to the current student."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"success": False, "message": "JSON object payload is required."}), 400

    student_id = _resolve_student_id()
    try:
        result = save_private_referee(
            payload=payload,
            student_id=student_id,
            session_store=flask_session,
        )
        return _no_store_response(jsonify({"success": True, **result})), 201
    except ReferenceCheckError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@reference_check_bp.route("/api/reference-check/referees/<referee_id>", methods=["PATCH", "DELETE"])
def api_manage_private_referee(referee_id: str):
    """Update confirmation checkboxes or delete a private referee owned by the student."""
    student_id = _resolve_student_id()
    try:
        if request.method == "DELETE":
            state = delete_private_referee(
                referee_id=referee_id,
                student_id=student_id,
                session_store=flask_session,
            )
            return _no_store_response(jsonify({"success": True, **state})), 200

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"success": False, "message": "JSON object payload is required."}), 400
        state = update_private_referee_status(
            referee_id=referee_id,
            updates=payload,
            student_id=student_id,
            session_store=flask_session,
        )
        return _no_store_response(jsonify({"success": True, **state})), 200
    except ReferenceCheckError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
