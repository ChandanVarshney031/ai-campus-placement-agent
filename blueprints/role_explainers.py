"""
Day-in-the-Life Role Explainers Blueprint (#2431)
================================================
Serves searchable and filterable explainers for 10 tech roles with typical
daily tasks, tools, skills, growth paths, misconceptions, last-reviewed date,
and direct links to matching roadmaps and skill gap views.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from flask import Blueprint, jsonify, render_template, request, session as flask_session

from utils.database import get_recent_analyses
from utils.role_explainers_service import (
    RoleExplainersError,
    filter_role_explainers,
    get_role_explainer,
)

role_explainers_bp = Blueprint("role_explainers", __name__)


def _latest_analysis_id() -> Optional[str]:
    try:
        sid = flask_session.get("user_id") or flask_session.get("student_id")
        if not sid:
            return None
        recent = get_recent_analyses(limit=1)
        if recent and isinstance(recent[0], dict) and recent[0].get("id"):
            return str(recent[0]["id"])
    except Exception:
        return None
    return None


def _attach_live_skill_gap_links(roles: List[Dict], analysis_id: Optional[str]) -> None:
    if not analysis_id:
        return
    for role in roles:
        sg_role = role.get("skill_gap_role_id") or role.get("id")
        role["skill_gap_url"] = f"/dashboard/{analysis_id}?role={sg_role}#roleSkillGap"


@role_explainers_bp.route("/roles", methods=["GET"])
def role_explainers_page():
    """Renders searchable and filterable day-in-the-life role explainers."""
    query = request.args.get("q", "")
    category = request.args.get("category", "all")
    payload = filter_role_explainers(query=query, category=category)
    _attach_live_skill_gap_links(payload["roles"], _latest_analysis_id())
    return render_template("role_explainers.html", data=payload, selected_role=None)


@role_explainers_bp.route("/roles/<role_id>", methods=["GET"])
def role_explainer_detail_page(role_id: str):
    """Renders the role list focused on a specific role explainer."""
    try:
        selected = get_role_explainer(role_id)
    except RoleExplainersError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code

    payload = filter_role_explainers(query="", category="all")
    latest_id = _latest_analysis_id()
    _attach_live_skill_gap_links(payload["roles"], latest_id)
    _attach_live_skill_gap_links([selected], latest_id)
    return render_template("role_explainers.html", data=payload, selected_role=selected)


@role_explainers_bp.route("/api/role-explainers", methods=["GET"])
def api_list_role_explainers():
    """Returns searchable/filterable role explainers in JSON format."""
    query = request.args.get("q", "")
    category = request.args.get("category", "all")
    payload = filter_role_explainers(query=query, category=category)
    _attach_live_skill_gap_links(payload["roles"], _latest_analysis_id())
    return jsonify({"success": True, **payload}), 200


@role_explainers_bp.route("/api/role-explainers/<role_id>", methods=["GET"])
def api_get_role_explainer(role_id: str):
    """Returns a single role explainer by ID."""
    try:
        role = get_role_explainer(role_id)
        _attach_live_skill_gap_links([role], _latest_analysis_id())
        return jsonify({"success": True, "role": role}), 200
    except RoleExplainersError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
