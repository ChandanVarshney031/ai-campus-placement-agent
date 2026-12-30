import uuid
from flask import Blueprint, jsonify, render_template, request, session

from utils.oa_test_series import (
    OATestSeriesError,
    get_test_series,
    list_user_attempts,
    load_test_series_catalog,
    submit_mock_attempt,
)

oa_test_series_bp = Blueprint("oa_test_series", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@oa_test_series_bp.route("/oa-test-series", methods=["GET"])
def oa_test_series_page():
    user_id = _resolve_user_id()
    company = request.args.get("company")
    catalog = load_test_series_catalog(company=company)
    attempts = list_user_attempts(user_id)
    return render_template(
        "oa_test_series.html",
        catalog=catalog,
        attempts=attempts,
        selected_company=company or "",
    )


@oa_test_series_bp.route("/api/oa-test-series", methods=["GET"])
def api_list_oa_series():
    company = request.args.get("company")
    catalog = load_test_series_catalog(company=company)
    return jsonify({"success": True, "series": catalog}), 200


@oa_test_series_bp.route("/api/oa-test-series/<series_id>", methods=["GET"])
def api_get_oa_series(series_id: str):
    try:
        series = get_test_series(series_id)
        return jsonify({"success": True, "series": series}), 200
    except OATestSeriesError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@oa_test_series_bp.route("/api/oa-test-series/<series_id>/submit", methods=["POST"])
def api_submit_oa_attempt(series_id: str):
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        attempt = submit_mock_attempt(user_id, series_id, payload)
        return jsonify({"success": True, "attempt": attempt}), 201
    except OATestSeriesError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
