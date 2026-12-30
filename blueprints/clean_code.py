import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.clean_code_evaluator import (
    CleanCodeError,
    evaluate_submission,
    list_submissions,
)

clean_code_bp = Blueprint("clean_code", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@clean_code_bp.route("/clean-code-evaluator", methods=["GET"])
def clean_code_page():
    user_id = _resolve_user_id()
    submissions = list_submissions(user_id)
    return render_template("clean_code_evaluator.html", submissions=submissions)


@clean_code_bp.route("/api/clean-code/evaluate", methods=["POST"])
def api_evaluate_clean_code():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        result = evaluate_submission(user_id, payload)
        return jsonify({"success": True, "result": result}), 201
    except CleanCodeError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@clean_code_bp.route("/api/clean-code/history", methods=["GET"])
def api_clean_code_history():
    user_id = _resolve_user_id()
    return jsonify({"success": True, "submissions": list_submissions(user_id)}), 200
