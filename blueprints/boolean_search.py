from __future__ import annotations

from typing import Optional

from flask import (
    Blueprint,
    g,
    jsonify,
    make_response,
    render_template,
    request,
    session as flask_session,
)

from utils.boolean_job_search_service import (
    BOARD_OPERATOR_DOCS,
    BooleanSearchError,
    delete_saved_boolean_search,
    generate_boolean_job_searches,
    get_saved_boolean_searches,
    save_boolean_search,
)

boolean_search_bp = Blueprint("boolean_search", __name__)


def _resolve_student_id() -> Optional[str]:
    uid = (
        flask_session.get("user_id")
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


def _no_store(resp):
    resp.headers["Cache-Control"] = "private, no-store, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp


@boolean_search_bp.route("/boolean-job-search", methods=["GET"])
def boolean_job_search_page():
    """Render the Boolean Job Search String Generator & Saved Searches page (#2705)."""
    student_id = _resolve_student_id()
    saved = get_saved_boolean_searches(student_id=student_id, session_store=flask_session)
    resp = make_response(
        render_template(
            "boolean_job_search.html",
            board_docs=BOARD_OPERATOR_DOCS,
            saved_searches=saved,
        )
    )
    return _no_store(resp)


@boolean_search_bp.route("/api/boolean-search/generate", methods=["POST"])
def api_generate_boolean_search():
    """Generate Boolean search queries for LinkedIn, Indeed, and Google Jobs."""
    payload = request.get_json(silent=True) or {}
    try:
        result = generate_boolean_job_searches(payload)
        return jsonify({"success": True, **result}), 200
    except BooleanSearchError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@boolean_search_bp.route("/api/boolean-search/saved", methods=["GET", "POST"])
def api_saved_boolean_searches():
    """List or save Boolean job search strings for the current student/session."""
    student_id = _resolve_student_id()
    if request.method == "GET":
        saved = get_saved_boolean_searches(student_id=student_id, session_store=flask_session)
        return _no_store(jsonify({"success": True, "saved": saved})), 200

    payload = request.get_json(silent=True) or {}
    try:
        res = save_boolean_search(
            payload=payload,
            student_id=student_id,
            session_store=flask_session,
        )
        return _no_store(jsonify({"success": True, **res})), 201
    except BooleanSearchError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@boolean_search_bp.route("/api/boolean-search/saved/<search_id>", methods=["DELETE"])
def api_delete_saved_boolean_search(search_id: str):
    """Delete a saved Boolean search owned by the current student/session."""
    student_id = _resolve_student_id()
    try:
        saved = delete_saved_boolean_search(
            search_id=search_id,
            student_id=student_id,
            session_store=flask_session,
        )
        return _no_store(jsonify({"success": True, "saved": saved})), 200
    except BooleanSearchError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
