"""
Adaptive Difficulty Aptitude Assessment Blueprint (#2443)
=======================================================
Provides step-by-step adaptive aptitude practice where next question
difficulty adjusts from consecutive answers/misses while keeping total
question count fixed, without altering existing fixed aptitude tests.
"""

from __future__ import annotations

import uuid

from flask import Blueprint, current_app, g, jsonify, render_template, request, session as flask_session

from utils.adaptive_aptitude_service import (
    DEFAULT_ADAPTIVE_COUNT,
    DEFAULT_START_DIFFICULTY,
    DIFFICULTY_ORDER,
    VALID_ADAPTIVE_CATEGORIES,
    AdaptiveAptitudeError,
    get_adaptive_session_state,
    start_adaptive_aptitude_session,
    submit_adaptive_answer,
)

adaptive_aptitude_bp = Blueprint("adaptive_aptitude", __name__)


def _resolve_student_id() -> str:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    if current_app.config.get("TESTING") and not current_app.config.get("ENFORCE_LOGIN_IN_TESTS"):
        return "default_student"
    generated = f"student-{uuid.uuid4().hex[:12]}"
    flask_session["user_id"] = generated
    return generated


@adaptive_aptitude_bp.route("/aptitude/adaptive", methods=["GET"])
def adaptive_aptitude_page():
    """Render the Adaptive Aptitude Test runner & diagnostic report UI."""
    return render_template(
        "adaptive_aptitude.html",
        categories=VALID_ADAPTIVE_CATEGORIES,
        difficulties=DIFFICULTY_ORDER,
        default_count=DEFAULT_ADAPTIVE_COUNT,
        default_start_difficulty=DEFAULT_START_DIFFICULTY,
    )


@adaptive_aptitude_bp.route("/api/aptitude/adaptive/start", methods=["POST"])
def api_start_adaptive_aptitude():
    """Start a fixed-length adaptive aptitude test and serve the first question."""
    student_id = _resolve_student_id()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    category = payload.get("category", "all")
    num_questions = payload.get("num_questions", DEFAULT_ADAPTIVE_COUNT)
    initial_difficulty = payload.get("initial_difficulty", DEFAULT_START_DIFFICULTY)
    db_path = current_app.config.get("DATABASE_PATH")

    try:
        state = start_adaptive_aptitude_session(
            student_id=student_id,
            category=category,
            num_questions=num_questions,
            initial_difficulty=initial_difficulty,
            db_path=db_path,
        )
    except AdaptiveAptitudeError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, **state}), 201


@adaptive_aptitude_bp.route("/api/aptitude/adaptive/<session_id>/answer", methods=["POST"])
def api_submit_adaptive_answer(session_id: str):
    """Evaluate one answer, adapt next difficulty, and return next question or final report."""
    student_id = _resolve_student_id()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    question_id = payload.get("question_id", "")
    selected_answer = payload.get("selected_answer", "")
    db_path = current_app.config.get("DATABASE_PATH")

    try:
        result = submit_adaptive_answer(
            student_id=student_id,
            session_id=session_id,
            question_id=question_id,
            selected_answer=selected_answer,
            db_path=db_path,
        )
    except AdaptiveAptitudeError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, **result}), 200


@adaptive_aptitude_bp.route("/api/aptitude/adaptive/<session_id>", methods=["GET"])
def api_get_adaptive_session(session_id: str):
    """Return active state or final report for an owned adaptive aptitude test session."""
    student_id = _resolve_student_id()
    db_path = current_app.config.get("DATABASE_PATH")

    try:
        state = get_adaptive_session_state(
            student_id=student_id,
            session_id=session_id,
            db_path=db_path,
        )
    except AdaptiveAptitudeError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    return jsonify({"success": True, **state}), 200
