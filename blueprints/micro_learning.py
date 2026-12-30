import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.micro_learning_carousel import complete_micro_snippet, get_carousel_session

micro_learning_bp = Blueprint("micro_learning", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@micro_learning_bp.route("/micro-learning", methods=["GET"])
def micro_learning_page():
    user_id = _resolve_user_id()
    mins = int(request.args.get("minutes", 6))
    data = get_carousel_session(user_id, session_minutes=mins)
    return render_template("micro_learning_carousel.html", data=data)


@micro_learning_bp.route("/api/micro-learning/complete", methods=["POST"])
def api_complete_micro_snippet():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    snippet_id = str(payload.get("snippet_id") or "")
    data = complete_micro_snippet(user_id, snippet_id)
    return jsonify({"success": True, "data": data}), 201
