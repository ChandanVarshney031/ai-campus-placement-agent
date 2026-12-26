"""
Freelance & Side-Project Resume Experience Guide Blueprint (#2434)
===================================================================
Serves the structured guide on finding first clients, pricing, simple
contracts, project delivery, resume template + worked example, and client
safety checklist (anti-scam & unpaid test work protection).
"""

from __future__ import annotations

from typing import Optional

from flask import Blueprint, g, jsonify, render_template, request, session as flask_session

from utils.freelance_guide_service import (
    FreelanceGuideError,
    format_freelance_resume_entry,
    get_safety_checklist_state,
    save_safety_checklist_progress,
)

freelance_guide_bp = Blueprint("freelance_guide", __name__)


def _resolve_student_id() -> Optional[str]:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


@freelance_guide_bp.route("/freelance-guide", methods=["GET"])
def freelance_guide_page():
    """Renders the freelance & side-project resume experience guide."""
    student_id = _resolve_student_id()
    state = get_safety_checklist_state(
        student_id=student_id,
        session_store=flask_session,
    )
    return render_template("freelance_guide.html", state=state)


@freelance_guide_bp.route("/api/freelance-guide", methods=["GET"])
def api_get_freelance_guide():
    """Returns curated freelance guide data, resume template, and checklist state."""
    student_id = _resolve_student_id()
    state = get_safety_checklist_state(
        student_id=student_id,
        session_store=flask_session,
    )
    return jsonify({"success": True, **state}), 200


@freelance_guide_bp.route("/api/freelance-guide/format-bullet", methods=["POST"])
def api_format_freelance_bullet():
    """Formats a resume entry block using the curated freelance template."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON object payload is required."}), 400

    try:
        formatted = format_freelance_resume_entry(
            role_title=payload.get("role_title", ""),
            client_context=payload.get("client_context", ""),
            duration=payload.get("duration", ""),
            deliverable=payload.get("deliverable", ""),
            tech_stack=payload.get("tech_stack", ""),
            outcome=payload.get("outcome", ""),
            action_verb=payload.get("action_verb", "Built"),
        )
        return jsonify({"success": True, **formatted}), 200
    except FreelanceGuideError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@freelance_guide_bp.route("/api/freelance-guide/safety-checklist", methods=["POST"])
def api_save_freelance_safety_checklist():
    """Persists ticked items from the freelance client safety checklist."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON object payload is required."}), 400

    student_id = _resolve_student_id()
    try:
        state = save_safety_checklist_progress(
            checked_ids=payload.get("checked_ids", []),
            student_id=student_id,
            session_store=flask_session,
        )
        return jsonify({"success": True, **state}), 200
    except FreelanceGuideError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
