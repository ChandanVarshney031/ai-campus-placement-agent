"""
Language & English Test Proficiency Checker Blueprint (#2429)
==============================================================
Provides the dedicated language proficiency checker UI and API plus
one-click copyable CEFR / standardized test rewrites.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from utils.language_proficiency_checker import (
    RECOMMENDED_FORMAT_GUIDE,
    SAMPLE_VAGUE_RESUME,
    check_language_proficiency,
)

language_checker_bp = Blueprint("language_checker", __name__)


@language_checker_bp.route("/language-check", methods=["GET"])
def language_checker_page():
    """Renders the Language & English Test Proficiency Checker."""
    initial_result = check_language_proficiency(SAMPLE_VAGUE_RESUME)
    return render_template(
        "language_checker.html",
        sample_resume=SAMPLE_VAGUE_RESUME,
        recommended_format=RECOMMENDED_FORMAT_GUIDE,
        result=initial_result,
    )


@language_checker_bp.route("/api/language-check/analyze", methods=["POST"])
def api_analyze_language_proficiency():
    """Runs rule-based language proficiency detection on submitted resume text."""
    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON object payload is required."}), 400

    resume_text = str(payload.get("resume_text") or "")
    if not resume_text.strip():
        return jsonify({"success": False, "error": "Resume or Languages section text is required."}), 400

    result = check_language_proficiency(resume_text)
    return jsonify({"success": True, **result}), 200
