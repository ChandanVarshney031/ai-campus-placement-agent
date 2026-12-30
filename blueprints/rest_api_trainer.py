import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.rest_api_trainer import (
    ANTI_PATTERNS,
    API_SCENARIOS,
    RestApiTrainerError,
    evaluate_api_design,
    list_api_reviews,
)

rest_api_trainer_bp = Blueprint("rest_api_trainer", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@rest_api_trainer_bp.route("/rest-api-trainer", methods=["GET"])
def rest_api_trainer_page():
    user_id = _resolve_user_id()
    reviews = list_api_reviews(user_id)
    return render_template(
        "rest_api_trainer.html",
        scenarios=API_SCENARIOS,
        anti_patterns=ANTI_PATTERNS,
        reviews=reviews,
    )


@rest_api_trainer_bp.route("/api/rest-api-trainer/evaluate", methods=["POST"])
def api_evaluate_rest_design():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        review = evaluate_api_design(user_id, payload)
        return jsonify({"success": True, "review": review}), 201
    except RestApiTrainerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
