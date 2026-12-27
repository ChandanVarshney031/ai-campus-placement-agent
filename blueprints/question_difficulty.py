from __future__ import annotations

from flask import Blueprint, g, jsonify, render_template, request, session as flask_session

from utils.question_difficulty_calibration_service import (
    DifficultyCalibrationError,
    get_batch_calibrations,
    get_question_calibration,
    list_disagreement_questions,
    moderate_disagreement_question,
    submit_question_difficulty_vote,
)

question_difficulty_bp = Blueprint("question_difficulty", __name__)


def _resolve_actor_id() -> str:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    if "anonymous_voter_id" not in flask_session:
        import uuid

        flask_session["anonymous_voter_id"] = f"anon_{uuid.uuid4().hex[:12]}"
    return str(flask_session["anonymous_voter_id"])


def _check_moderator_authorized() -> bool:
    from routes.admin import _is_admin_request_authorized

    if _is_admin_request_authorized():
        return True
    role = str(flask_session.get("role") or flask_session.get("user_role") or "").strip().lower()
    return role == "moderator"


@question_difficulty_bp.route("/api/question-difficulty/rate", methods=["POST"])
def api_rate_question_difficulty():
    """Record student's post-answer difficulty rating (`too_easy`, `about_right`, `too_hard`)."""
    payload = request.get_json(silent=True) or {}
    student_id = _resolve_actor_id()
    try:
        res = submit_question_difficulty_vote(
            question_id=str(payload.get("question_id") or ""),
            student_id=student_id,
            rating=str(payload.get("rating") or ""),
            nominal_difficulty=str(payload.get("nominal_difficulty") or "Medium"),
            answered=bool(payload.get("answered", False)),
        )
        return jsonify({"success": True, **res}), 200
    except DifficultyCalibrationError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@question_difficulty_bp.route("/api/question-difficulty/<question_id>", methods=["GET"])
def api_get_question_difficulty(question_id: str):
    """Return calibrated difficulty and confidence metadata for one question."""
    nominal = str(request.args.get("nominal_difficulty") or "Medium")
    cal = get_question_calibration(question_id, nominal_difficulty=nominal)
    return jsonify({"success": True, "calibration": cal}), 200


@question_difficulty_bp.route("/api/question-difficulty/batch", methods=["POST"])
def api_batch_question_difficulty():
    """Return calibrated difficulty and confidence metadata for a batch of question IDs."""
    payload = request.get_json(silent=True) or {}
    questions_map = payload.get("questions") or {}
    if not isinstance(questions_map, dict):
        return jsonify({"success": False, "message": "'questions' must be an object mapping id -> nominal difficulty."}), 400
    calibrations = get_batch_calibrations(questions_map)
    return jsonify({"success": True, "calibrations": calibrations}), 200


@question_difficulty_bp.route("/admin/question-disagreements", methods=["GET"])
def admin_question_disagreements_view():
    """Render the moderator dashboard highlighting questions with large difficulty disagreement."""
    if not _check_moderator_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Moderator or administrator access required."}), 403

    include_all = (request.args.get("show") or "").strip().lower() == "all"
    items = list_disagreement_questions(include_all_rated=include_all)
    return render_template(
        "admin_question_disagreements.html",
        items=items,
        show_all=include_all,
    )


@question_difficulty_bp.route("/api/admin/question-disagreements", methods=["GET"])
def api_admin_list_question_disagreements():
    """JSON list of questions with large difficulty disagreement for moderators."""
    if not _check_moderator_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Moderator or administrator access required."}), 403

    include_all = (request.args.get("show") or "").strip().lower() == "all"
    items = list_disagreement_questions(include_all_rated=include_all)
    return jsonify({"success": True, "count": len(items), "items": items}), 200


@question_difficulty_bp.route("/api/admin/question-disagreements/<question_id>/action", methods=["POST"])
def api_admin_moderate_question_disagreement(question_id: str):
    """Moderator action: override displayed difficulty, dismiss flag, or reset votes."""
    if not _check_moderator_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Moderator or administrator access required."}), 403

    payload = request.get_json(silent=True) or {}
    moderator_id = str(flask_session.get("user_id") or "moderator")
    try:
        updated = moderate_disagreement_question(
            question_id=question_id,
            action=str(payload.get("action") or ""),
            moderator_id=moderator_id,
            override_difficulty=str(payload.get("override_difficulty") or ""),
            note=str(payload.get("note") or ""),
        )
        return jsonify({"success": True, "calibration": updated}), 200
    except DifficultyCalibrationError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
