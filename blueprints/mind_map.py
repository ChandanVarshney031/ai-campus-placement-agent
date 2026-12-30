import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.mind_map_builder import (
    MindMapError,
    get_shared_mind_map,
    list_mind_maps,
    save_mind_map,
)

mind_map_bp = Blueprint("mind_map", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@mind_map_bp.route("/mind-map-builder", methods=["GET"])
def mind_map_page():
    user_id = _resolve_user_id()
    maps = list_mind_maps(user_id)
    return render_template("mind_map_builder.html", maps=maps)


@mind_map_bp.route("/mind-map/share/<share_token>", methods=["GET"])
def shared_mind_map(share_token: str):
    try:
        m = get_shared_mind_map(share_token)
        return jsonify({"success": True, "mind_map": m}), 200
    except MindMapError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@mind_map_bp.route("/api/mind-map/save", methods=["POST"])
def api_save_mind_map():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        m = save_mind_map(user_id, payload)
        return jsonify({"success": True, "mind_map": m}), 201
    except MindMapError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
