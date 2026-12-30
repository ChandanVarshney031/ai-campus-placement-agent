import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.networking_flashcards import get_deck_with_srs, record_card_review

networking_flashcards_bp = Blueprint("networking_flashcards", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@networking_flashcards_bp.route("/networking-flashcards", methods=["GET"])
def networking_flashcards_page():
    user_id = _resolve_user_id()
    difficulty = request.args.get("difficulty")
    cards = get_deck_with_srs(user_id, difficulty=difficulty)
    return render_template("networking_flashcards.html", cards=cards, selected_difficulty=difficulty or "")


@networking_flashcards_bp.route("/api/networking-flashcards/review", methods=["POST"])
def api_review_networking_card():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    card_id = str(payload.get("card_id") or "").strip()
    quality = str(payload.get("quality") or "good").strip().lower()
    res = record_card_review(user_id, card_id, quality=quality)
    return jsonify({"success": True, "srs": res}), 200
