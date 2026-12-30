import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.weekly_commitment import (
    CommitmentError,
    create_commitment,
    get_shared_commitment,
    increment_commitment_progress,
    list_commitments,
)

weekly_commitment_bp = Blueprint("weekly_commitment", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@weekly_commitment_bp.route("/weekly-commitment", methods=["GET"])
def weekly_commitment_page():
    user_id = _resolve_user_id()
    commitments = list_commitments(user_id)
    return render_template("weekly_commitment.html", commitments=commitments)


@weekly_commitment_bp.route("/weekly-commitment/share/<share_token>", methods=["GET"])
def shared_commitment_view(share_token: str):
    try:
        data = get_shared_commitment(share_token)
        return jsonify({"success": True, "commitment": data}), 200
    except CommitmentError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@weekly_commitment_bp.route("/api/weekly-commitment", methods=["POST"])
def api_create_commitment():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        item = create_commitment(user_id, payload)
        return jsonify({"success": True, "commitment": item}), 201
    except CommitmentError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@weekly_commitment_bp.route("/api/weekly-commitment/<commitment_id>/increment", methods=["POST"])
def api_increment_commitment(commitment_id: str):
    user_id = _resolve_user_id()
    try:
        res = increment_commitment_progress(user_id, commitment_id, delta=1)
        return jsonify({"success": True, "result": res}), 200
    except CommitmentError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
