import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.burnout_risk import (
    evaluate_burnout_risk,
    get_burnout_dashboard,
    set_burnout_opt_out,
)

burnout_risk_bp = Blueprint("burnout_risk", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@burnout_risk_bp.route("/burnout-risk-dashboard", methods=["GET"])
def burnout_risk_page():
    user_id = _resolve_user_id()
    dashboard = get_burnout_dashboard(user_id)
    return render_template("burnout_risk_dashboard.html", dashboard=dashboard)


@burnout_risk_bp.route("/api/burnout-risk/evaluate", methods=["POST"])
def api_evaluate_burnout():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    dashboard = evaluate_burnout_risk(user_id, payload)
    return jsonify({"success": True, "dashboard": dashboard}), 201


@burnout_risk_bp.route("/api/burnout-risk/opt-out", methods=["POST"])
def api_burnout_opt_out():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    opted_out = bool(payload.get("opted_out", False))
    res = set_burnout_opt_out(user_id, opted_out)
    return jsonify({"success": True, "preference": res}), 200
