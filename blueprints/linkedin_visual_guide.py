"""
LinkedIn Photo & Banner Visual Guidelines Blueprint (#2721)
============================================================
Serves text-based photo framing, background, attire, and banner guidance plus
a persisted self-review checklist with zero image uploads required.
"""

from __future__ import annotations

from typing import Optional

from flask import Blueprint, g, jsonify, render_template, request, session as flask_session

from utils.linkedin_visual_guide_service import (
    get_linkedin_visual_checklist_state,
    load_linkedin_visual_guide,
    save_linkedin_visual_checklist_progress,
)

linkedin_visual_guide_bp = Blueprint("linkedin_visual_guide", __name__)


def _resolve_student_id() -> Optional[str]:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


@linkedin_visual_guide_bp.route("/linkedin-visual-guide", methods=["GET"])
def linkedin_visual_guide_page():
    """Renders the LinkedIn Photo & Banner Guidelines and interactive checklist page."""
    guide = load_linkedin_visual_guide()
    student_id = _resolve_student_id()
    checklist_state = get_linkedin_visual_checklist_state(
        student_id=student_id,
        session_store=flask_session,
        data=guide,
    )
    return render_template(
        "linkedin_visual_guide.html",
        guide=guide,
        checklist_state=checklist_state,
    )


@linkedin_visual_guide_bp.route("/api/linkedin-visual-guide", methods=["GET"])
def api_get_linkedin_visual_guide():
    """Returns curated photo & banner guidance plus persisted checklist state."""
    guide = load_linkedin_visual_guide()
    student_id = _resolve_student_id()
    checklist_state = get_linkedin_visual_checklist_state(
        student_id=student_id,
        session_store=flask_session,
        data=guide,
    )
    return jsonify({
        "success": True,
        "guide": guide,
        "checklist_state": checklist_state,
    }), 200


@linkedin_visual_guide_bp.route("/api/linkedin-visual-guide/checklist", methods=["POST"])
def api_save_linkedin_visual_checklist():
    """Saves ticked LinkedIn photo & banner checklist items across sessions."""
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {"checked_ids": request.form.getlist("checked_ids")}

    checked_ids = payload.get("checked_ids") or []
    if not isinstance(checked_ids, list):
        return jsonify({"success": False, "error": "checked_ids must be a list."}), 400

    student_id = _resolve_student_id()
    guide = load_linkedin_visual_guide()
    updated_state = save_linkedin_visual_checklist_progress(
        checked_ids=checked_ids,
        student_id=student_id,
        session_store=flask_session,
        data=guide,
    )
    return jsonify({
        "success": True,
        "checklist_state": updated_state,
    }), 200
