import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.feynman_validator import (
    FeynmanError,
    evaluate_feynman_explanation,
    list_feynman_history,
)

feynman_validator_bp = Blueprint("feynman_validator", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@feynman_validator_bp.route("/feynman-explainer", methods=["GET"])
def feynman_explainer_page():
    user_id = _resolve_user_id()
    history = list_feynman_history(user_id)
    return render_template("feynman_explainer.html", history=history)


@feynman_validator_bp.route("/api/feynman/evaluate", methods=["POST"])
def api_evaluate_feynman():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        result = evaluate_feynman_explanation(user_id, payload)
        return jsonify({"success": True, "result": result}), 201
    except FeynmanError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
