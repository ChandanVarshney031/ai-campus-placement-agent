"""
1 / 3 / 5-Year Career Goals & Answer Outline Blueprint (#2385)
==============================================================
Provides guided prompts for 1-year, 3-year, and 5-year goals across role,
skills, and learning; full private-by-default goal CRUD; suggested roadmap task
links; and a deterministic spoken answer outline for "Where do you see yourself
in five years?".
"""

from __future__ import annotations

import uuid

from flask import Blueprint, g, jsonify, render_template, request, session as flask_session

from utils.career_goals_service import (
    HORIZON_PROMPTS,
    CareerGoalsError,
    delete_career_goal,
    generate_five_year_answer_outline,
    list_career_goals,
    save_career_goal,
    update_career_goal,
)

career_goals_bp = Blueprint("career_goals", __name__)


def _resolve_student_id() -> str:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    generated = f"student-{uuid.uuid4().hex[:12]}"
    flask_session["user_id"] = generated
    return generated


@career_goals_bp.route("/career-goals", methods=["GET"])
def career_goals_page():
    """Render the guided 1 / 3 / 5-year career goals workspace."""
    student_id = _resolve_student_id()
    goals = list_career_goals(student_id)
    outline = generate_five_year_answer_outline(goals)
    return render_template(
        "career_goals.html",
        prompts=HORIZON_PROMPTS,
        goals=goals,
        outline=outline,
    )


@career_goals_bp.route("/api/career-goals", methods=["GET"])
def api_list_career_goals():
    """Return the active student's private career goals, roadmap tasks, and answer outline."""
    from utils.pagination_helper import paginated_json_response

    student_id = _resolve_student_id()
    goals = list_career_goals(student_id)
    outline = generate_five_year_answer_outline(goals)
    return paginated_json_response(
        {
            "success": True,
            "prompts": HORIZON_PROMPTS,
            "goals": goals,
            "answer_outline": outline,
        },
        list_key="goals",
    )


@career_goals_bp.route("/api/career-goals", methods=["POST"])
def api_create_career_goal():
    """Save a new private-by-default 1, 3, or 5-year career goal."""
    student_id = _resolve_student_id()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    try:
        created = save_career_goal(student_id=student_id, payload=payload)
    except CareerGoalsError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    goals = list_career_goals(student_id)
    outline = generate_five_year_answer_outline(goals)
    return jsonify(
        {
            "success": True,
            "goal": created,
            "goals": goals,
            "answer_outline": outline,
        }
    ), 201


@career_goals_bp.route("/api/career-goals/<goal_id>", methods=["PUT", "PATCH"])
@career_goals_bp.route("/api/career-goals/<goal_id>/edit", methods=["POST"])
def api_update_career_goal(goal_id: str):
    """Update an existing career goal owned by the active student."""
    student_id = _resolve_student_id()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    try:
        updated = update_career_goal(
            student_id=student_id,
            goal_id=goal_id,
            payload=payload,
        )
    except CareerGoalsError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code

    goals = list_career_goals(student_id)
    outline = generate_five_year_answer_outline(goals)
    return jsonify(
        {
            "success": True,
            "goal": updated,
            "goals": goals,
            "answer_outline": outline,
        }
    ), 200


@career_goals_bp.route("/api/career-goals/<goal_id>", methods=["DELETE"])
def api_delete_career_goal(goal_id: str):
    """Delete a career goal owned by the active student."""
    student_id = _resolve_student_id()
    deleted = delete_career_goal(student_id=student_id, goal_id=goal_id)
    if not deleted:
        return jsonify({"success": False, "message": "Career goal not found or access denied."}), 404

    goals = list_career_goals(student_id)
    outline = generate_five_year_answer_outline(goals)
    return jsonify(
        {
            "success": True,
            "deleted": True,
            "goals": goals,
            "answer_outline": outline,
        }
    ), 200
