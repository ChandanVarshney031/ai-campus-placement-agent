"""
Placed Senior Stories & Admin Moderation Blueprint (#2430)
==========================================================
Lets placed students share structured preparation stories with explicit
consent and optional anonymity, lets seniors edit or remove their stories at
any time, requires admin approval before publication, and provides filtering by
company, branch, and graduation year.
"""

from __future__ import annotations

from typing import Optional

from flask import Blueprint, jsonify, render_template, request, session as flask_session

import config
from utils.senior_stories_service import (
    SeniorStoryError,
    delete_own_senior_story,
    list_author_senior_stories,
    list_moderation_queue,
    list_published_senior_stories,
    moderate_senior_story,
    submit_senior_story,
    update_own_senior_story,
)
from utils.two_factor_policy import is_admin_2fa_required

senior_stories_bp = Blueprint("senior_stories", __name__)


def _resolve_author_id() -> Optional[str]:
    user_obj = flask_session.get("user")
    uid = (
        (user_obj.get("id") if isinstance(user_obj, dict) else None)
        or flask_session.get("user_id")
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


def _is_admin_authorized() -> bool:
    if flask_session.get("require_2fa_setup") and is_admin_2fa_required():
        return False

    configured_key = getattr(config, "ADMIN_SECRET_KEY", "admin-default-secret-key-2026")
    admin_header = request.headers.get("X-Admin-Key")
    admin_param = request.args.get("admin_key")
    if (admin_header and admin_header == configured_key) or (admin_param and admin_param == configured_key):
        return True

    user_obj = flask_session.get("user")
    nested_role = user_obj.get("role") if isinstance(user_obj, dict) else None
    return bool(
        flask_session.get("is_admin") is True
        or str(flask_session.get("user_role") or "").strip().lower() == "admin"
        or str(flask_session.get("role") or "").strip().lower() == "admin"
        or str(nested_role or "").strip().lower() == "admin"
    )


def _resolve_admin_actor_id() -> str:
    uid = _resolve_author_id() or flask_session.get("admin_id")
    if uid:
        return uid
    if request.headers.get("X-Admin-Key") or request.args.get("admin_key"):
        return "admin_api_key"
    return "admin"


@senior_stories_bp.route("/senior-stories", methods=["GET"])
def senior_stories_page():
    """Renders placed senior stories with company/branch/year filters."""
    company = request.args.get("company", "")
    branch = request.args.get("branch", "")
    year = request.args.get("year", "")
    query = request.args.get("q", "")

    published = list_published_senior_stories(
        company=company,
        branch=branch,
        graduation_year=year,
        query=query,
    )
    author_id = _resolve_author_id()
    my_stories = list_author_senior_stories(author_id=author_id) if author_id else []
    is_admin = _is_admin_authorized()
    mod_queue = list_moderation_queue(actor_role="admin", status_filter="pending") if is_admin else []

    return render_template(
        "senior_stories.html",
        data=published,
        my_stories=my_stories,
        moderation_queue=mod_queue,
        is_admin=is_admin,
        signed_in=bool(author_id),
        selected_company=company,
        selected_branch=branch,
        selected_year=year,
        selected_query=query,
    )


@senior_stories_bp.route("/api/senior-stories", methods=["GET", "POST"])
def api_senior_stories_collection():
    """Lists approved stories (GET) or submits a story for moderation (POST)."""
    if request.method == "GET":
        try:
            res = list_published_senior_stories(
                company=request.args.get("company", ""),
                branch=request.args.get("branch", ""),
                graduation_year=request.args.get("year", ""),
                query=request.args.get("q", ""),
            )
            return jsonify({"success": True, **res}), 200
        except SeniorStoryError as exc:
            return jsonify({"success": False, "error": exc.message}), exc.status_code

    author_id = _resolve_author_id()
    if not author_id:
        return jsonify({"success": False, "error": "Authentication required to submit a story."}), 401

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON object payload is required."}), 400

    try:
        story = submit_senior_story(
            author_id=author_id,
            company=payload.get("company", ""),
            role=payload.get("role", ""),
            branch=payload.get("branch", ""),
            graduation_year=payload.get("graduation_year"),
            prep_timeline=payload.get("prep_timeline", ""),
            mistakes_made=payload.get("mistakes_made", ""),
            advice=payload.get("advice", ""),
            consent_given=payload.get("consent_given"),
            is_anonymous=payload.get("is_anonymous", False),
            author_name=payload.get("author_name", flask_session.get("user_name") or ""),
            author_contact=payload.get("author_contact", ""),
        )
        return jsonify({"success": True, "story": story}), 201
    except SeniorStoryError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@senior_stories_bp.route("/api/senior-stories/mine", methods=["GET"])
def api_my_senior_stories():
    """Returns stories submitted by the authenticated author."""
    author_id = _resolve_author_id()
    if not author_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401
    return jsonify({"success": True, "stories": list_author_senior_stories(author_id=author_id)}), 200


@senior_stories_bp.route("/api/senior-stories/<story_id>", methods=["PUT", "PATCH", "DELETE"])
def api_manage_own_senior_story(story_id: str):
    """Lets an author edit or remove their submitted story at any time."""
    author_id = _resolve_author_id()
    if not author_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    try:
        if request.method == "DELETE":
            res = delete_own_senior_story(story_id=story_id, author_id=author_id)
            return jsonify({"success": True, **res}), 200

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"success": False, "error": "JSON object payload is required."}), 400
        story = update_own_senior_story(
            story_id=story_id,
            author_id=author_id,
            updates=payload,
        )
        return jsonify({"success": True, "story": story}), 200
    except SeniorStoryError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@senior_stories_bp.route("/api/admin/senior-stories/queue", methods=["GET"])
def api_admin_senior_stories_queue():
    """Admin-only queue of pending/rejected/approved senior stories."""
    if not _is_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    status = request.args.get("status", "pending")
    stories = list_moderation_queue(actor_role="admin", status_filter=status)
    return jsonify({"success": True, "stories": stories}), 200


@senior_stories_bp.route("/api/admin/senior-stories/<story_id>/moderate", methods=["POST"])
def api_admin_moderate_senior_story(story_id: str):
    """Admin-only approve or reject endpoint."""
    if not _is_admin_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        story = moderate_senior_story(
            story_id=story_id,
            action=str(payload.get("action") or ""),
            moderator_id=_resolve_admin_actor_id(),
            actor_role="admin",
            notes=str(payload.get("notes") or ""),
        )
        return jsonify({"success": True, "story": story}), 200
    except SeniorStoryError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
