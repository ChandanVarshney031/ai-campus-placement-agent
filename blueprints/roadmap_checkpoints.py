from __future__ import annotations

from typing import Optional

from flask import Blueprint, g, jsonify, request, session as flask_session

from utils.roadmap_checkpoint_service import (
    RoadmapCheckpointError,
    build_week_checkpoint_quiz,
    get_stored_checkpoints,
    grade_and_save_checkpoint_submission,
)

roadmap_checkpoints_bp = Blueprint("roadmap_checkpoints", __name__)


def _resolve_student_id() -> Optional[str]:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


@roadmap_checkpoints_bp.route("/api/roadmap/checkpoints", methods=["GET"])
def api_get_roadmap_checkpoints():
    """Return stored roadmap week checkpoint results for an analysis."""
    analysis_id = str(request.args.get("analysis_id") or "").strip() or "default"
    student_id = _resolve_student_id()
    results = get_stored_checkpoints(
        analysis_id=analysis_id,
        student_id=student_id,
        session_store=flask_session,
    )
    return jsonify({"success": True, "analysis_id": analysis_id, "results": results}), 200


@roadmap_checkpoints_bp.route("/api/roadmap/checkpoints/quiz", methods=["POST"])
def api_build_week_checkpoint_quiz():
    """Generate a 5-question week checkpoint quiz without any AI call."""
    payload = request.get_json(silent=True) or {}
    try:
        quiz = build_week_checkpoint_quiz(payload, include_answers=False)
        if quiz is None:
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "This roadmap week has no topics to quiz.",
                    }
                ),
                400,
            )
        return jsonify({"success": True, "quiz": quiz}), 200
    except RoadmapCheckpointError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@roadmap_checkpoints_bp.route("/api/roadmap/checkpoints/submit", methods=["POST"])
def api_submit_week_checkpoint():
    """Grade a week's checkpoint quiz against the local question bank and save results."""
    payload = request.get_json(silent=True) or {}
    student_id = _resolve_student_id()
    try:
        result = grade_and_save_checkpoint_submission(
            payload=payload,
            student_id=student_id,
            session_store=flask_session,
        )
        return jsonify({"success": True, "result": result}), 200
    except RoadmapCheckpointError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
