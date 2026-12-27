"""
Portal Short-Answer Length Shortener Blueprint (#2442)
======================================================
Provides a tool for shortening portal answers to strict character (100, 250,
500, or custom) or word limits while keeping key points, listing removed points,
warning on dropped important facts, and preserving the student's original text.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from utils.answer_shortener_service import (
    PRESET_CHAR_LIMITS,
    AnswerShortenerError,
    shorten_portal_answer,
)

answer_shortener_bp = Blueprint("answer_shortener", __name__)


@answer_shortener_bp.route("/answer-shortener", methods=["GET"])
def answer_shortener_page():
    """Render the interactive portal short-answer length shortener workspace."""
    return render_template(
        "answer_shortener.html",
        preset_char_limits=PRESET_CHAR_LIMITS,
    )


@answer_shortener_bp.route("/api/answer-shortener/shorten", methods=["POST"])
def api_shorten_portal_answer():
    """Shorten a pasted answer to the chosen character or word limit."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    original_text = payload.get("original_text", payload.get("text", ""))
    limit_type = payload.get("limit_type", "chars")
    limit_value = payload.get("limit_value", 250)
    raw_use_ai = payload.get("use_ai", False)
    use_ai = (
        raw_use_ai
        if isinstance(raw_use_ai, bool)
        else str(raw_use_ai).strip().lower() in ("1", "true", "yes", "on")
    )

    try:
        result = shorten_portal_answer(
            original_text,
            limit_type=limit_type,
            limit_value=limit_value,
            use_ai=use_ai,
        )
    except AnswerShortenerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, **result}), 200
