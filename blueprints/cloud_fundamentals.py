"""
Cloud Fundamentals Practice Blueprint (#2375)
=============================================
Serves curated cloud fundamentals practice across cloud models, virtual machines,
containers, serverless, storage, and networking with Quick Quiz (no-AI scoring),
Spoken-Answer mode, short explanations, and one curated resource link per question.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from utils.cloud_fundamentals_service import (
    evaluate_cloud_spoken_answer,
    filter_cloud_fundamentals_questions,
    get_cloud_fundamentals_catalog,
    score_cloud_fundamentals_quiz,
)

cloud_fundamentals_bp = Blueprint("cloud_fundamentals", __name__)


@cloud_fundamentals_bp.route("/cloud-fundamentals", methods=["GET"])
def cloud_fundamentals_page():
    """Render Cloud Fundamentals Quick Quiz & Spoken-Answer practice workbench."""
    selected_topic = (request.args.get("topic") or "all").strip().lower()
    selected_difficulty = (request.args.get("difficulty") or "all").strip().lower()
    catalog = get_cloud_fundamentals_catalog()

    try:
        questions = filter_cloud_fundamentals_questions(
            topic=selected_topic,
            difficulty=selected_difficulty,
            include_answers=True,
        )
    except ValueError:
        selected_topic = "all"
        selected_difficulty = "all"
        questions = filter_cloud_fundamentals_questions(include_answers=True)

    try:
        from utils.question_difficulty_calibration_service import enrich_questions_with_difficulty

        enrich_questions_with_difficulty(questions)
    except Exception:
        pass

    return render_template(
        "cloud_fundamentals.html",
        catalog=catalog,
        questions=questions,
        selected_topic=selected_topic,
        selected_difficulty=selected_difficulty,
    )


@cloud_fundamentals_bp.route("/api/cloud-fundamentals/questions", methods=["GET"])
def api_cloud_fundamentals_questions():
    """Return curated cloud fundamentals questions filtered by topic and difficulty."""
    topic = request.args.get("topic")
    difficulty = request.args.get("difficulty")
    include_answers = (request.args.get("include_answers") or "true").lower() != "false"
    try:
        questions = filter_cloud_fundamentals_questions(
            topic=topic,
            difficulty=difficulty,
            include_answers=include_answers,
        )
        return jsonify({"success": True, "count": len(questions), "questions": questions}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@cloud_fundamentals_bp.route("/api/cloud-fundamentals/quiz/score", methods=["POST"])
def api_cloud_fundamentals_quiz_score():
    """Score Quick Quiz answers deterministically without calling an AI model."""
    payload = request.get_json(silent=True) or {}
    answers = payload.get("answers")
    try:
        scored = score_cloud_fundamentals_quiz(answers)
        return jsonify({"success": True, **scored}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@cloud_fundamentals_bp.route("/api/cloud-fundamentals/spoken/evaluate", methods=["POST"])
def api_cloud_fundamentals_spoken_evaluate():
    """Deterministically evaluate spoken/typed explanation and return resource link."""
    payload = request.get_json(silent=True) or {}
    question_id = payload.get("question_id") or ""
    answer_text = payload.get("answer") or ""
    try:
        feedback = evaluate_cloud_spoken_answer(question_id, answer_text)
        return jsonify({"success": True, **feedback}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
