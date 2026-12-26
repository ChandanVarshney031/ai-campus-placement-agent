"""
Timed Typing Test Practice Blueprint (#2715)
============================================
Serves curated timed typing test passages across short/medium/long lengths,
evaluates speed, accuracy, and common character mistakes, and stores history
to display improvement over time.
"""

from __future__ import annotations

from flask import Blueprint, g, jsonify, render_template, request, session as flask_session

from utils.typing_test_service import (
    get_typing_progress,
    load_typing_passages,
    record_typing_test_result,
)

typing_test_bp = Blueprint("typing_test", __name__)


def _resolve_student_id() -> str:
    uid = (
        flask_session.get("user_id")
        or (flask_session.get("user") or {}).get("id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
        or request.args.get("student_id")
        or "default_student"
    )
    return str(uid).strip() or "default_student"


@typing_test_bp.route("/typing-test", methods=["GET"])
def typing_test_page():
    """Render the accessible timed typing test practice arena and progress tracker."""
    selected_length = (request.args.get("length") or "all").strip().lower()
    passages = load_typing_passages(length_category=selected_length)
    student_id = _resolve_student_id()
    progress = get_typing_progress(student_id)

    return render_template(
        "typing_test.html",
        passages=passages,
        selected_length=selected_length,
        progress=progress,
    )


@typing_test_bp.route("/api/typing-test/passages", methods=["GET"])
def api_typing_test_passages():
    """Returns curated passages optionally filtered by length category."""
    length = (request.args.get("length") or "all").strip().lower()
    passages = load_typing_passages(length_category=length)
    return jsonify({"success": True, "count": len(passages), "passages": passages}), 200


@typing_test_bp.route("/api/typing-test/submit", methods=["POST"])
def api_submit_typing_test():
    """Scores and saves a timed typing test attempt."""
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    passage_id = str(payload.get("passage_id") or "").strip()
    typed_text = str(payload.get("typed_text") or "")
    elapsed_seconds = float(payload.get("elapsed_seconds") or 1.0)
    backspace_count = int(payload.get("backspace_count") or 0)
    paste_attempts_blocked = int(payload.get("paste_attempts_blocked") or 0)

    if not passage_id:
        return jsonify({"success": False, "error": "passage_id is required."}), 400

    student_id = _resolve_student_id()
    try:
        result = record_typing_test_result(
            student_id=student_id,
            passage_id=passage_id,
            typed_text=typed_text,
            elapsed_seconds=elapsed_seconds,
            backspace_count=backspace_count,
            paste_attempts_blocked=paste_attempts_blocked,
        )
        progress = get_typing_progress(student_id)
        return jsonify({"success": True, "result": result, "progress": progress}), 200
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 404


@typing_test_bp.route("/api/typing-test/history", methods=["GET"])
def api_typing_test_history():
    """Returns stored typing test attempts and improvement summary."""
    student_id = _resolve_student_id()
    progress = get_typing_progress(student_id)
    return jsonify({"success": True, "progress": progress}), 200
