import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.notes_srs_scheduler import (
    extract_and_schedule_highlights,
    get_notes_srs_dashboard,
    review_note_card,
    save_fsrs_params,
)

notes_srs_bp = Blueprint("notes_srs", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@notes_srs_bp.route("/notes-srs", methods=["GET"])
def notes_srs_page():
    user_id = _resolve_user_id()
    dashboard = get_notes_srs_dashboard(user_id)
    return render_template("notes_srs.html", dashboard=dashboard)


@notes_srs_bp.route("/api/notes-srs/extract", methods=["POST"])
def api_extract_highlights():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("source_title") or "Study Notes")
    raw_notes = str(payload.get("raw_notes") or "")
    created = extract_and_schedule_highlights(user_id, title, raw_notes)
    return jsonify({"success": True, "created": created}), 201


@notes_srs_bp.route("/api/notes-srs/review", methods=["POST"])
def api_review_note_card():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    card_id = str(payload.get("card_id") or "")
    rating = str(payload.get("rating") or "good")
    res = review_note_card(user_id, card_id, rating=rating)
    return jsonify({"success": True, "result": res}), 200


@notes_srs_bp.route("/api/notes-srs/params", methods=["POST"])
def api_save_fsrs_params():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    params = save_fsrs_params(
        user_id,
        request_retention=payload.get("request_retention", 0.9),
        max_interval_days=payload.get("max_interval_days", 180),
    )
    return jsonify({"success": True, "params": params}), 200
