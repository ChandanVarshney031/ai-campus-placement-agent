import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.dbms_quiz_track import (
    DBMSQuizError,
    get_weak_topic_analytics,
    list_questions,
    submit_quiz_answers,
)

dbms_quiz_bp = Blueprint("dbms_quiz", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@dbms_quiz_bp.route("/dbms-quiz", methods=["GET"])
def dbms_quiz_page():
    user_id = _resolve_user_id()
    questions = list_questions()
    analytics = get_weak_topic_analytics(user_id)
    return render_template("dbms_quiz.html", questions=questions, analytics=analytics)


@dbms_quiz_bp.route("/api/dbms-quiz/submit", methods=["POST"])
def api_submit_dbms_quiz():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    answers = payload.get("answers") or {}
    mode = str(payload.get("mode") or "practice").strip().lower()
    try:
        result = submit_quiz_answers(user_id, answers, mode=mode)
        return jsonify({"success": True, "result": result}), 201
    except DBMSQuizError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
