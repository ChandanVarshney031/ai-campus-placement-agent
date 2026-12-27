"""
Campus Founder Path vs. Placements Blueprint (#2714)
====================================================
Serves the startup founder overview (idea validation, campus incubators,
early-stage funding), placement vs. startup decision checklist with saved
progress, and curated campus resource links.
"""

from __future__ import annotations

from typing import Optional

from flask import Blueprint, g, jsonify, render_template, request, session as flask_session

from utils.founder_path_service import (
    get_founder_path_state,
    load_founder_path_guide,
    save_founder_path_checklist_progress,
)

founder_path_bp = Blueprint("founder_path", __name__)


def _resolve_student_id() -> Optional[str]:
    uid = (
        flask_session.get("user_id")
        or (flask_session.get("user") or {}).get("id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


@founder_path_bp.route("/founder-path", methods=["GET"])
@founder_path_bp.route("/startup-guide", methods=["GET"])
def founder_path_page():
    """Render the Campus Founder Path vs. Placements guide and saved checklist."""
    guide = load_founder_path_guide()
    student_id = _resolve_student_id()
    checklist_state = get_founder_path_state(
        student_id=student_id,
        session_store=flask_session,
        data=guide,
    )
    return render_template(
        "founder_path.html",
        guide=guide,
        checklist_state=checklist_state,
    )


@founder_path_bp.route("/api/founder-path", methods=["GET"])
def api_get_founder_path():
    """Return curated founder overview, campus resources, and checklist progress."""
    guide = load_founder_path_guide()
    student_id = _resolve_student_id()
    checklist_state = get_founder_path_state(
        student_id=student_id,
        session_store=flask_session,
        data=guide,
    )
    return jsonify({
        "success": True,
        "guide": guide,
        "checklist_state": checklist_state,
    }), 200


@founder_path_bp.route("/api/founder-path/checklist", methods=["POST"])
def api_save_founder_path_checklist():
    """Persist ticked decision checklist items and optional preferred path."""
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {
            "checked_ids": request.form.getlist("checked_ids"),
            "preferred_path": request.form.get("preferred_path"),
        }

    checked_ids = payload.get("checked_ids") or []
    if not isinstance(checked_ids, list):
        return jsonify({"success": False, "error": "checked_ids must be a list."}), 400

    preferred_path = payload.get("preferred_path")
    student_id = _resolve_student_id()
    guide = load_founder_path_guide()
    updated_state = save_founder_path_checklist_progress(
        checked_ids=checked_ids,
        preferred_path=preferred_path,
        student_id=student_id,
        session_store=flask_session,
        data=guide,
    )
    return jsonify({"success": True, "checklist_state": updated_state}), 200
