"""
Weekly Coordinator Digest Settings, Preview & Unsubscribe Blueprint (#2435)
===========================================================================
Provides coordinator/admin routes to configure the weekly aggregated email
schedule, manage recipient opt-ins, preview metrics without student names,
trigger an idempotent weekly send, inspect delivery logs, and allow
one-click token-based unsubscribes.
"""

from __future__ import annotations

from typing import Any, Optional, Tuple

from flask import (
    Blueprint,
    jsonify,
    render_template,
    request,
    session as flask_session,
)

import config
from utils.proxy_security import get_configured_base_url
from utils.two_factor_policy import is_admin_2fa_required
from utils.weekly_digest_service import (
    VALID_DAYS_OF_WEEK,
    WeeklyDigestError,
    compute_weekly_digest_metrics,
    get_digest_delivery_logs,
    get_digest_settings,
    list_digest_recipients,
    normalize_actor_role,
    send_weekly_digest_batch,
    unsubscribe_digest_recipient,
    update_digest_settings,
    upsert_digest_recipient,
)

weekly_digest_bp = Blueprint("weekly_digest", __name__)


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


def _resolve_actor_id() -> str:
    user_obj = flask_session.get("user")
    uid = (
        flask_session.get("admin_id")
        or (user_obj.get("id") if isinstance(user_obj, dict) else None)
        or (user_obj.get("email") if isinstance(user_obj, dict) else None)
        or flask_session.get("user_id")
        or flask_session.get("user_name")
        or flask_session.get("user_email")
    )
    if uid and str(uid).strip():
        return str(uid).strip()
    if request.headers.get("X-Admin-Key") or request.args.get("admin_key"):
        return "admin_api_key"
    return "admin"


def _resolve_admin_or_coordinator() -> Tuple[Optional[str], Optional[str]]:
    if flask_session.get("require_2fa_setup") and is_admin_2fa_required():
        return None, None

    configured_key = getattr(config, "ADMIN_SECRET_KEY", "admin-default-secret-key-2026")
    admin_header = request.headers.get("X-Admin-Key")
    admin_param = request.args.get("admin_key")
    if (admin_header and admin_header == configured_key) or (admin_param and admin_param == configured_key):
        return _resolve_actor_id(), "admin"

    if flask_session.get("is_admin") is True:
        return _resolve_actor_id(), "admin"

    user_obj = flask_session.get("user")
    nested_role = user_obj.get("role") if isinstance(user_obj, dict) else None
    for candidate in (
        flask_session.get("user_role"),
        flask_session.get("role"),
        nested_role,
    ):
        normalized = normalize_actor_role(candidate)
        if normalized:
            return _resolve_actor_id(), normalized
    return None, None


def _forbidden():
    return (
        jsonify(
            {
                "success": False,
                "error": "Unauthorized: Administrator or coordinator access required.",
            }
        ),
        403,
    )


@weekly_digest_bp.route("/admin/weekly-digest", methods=["GET"])
def weekly_digest_admin_page():
    """Renders admin/coordinator weekly digest schedule & privacy preview console."""
    actor_id, actor_role = _resolve_admin_or_coordinator()
    if not actor_role:
        return _forbidden()

    settings = get_digest_settings()
    metrics = compute_weekly_digest_metrics()
    recipients = list_digest_recipients()
    logs = get_digest_delivery_logs(limit=40)
    return render_template(
        "weekly_digest.html",
        settings=settings,
        metrics=metrics,
        recipients=recipients,
        delivery_logs=logs,
        valid_days=VALID_DAYS_OF_WEEK,
        actor_id=actor_id,
        actor_role=actor_role,
    )


@weekly_digest_bp.route("/api/admin/weekly-digest/settings", methods=["GET", "POST", "PUT"])
def api_weekly_digest_settings():
    """Gets or updates global digest enablement and weekly delivery day/hour."""
    actor_id, actor_role = _resolve_admin_or_coordinator()
    if not actor_role:
        return _forbidden()

    if request.method == "GET":
        return jsonify({"success": True, "settings": get_digest_settings()}), 200

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        updated = update_digest_settings(
            actor_id=actor_id or actor_role,
            actor_role=actor_role,
            enabled=_parse_bool(payload.get("enabled"), default=None),
            day_of_week=payload.get("day_of_week"),
            send_hour_utc=payload.get("send_hour_utc"),
        )
        return jsonify({"success": True, "settings": updated}), 200
    except WeeklyDigestError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@weekly_digest_bp.route("/api/admin/weekly-digest/recipients", methods=["GET", "POST"])
def api_weekly_digest_recipients():
    """Lists or subscribes coordinator/admin digest recipients."""
    _, actor_role = _resolve_admin_or_coordinator()
    if not actor_role:
        return _forbidden()

    if request.method == "GET":
        return jsonify({"success": True, "recipients": list_digest_recipients()}), 200

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        rec = upsert_digest_recipient(
            email=payload.get("email", ""),
            name=payload.get("name", ""),
            role=payload.get("role", "coordinator"),
            subscribed=bool(_parse_bool(payload.get("subscribed"), default=True)),
        )
        return jsonify({"success": True, "recipient": rec}), 201
    except WeeklyDigestError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@weekly_digest_bp.route("/api/admin/weekly-digest/preview", methods=["GET"])
def api_weekly_digest_preview():
    """Returns aggregated privacy-preserving weekly cohort metrics."""
    _, actor_role = _resolve_admin_or_coordinator()
    if not actor_role:
        return _forbidden()

    metrics = compute_weekly_digest_metrics()
    return jsonify({"success": True, "metrics": metrics}), 200


@weekly_digest_bp.route("/api/admin/weekly-digest/send", methods=["POST"])
def api_weekly_digest_send():
    """Triggers idempotent weekly digest delivery for subscribed recipients."""
    _, actor_role = _resolve_admin_or_coordinator()
    if not actor_role:
        return _forbidden()

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    force = bool(_parse_bool(payload.get("force"), default=True))
    try:
        result = send_weekly_digest_batch(
            actor_role=actor_role,
            force=force,
            respect_schedule=not force,
            base_url=get_configured_base_url(),
        )
        return jsonify({"success": True, **result}), 200
    except WeeklyDigestError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code


@weekly_digest_bp.route("/api/admin/weekly-digest/logs", methods=["GET"])
def api_weekly_digest_logs():
    """Returns recent weekly digest delivery attempts and error logs."""
    _, actor_role = _resolve_admin_or_coordinator()
    if not actor_role:
        return _forbidden()

    week_key = request.args.get("week_key") or None
    limit = request.args.get("limit", default=50, type=int) or 50
    return (
        jsonify(
            {
                "success": True,
                "logs": get_digest_delivery_logs(week_key=week_key, limit=limit),
            }
        ),
        200,
    )


@weekly_digest_bp.route("/api/admin/weekly-digest/unsubscribe", methods=["GET", "POST"])
def api_weekly_digest_unsubscribe():
    """
    Allows coordinators/admins to unsubscribe via one-click email token
    (no login required when presenting the signed token) or authenticated email.
    """
    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    token = request.args.get("token") or payload.get("token")
    email = payload.get("email") or request.args.get("email")
    if not token:
        _, actor_role = _resolve_admin_or_coordinator()
        if not actor_role:
            return _forbidden()

    try:
        rec = unsubscribe_digest_recipient(token=token, email=email)
        return jsonify({"success": True, "recipient": rec, "unsubscribed": True}), 200
    except WeeklyDigestError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
