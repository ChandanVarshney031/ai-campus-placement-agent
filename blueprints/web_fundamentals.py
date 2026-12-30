import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.web_fundamentals_trainer import (
    STATUS_HEADER_FLASHCARDS,
    WEB_QUESTIONS,
    get_topic_mastery,
    submit_web_answer,
)

web_fundamentals_bp = Blueprint("web_fundamentals", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@web_fundamentals_bp.route("/web-fundamentals-trainer", methods=["GET"])
def web_fundamentals_page():
    user_id = _resolve_user_id()
    mastery = get_topic_mastery(user_id)
    return render_template(
        "web_fundamentals_trainer.html",
        questions=WEB_QUESTIONS,
        flashcards=STATUS_HEADER_FLASHCARDS,
        mastery=mastery,
    )


@web_fundamentals_bp.route("/api/web-fundamentals/submit", methods=["POST"])
def api_submit_web_answer():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    qid = str(payload.get("question_id") or "")
    selected = str(payload.get("selected") or "")
    result = submit_web_answer(user_id, qid, selected)
    return jsonify({"success": True, "result": result}), 200
