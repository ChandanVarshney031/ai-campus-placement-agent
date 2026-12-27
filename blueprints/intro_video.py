"""
30-60 Second Intro Video Script & Teleprompter Rehearsal Blueprint (#2428)
==========================================================================
Generates editable intro video script outlines from saved resume data and
renders the browser-only rehearsal teleprompter, timer, and delivery checklist.
Recordings never leave the browser (zero server upload endpoints).
"""

from __future__ import annotations

from typing import Optional

from flask import Blueprint, g, jsonify, render_template, request, session as flask_session

from utils.intro_video_service import (
    ALLOWED_DURATIONS,
    DELIVERY_CHECKLIST,
    IntroVideoError,
    generate_intro_video_outline,
)

intro_video_bp = Blueprint("intro_video", __name__)


def _resolve_student_id() -> Optional[str]:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


@intro_video_bp.route("/intro-video", methods=["GET"])
def intro_video_page():
    """Renders the 30-60s intro video script & browser-only teleprompter."""
    student_id = _resolve_student_id()
    raw_duration = request.args.get("duration", "45")
    try:
        outline = generate_intro_video_outline(
            student_id=student_id,
            duration_seconds=raw_duration,
            target_role=request.args.get("role", ""),
            target_company=request.args.get("company", ""),
        )
    except IntroVideoError:
        outline = generate_intro_video_outline(student_id=student_id, duration_seconds=45)

    return render_template(
        "intro_video.html",
        outline=outline,
        allowed_durations=ALLOWED_DURATIONS,
        delivery_checklist=DELIVERY_CHECKLIST,
    )


@intro_video_bp.route("/api/intro-video/generate", methods=["POST"])
def api_generate_intro_video_script():
    """Generates a 30-60s script outline from saved resume data or supplied text."""
    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON object payload is required."}), 400

    student_id = _resolve_student_id()
    try:
        outline = generate_intro_video_outline(
            student_id=student_id,
            resume_text=str(payload.get("resume_text") or ""),
            duration_seconds=payload.get("duration_seconds", 45),
            target_role=str(payload.get("target_role") or ""),
            target_company=str(payload.get("target_company") or ""),
            full_name=str(payload.get("full_name") or ""),
        )
        return jsonify({"success": True, **outline}), 200
    except IntroVideoError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
