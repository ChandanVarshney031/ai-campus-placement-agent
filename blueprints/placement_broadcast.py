import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.placement_broadcast import (
    ANNOUNCEMENT_TEMPLATES,
    BroadcastError,
    create_broadcast,
    get_broadcast_analytics,
    list_broadcasts,
    record_read_receipt,
)

placement_broadcast_bp = Blueprint("placement_broadcast", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"admin-{uuid.uuid4().hex[:10]}"
    session["user_id"] = uid
    return uid


@placement_broadcast_bp.route("/admin/broadcasts", methods=["GET"])
def admin_broadcasts_page():
    broadcasts = list_broadcasts()
    return render_template(
        "placement_broadcast.html",
        templates=ANNOUNCEMENT_TEMPLATES,
        broadcasts=broadcasts,
    )


@placement_broadcast_bp.route("/api/admin/broadcasts", methods=["GET", "POST"])
def api_admin_broadcasts():
    admin_id = _resolve_user_id()
    if request.method == "GET":
        return jsonify({"success": True, "broadcasts": list_broadcasts()}), 200

    payload = request.get_json(silent=True) or {}
    try:
        broadcast = create_broadcast(admin_id, payload)
        return jsonify({"success": True, "broadcast": broadcast}), 201
    except BroadcastError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@placement_broadcast_bp.route("/api/admin/broadcasts/<broadcast_id>/analytics", methods=["GET"])
def api_broadcast_analytics(broadcast_id: str):
    try:
        analytics = get_broadcast_analytics(broadcast_id)
        return jsonify({"success": True, "analytics": analytics}), 200
    except BroadcastError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@placement_broadcast_bp.route("/api/admin/broadcasts/<broadcast_id>/read", methods=["POST"])
def api_record_broadcast_read(broadcast_id: str):
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    channel = str(payload.get("channel") or "in_app").strip()
    try:
        analytics = record_read_receipt(broadcast_id, user_id, channel=channel)
        return jsonify({"success": True, "analytics": analytics}), 200
    except BroadcastError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
