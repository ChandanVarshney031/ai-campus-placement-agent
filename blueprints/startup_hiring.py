"""
Startup Hiring, Equity & Offer Evaluation Guide Blueprint (#2433)
=================================================================
Serves the startup hiring guide (portfolio focus, take-home tasks, equity
basics, cold outreach) with last-reviewed metadata, offer evaluation checklist
persistence, and direct links to the existing outreach generator.
"""

from __future__ import annotations

from typing import Optional

from flask import Blueprint, g, jsonify, render_template, request, session as flask_session

from utils.startup_hiring_service import (
    StartupHiringGuideError,
    get_startup_offer_checklist_state,
    save_startup_offer_checklist_progress,
)

startup_hiring_bp = Blueprint("startup_hiring", __name__)


def _resolve_student_id() -> Optional[str]:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


@startup_hiring_bp.route("/startup-hiring", methods=["GET"])
def startup_hiring_page():
    """Renders the Startup Hiring & Offer Evaluation Guide."""
    student_id = _resolve_student_id()
    state = get_startup_offer_checklist_state(
        student_id=student_id,
        session_store=flask_session,
    )
    return render_template("startup_hiring.html", state=state)


@startup_hiring_bp.route("/api/startup-hiring", methods=["GET"])
def api_get_startup_hiring_guide():
    """Returns curated startup hiring guide content and checklist progress."""
    student_id = _resolve_student_id()
    state = get_startup_offer_checklist_state(
        student_id=student_id,
        session_store=flask_session,
    )
    return jsonify({"success": True, **state}), 200


@startup_hiring_bp.route("/api/startup-hiring/checklist", methods=["POST"])
def api_save_startup_hiring_checklist():
    """Saves ticked items from the startup offer evaluation checklist."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON object payload is required."}), 400

    student_id = _resolve_student_id()
    try:
        state = save_startup_offer_checklist_progress(
            checked_ids=payload.get("checked_ids", []),
            student_id=student_id,
            session_store=flask_session,
        )
        return jsonify({"success": True, **state}), 200
    except StartupHiringGuideError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
