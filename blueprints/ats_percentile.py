"""
Anonymized ATS Peer Percentile Blueprint (#985)
=============================================
Exposes aggregate-only cohort ATS score percentiles (requiring >= 20 opted-in
students per college/branch/year bucket) and student opt-in/opt-out settings
with zero exposure of individual scores or identities.
"""

from __future__ import annotations

from typing import Any, Optional

from flask import Blueprint, jsonify, request, session as flask_session

from utils.ats_percentile_service import (
    MIN_GROUP_SIZE,
    WHAT_IS_SHARED_EXPLANATION,
    AtsPercentileError,
    get_anonymized_bucket_percentile,
    get_student_ats_percentile_opt_in,
    set_student_ats_percentile_opt_in,
)

ats_percentile_bp = Blueprint("ats_percentile", __name__)


def _parse_bool(value: Any, default: Optional[bool] = None) -> Optional[bool]:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _resolve_student_id() -> Optional[str]:
    user_obj = flask_session.get("user")
    uid = (
        (user_obj.get("id") if isinstance(user_obj, dict) else None)
        or flask_session.get("user_id")
        or flask_session.get("student_id")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    return None


@ats_percentile_bp.route("/api/settings/ats-percentile", methods=["GET", "POST", "PUT", "PATCH"])
def api_ats_percentile_opt_in_setting():
    """Gets or updates the student's opt-in preference for anonymized ATS percentiles."""
    student_id = _resolve_student_id()
    if request.method == "GET":
        target_id = student_id or request.args.get("student_id")
        return (
            jsonify(
                {
                    "success": True,
                    "opted_in": get_student_ats_percentile_opt_in(target_id),
                    "min_group_size": MIN_GROUP_SIZE,
                    "explanation": WHAT_IS_SHARED_EXPLANATION,
                }
            ),
            200,
        )

    if not student_id:
        return jsonify({"success": False, "error": "Authentication required to change percentile opt-in settings."}), 401

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON object payload is required."}), 400

    opted_in_val = _parse_bool(payload.get("opted_in"), default=None)
    if opted_in_val is None:
        return jsonify({"success": False, "error": "Boolean 'opted_in' field is required."}), 400

    try:
        res = set_student_ats_percentile_opt_in(
            student_id=student_id,
            opted_in=opted_in_val,
            college=payload.get("college"),
            branch=payload.get("branch") or payload.get("department"),
            grad_year=payload.get("grad_year"),
            latest_ats_score=payload.get("ats_score"),
        )
        return jsonify({"success": True, **res}), 200
    except AtsPercentileError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@ats_percentile_bp.route("/api/ats-percentile", methods=["GET"])
def api_get_ats_percentile_aggregate():
    """
    Returns strictly aggregate-only cohort statistics & student percentile for
    their college/branch/year bucket when group_size >= MIN_GROUP_SIZE (20).
    Never returns individual scores, names, or contributor records.
    """
    student_id = _resolve_student_id()
    raw_score = request.args.get("ats_score")
    summary = get_anonymized_bucket_percentile(
        ats_score=raw_score,
        college=request.args.get("college"),
        branch=request.args.get("branch") or request.args.get("department"),
        grad_year=request.args.get("grad_year"),
        student_id=student_id,
    )
    return jsonify({"success": True, "summary": summary}), 200
