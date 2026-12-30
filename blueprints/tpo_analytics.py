import uuid
from flask import Blueprint, Response, jsonify, render_template, request, session

from utils.tpo_analytics import (
    K_ANONYMITY_FLOOR,
    export_analytics_csv,
    get_institution_analytics,
    get_student_opt_in,
    set_student_opt_in,
)

tpo_analytics_bp = Blueprint("tpo_analytics", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@tpo_analytics_bp.route("/institution/analytics", methods=["GET"])
def institution_analytics_page():
    user_id = _resolve_user_id()
    analytics = get_institution_analytics(k_floor=K_ANONYMITY_FLOOR)
    opt_in = get_student_opt_in(user_id)
    return render_template("tpo_analytics.html", analytics=analytics, opt_in=opt_in)


@tpo_analytics_bp.route("/api/institution/analytics", methods=["GET"])
def api_institution_analytics():
    analytics = get_institution_analytics(k_floor=K_ANONYMITY_FLOOR)
    return jsonify({"success": True, "analytics": analytics}), 200


@tpo_analytics_bp.route("/api/institution/analytics/opt-in", methods=["GET", "POST"])
def api_student_opt_in():
    user_id = _resolve_user_id()
    if request.method == "GET":
        return jsonify({"success": True, "opt_in": get_student_opt_in(user_id)}), 200

    payload = request.get_json(silent=True) or {}
    result = set_student_opt_in(user_id, payload)
    return jsonify({"success": True, "opt_in": result}), 200


@tpo_analytics_bp.route("/api/institution/analytics/export", methods=["GET"])
def api_export_institution_analytics():
    csv_content = export_analytics_csv(k_floor=K_ANONYMITY_FLOOR)
    return Response(
        csv_content,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="tpo_placement_analytics.csv"'
        },
    )
