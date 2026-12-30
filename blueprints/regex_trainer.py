from flask import Blueprint, jsonify, render_template, request

from utils.regex_trainer import REGEX_COOKBOOK, REGEX_EXERCISES, evaluate_regex_pattern

regex_trainer_bp = Blueprint("regex_trainer", __name__)


@regex_trainer_bp.route("/regex-trainer", methods=["GET"])
def regex_trainer_page():
    return render_template(
        "regex_trainer.html",
        exercises=REGEX_EXERCISES,
        cookbook=REGEX_COOKBOOK,
    )


@regex_trainer_bp.route("/api/regex-trainer/test", methods=["POST"])
def api_test_regex():
    payload = request.get_json(silent=True) or {}
    exercise_id = str(payload.get("exercise_id") or "")
    pattern = str(payload.get("pattern") or "")
    result = evaluate_regex_pattern(exercise_id, pattern)
    return jsonify({"success": True, "result": result}), 200
