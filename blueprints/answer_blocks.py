"""
Personal Reusable Portal Answer Blocks Blueprint (#2444)
=======================================================
Provides a private library of named, copy-ready answer blocks pre-filled from
resume/profile data, with create/edit/delete/copy, regeneration from latest
resume data, last-reviewed date tracking, and data export inclusion.
"""

from __future__ import annotations

from typing import Any, Optional, Tuple

from flask import (
    Blueprint,
    current_app,
    g,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session as flask_session,
    url_for,
)

from utils.answer_blocks_service import (
    CATEGORY_LABELS,
    VALID_BLOCK_CATEGORIES,
    AnswerBlockError,
    create_answer_block,
    delete_answer_block,
    list_answer_blocks,
    load_student_resume_context,
    mark_answer_block_reviewed,
    regenerate_answer_block,
    update_answer_block,
)

answer_blocks_bp = Blueprint("answer_blocks", __name__)


def _resolve_owner_student_id() -> Tuple[Optional[str], Any]:
    """Resolve authenticated student owner or deny anonymous cross-tenant access."""
    user_obj = flask_session.get("user")
    uid = (
        flask_session.get("user_id")
        or (user_obj.get("id") if isinstance(user_obj, dict) else None)
        or getattr(g, "user_id", None)
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip(), None

    if current_app.config.get("TESTING") and not current_app.config.get("ENFORCE_LOGIN_IN_TESTS"):
        return "default_student", None

    if request.path.startswith("/api/") or request.is_json:
        return None, (jsonify({"success": False, "message": "Authentication required."}), 401)
    return None, redirect(url_for("login", next=request.path))


def _private_response(payload: Any, status_code: int = 200) -> Any:
    resp = make_response(payload, status_code)
    resp.headers["Cache-Control"] = "no-store, private"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    return resp


@answer_blocks_bp.route("/answer-blocks", methods=["GET"])
def answer_blocks_page():
    """Render the student's private reusable portal answer blocks library."""
    student_id, err_resp = _resolve_owner_student_id()
    if err_resp is not None:
        return err_resp

    db_path = current_app.config.get("DATABASE_PATH")
    category_filter = (request.args.get("category") or "all").strip()
    blocks = list_answer_blocks(
        student_id,
        auto_prefill=True,
        category=category_filter,
        db_path=db_path,
    )
    resume_ctx = load_student_resume_context(student_id, db_path=db_path)

    return _private_response(
        render_template(
            "answer_blocks.html",
            blocks=blocks,
            categories=VALID_BLOCK_CATEGORIES,
            category_labels=CATEGORY_LABELS,
            current_category=category_filter,
            has_resume_data=resume_ctx["has_resume_data"],
            source_analysis_id=resume_ctx["source_analysis_id"],
        )
    )


@answer_blocks_bp.route("/api/answer-blocks", methods=["GET"])
def api_list_answer_blocks():
    """List private answer blocks belonging solely to the authenticated student."""
    student_id, err_resp = _resolve_owner_student_id()
    if err_resp is not None:
        return err_resp

    db_path = current_app.config.get("DATABASE_PATH")
    category_filter = (request.args.get("category") or "all").strip()
    auto_prefill = str(request.args.get("auto_prefill", "true")).lower() not in ("0", "false", "no")

    try:
        blocks = list_answer_blocks(
            student_id,
            auto_prefill=auto_prefill,
            category=category_filter,
            db_path=db_path,
        )
        resume_ctx = load_student_resume_context(student_id, db_path=db_path)
    except AnswerBlockError as exc:
        return _private_response(jsonify({"success": False, "message": exc.message}), exc.status_code)

    from utils.pagination_helper import enforce_list_response_limits

    payload, headers = enforce_list_response_limits(
        {
            "success": True,
            "blocks": blocks,
            "has_resume_data": resume_ctx["has_resume_data"],
            "source_analysis_id": resume_ctx["source_analysis_id"],
        },
        request.args,
        list_key="blocks",
    )
    resp = _private_response(jsonify(payload), 200)
    for hk, hv in headers.items():
        resp.headers[hk] = hv
    return resp


@answer_blocks_bp.route("/api/answer-blocks", methods=["POST"])
def api_create_answer_block():
    """Create a new private named answer block."""
    student_id, err_resp = _resolve_owner_student_id()
    if err_resp is not None:
        return err_resp

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        created = create_answer_block(student_id, payload, db_path=db_path)
    except AnswerBlockError as exc:
        return _private_response(jsonify({"success": False, "message": exc.message}), exc.status_code)

    blocks = list_answer_blocks(student_id, auto_prefill=False, db_path=db_path)
    return _private_response(jsonify({"success": True, "block": created, "blocks": blocks}), 201)


@answer_blocks_bp.route("/api/answer-blocks/<block_id>", methods=["PUT", "PATCH"])
def api_update_answer_block(block_id: str):
    """Edit an existing owned answer block and update its last-reviewed date."""
    student_id, err_resp = _resolve_owner_student_id()
    if err_resp is not None:
        return err_resp

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        updated = update_answer_block(student_id, block_id, payload, db_path=db_path)
    except AnswerBlockError as exc:
        return _private_response(jsonify({"success": False, "message": exc.message}), exc.status_code)

    blocks = list_answer_blocks(student_id, auto_prefill=False, db_path=db_path)
    return _private_response(jsonify({"success": True, "block": updated, "blocks": blocks}), 200)


@answer_blocks_bp.route("/api/answer-blocks/<block_id>/review", methods=["POST"])
def api_mark_answer_block_reviewed(block_id: str):
    """Mark an owned answer block as reviewed today."""
    student_id, err_resp = _resolve_owner_student_id()
    if err_resp is not None:
        return err_resp

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        updated = mark_answer_block_reviewed(student_id, block_id, db_path=db_path)
    except AnswerBlockError as exc:
        return _private_response(jsonify({"success": False, "message": exc.message}), exc.status_code)

    blocks = list_answer_blocks(student_id, auto_prefill=False, db_path=db_path)
    return _private_response(jsonify({"success": True, "block": updated, "blocks": blocks}), 200)


@answer_blocks_bp.route("/api/answer-blocks/<block_id>", methods=["DELETE"])
def api_delete_answer_block(block_id: str):
    """Delete an owned answer block."""
    student_id, err_resp = _resolve_owner_student_id()
    if err_resp is not None:
        return err_resp

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        delete_answer_block(student_id, block_id, db_path=db_path)
    except AnswerBlockError as exc:
        return _private_response(jsonify({"success": False, "message": exc.message}), exc.status_code)

    blocks = list_answer_blocks(student_id, auto_prefill=False, db_path=db_path)
    return _private_response(jsonify({"success": True, "blocks": blocks}), 200)


@answer_blocks_bp.route("/api/answer-blocks/regenerate", methods=["POST"])
def api_regenerate_all_answer_blocks():
    """Regenerate standard pre-filled answer blocks from the student's latest resume data."""
    student_id, err_resp = _resolve_owner_student_id()
    if err_resp is not None:
        return err_resp

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        result = regenerate_answer_block(student_id, block_id=None, db_path=db_path)
    except AnswerBlockError as exc:
        return _private_response(jsonify({"success": False, "message": exc.message}), exc.status_code)

    return _private_response(jsonify({"success": True, **result}), 200)


@answer_blocks_bp.route("/api/answer-blocks/<block_id>/regenerate", methods=["POST"])
def api_regenerate_single_answer_block(block_id: str):
    """Regenerate a single owned pre-filled answer block from the latest resume data."""
    student_id, err_resp = _resolve_owner_student_id()
    if err_resp is not None:
        return err_resp

    db_path = current_app.config.get("DATABASE_PATH")
    try:
        result = regenerate_answer_block(student_id, block_id=block_id, db_path=db_path)
    except AnswerBlockError as exc:
        return _private_response(jsonify({"success": False, "message": exc.message}), exc.status_code)

    blocks = list_answer_blocks(student_id, auto_prefill=False, db_path=db_path)
    return _private_response(jsonify({"success": True, **result, "blocks": blocks}), 200)
