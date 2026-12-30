import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.concept_simplifier import (
    LEVELS,
    ConceptSimplifierError,
    generate_multi_level_explanation,
    list_saved_explanations,
)

concept_simplifier_bp = Blueprint("concept_simplifier", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@concept_simplifier_bp.route("/concept-explainer", methods=["GET"])
def concept_explainer_page():
    user_id = _resolve_user_id()
    saved = list_saved_explanations(user_id)
    return render_template("concept_explainer.html", levels=LEVELS, saved=saved)


@concept_simplifier_bp.route("/api/concept-explainer/generate", methods=["POST"])
def api_generate_explanation():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    concept = str(payload.get("concept") or "")
    level = str(payload.get("level") or "undergrad")
    try:
        item = generate_multi_level_explanation(user_id, concept, level=level)
        return jsonify({"success": True, "explanation": item}), 201
    except ConceptSimplifierError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
