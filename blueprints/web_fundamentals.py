"""
Web Fundamentals Practice Blueprint (#2376)
==========================================
Serves curated Core Web Fundamentals questions (semantic HTML, CSS layout,
JavaScript closures/async, DOM & browser rendering) with difficulty filtering,
offline deterministic Quiz scoring (no AI calls), and Explain-Aloud mode.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from utils.question_difficulty_calibration_service import enrich_questions_with_difficulty
from utils.web_fundamentals_service import (
    evaluate_explain_aloud,
    filter_web_fundamentals_questions,
    get_web_fundamentals_catalog,
    score_web_fundamentals_quiz,
)

web_fundamentals_bp = Blueprint("web_fundamentals", __name__)


@web_fundamentals_bp.route("/web-fundamentals", methods=["GET"])
def web_fundamentals_page():
    """Render the Core Web Fundamentals practice workbench (Quiz & Explain-Aloud)."""
    selected_topic = (request.args.get("topic") or "all").strip().lower()
    selected_difficulty = (request.args.get("difficulty") or "all").strip().lower()
    catalog = get_web_fundamentals_catalog()

    try:
        questions = filter_web_fundamentals_questions(
            topic=selected_topic,
            difficulty=selected_difficulty,
            include_answers=True,
        )
    except ValueError:
        selected_topic = "all"
        selected_difficulty = "all"
        questions = filter_web_fundamentals_questions(include_answers=True)

    enrich_questions_with_difficulty(questions)

    return render_template(
        "web_fundamentals.html",
        catalog=catalog,
        questions=questions,
        selected_topic=selected_topic,
        selected_difficulty=selected_difficulty,
    )


@web_fundamentals_bp.route("/api/web-fundamentals/questions", methods=["GET"])
def api_web_fundamentals_questions():
    """Filter questions by topic and difficulty."""
    topic = request.args.get("topic")
    difficulty = request.args.get("difficulty")
    include_answers = (request.args.get("include_answers") or "true").lower() != "false"
    try:
        questions = filter_web_fundamentals_questions(
            topic=topic,
            difficulty=difficulty,
            include_answers=include_answers,
        )
        return jsonify({"success": True, "count": len(questions), "questions": questions}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@web_fundamentals_bp.route("/api/web-fundamentals/quiz/score", methods=["POST"])
def api_web_fundamentals_quiz_score():
    """Deterministically score Quiz mode answers with zero AI calls."""
    payload = request.get_json(silent=True) or {}
    answers = payload.get("answers")
    try:
        scored = score_web_fundamentals_quiz(answers)
        return jsonify({"success": True, **scored}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@web_fundamentals_bp.route("/api/web-fundamentals/explain-aloud/evaluate", methods=["POST"])
def api_web_fundamentals_explain_aloud():
    """Deterministically evaluate Explain-Aloud notes and return the model answer."""
    payload = request.get_json(silent=True) or {}
    question_id = payload.get("question_id") or ""
    explanation_text = payload.get("explanation") or ""
    try:
        feedback = evaluate_explain_aloud(question_id, explanation_text)
        return jsonify({"success": True, **feedback}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
