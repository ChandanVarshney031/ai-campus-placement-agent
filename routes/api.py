"""
Api feature area routes & endpoints (#553).
Handles shared/utility APIs including health checks, status, translations, and walkthroughs.
"""

import os
import io
import shutil
import uuid
import json
import time
import logging
import re
import secrets
import hashlib
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify,
    send_file,
    Response,
    make_response,
    session as flask_session,
    stream_with_context,
    current_app,
    g,
)
from utils.safe_return_url import resolve_user_redirect
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import RequestEntityTooLarge, HTTPException
from utils.rate_limiter import rate_limit
from utils.csrf import csrf
from utils.version import get_app_version
import config
from db import migrations as migration_registry
from utils.email_service import EmailNotificationService
from .common import (
    WALKTHROUGH_STEPS_CATALOG,
    get_db_connection,
)
from utils.password_security import evaluate_password_strength
from utils.pagination import Pagination
from utils.cohort_analytics import CohortAnalyticsService
from utils.resume_pii_service import pii_service, REDACTION_TOKENS
from utils.batch_analyzer import run_batch_company_comparison
from agents.job_recommendation_agent import JobRecommendationAgent
from utils.ats_score_service import evaluate_resume_ats_score

from utils.job_feed_service import JobFeedService
from agents.coordinator import CoordinatorAgent
from agents.interview_agent import InterviewAgent
from agents.coding_agent import CodingAssessmentAgent
from agents.star_agent import StarEvaluationAgent
from agents.github_agent import GitHubAnalyzerAgent
from agents.internship_agent import InternshipRecommendationAgent
from agents.linkedin_agent import LinkedInAgent
from agents.coding_practice_agent import CodingPracticeAgent
from agents.outreach_agent import OutreachGeneratorAgent
from agents.self_introduction_agent import SelfIntroductionAgent, calculate_speaking_time
from agents.project_deep_dive_agent import ProjectDeepDiveAgent
from agents.role_prep_agent import role_prep_agent, SUPPORTED_ROLES
from utils.i18n import (
    get_translation,
    get_all_translations_for_locale,
    SUPPORTED_LOCALES,
    DEFAULT_LOCALE,
    LOCALE_NAMES,
)
from utils.output_localization import (
    DEFAULT_OUTPUT_LOCALE,
    OUTPUT_LOCALE_NAMES,
    SUPPORTED_OUTPUT_LOCALES,
    resolve_output_locale,
)
from utils.csrf import csrf, CSRFError, generate_csrf
from utils.logger_config import (
    configure_logging,
    get_current_request_id,
    set_current_request_id,
    register_sensitive_text,
    clear_sensitive_texts,
)

logger = logging.getLogger(__name__)

api_bp = Blueprint("api", __name__)

def _scrub_health_error(err: Exception) -> str:
    """Redact API keys, tokens, and database DSN credentials from health error messages."""
    from utils.llm.errors import scrub_api_key

    clean = scrub_api_key(str(err))
    return re.sub(r"://([^:/?#\s]+):([^@/?#\s]+)@", r"://\1:[REDACTED]@", clean)


@api_bp.route("/healthz", methods=["GET"], endpoint="healthz")
@api_bp.route("/health", methods=["GET"], endpoint="health")
@api_bp.route("/api/health", methods=["GET"], endpoint="api_health")
def health_check():
    """
    Production-grade Kubernetes / Docker / Cloud liveness and readiness probe endpoint.
    Performs checks on:
    - Database connectivity and query response time (without calling external AI APIs)
    - Storage directories accessibility (uploads, reports)
    - Local AI provider configuration status (never calls Gemini or exposes secrets)
    """
    start_time = time.time()
    checks = {
        "database": {"status": "unknown"},
        "storage": {"status": "unknown"},
        "gemini_config": {"status": "unknown"},
    }
    all_healthy = True

    # 1. Database check
    conn = None
    try:
        conn = get_db_connection()
        conn.execute("SELECT 1").fetchone()
        try:
            from utils.persistent_db import get_persistence_status
            db_engine = get_persistence_status().get("backend", "sqlite")
        except Exception:
            db_engine = getattr(config, "DB_TYPE", "sqlite")
        checks["database"] = {"status": "healthy", "engine": db_engine}
    except Exception as db_err:
        all_healthy = False
        checks["database"] = {"status": "unhealthy", "error": _scrub_health_error(db_err)}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    # 2. Storage write permissions
    try:
        uploads_ok = os.path.exists(config.UPLOAD_FOLDER) and os.access(config.UPLOAD_FOLDER, os.W_OK)
        reports_ok = os.path.exists(config.REPORT_FOLDER) and os.access(config.REPORT_FOLDER, os.W_OK)
        if uploads_ok and reports_ok:
            checks["storage"] = {"status": "healthy", "writable": True}
        else:
            all_healthy = False
            checks["storage"] = {
                "status": "unhealthy",
                "uploads_writable": uploads_ok,
                "reports_writable": reports_ok,
            }
    except Exception as st_err:
        all_healthy = False
        checks["storage"] = {"status": "unhealthy", "error": _scrub_health_error(st_err)}

    # 3. AI provider configuration check (local config check only; never calls Gemini)
    from utils.llm.service import get_provider, is_ai_configured

    try:
        active_provider = get_provider()
        provider_configured = is_ai_configured(active_provider)
        checks["ai_provider"] = {
            "provider": active_provider.provider_name,
            "model": active_provider.default_model,
            "status": "configured" if provider_configured else "unconfigured_or_placeholder",
        }
    except Exception:
        provider_configured = False
        checks["ai_provider"] = {"status": "unconfigured_or_placeholder"}

    api_key = config.GEMINI_API_KEY
    if (api_key and api_key != "YOUR_GEMINI_API_KEY_HERE") or provider_configured:
        checks["gemini_config"] = {"status": "configured"}
    else:
        checks["gemini_config"] = {"status": "unconfigured_or_placeholder"}

    latency_ms = round((time.time() - start_time) * 1000, 2)
    try:
        from utils.persistent_db import get_persistence_status

        p_status = get_persistence_status()
        checks["persistence"] = {
            "status": "ephemeral" if p_status.get("storage_mode") == "ephemeral_sqlite" else "ok",
            "mode": p_status.get("storage_mode"),
            "is_serverless": bool(p_status.get("is_serverless")),
            "is_persistent": bool(p_status.get("is_persistent")),
        }
    except Exception:
        checks["persistence"] = {"status": "unknown"}

    http_status = 200 if all_healthy else 503
    if all_healthy:
        status_value = "ok" if request.path == "/health" else "healthy"
    else:
        status_value = "degraded"

    return jsonify({
        "status": status_value,
        "service": "ai-campus-placement-agent",
        "version": get_app_version(),
        "latency_ms": latency_ms,
        "checks": checks,
    }), http_status


@api_bp.route("/api/ai-provider", methods=["GET"], endpoint="api_ai_provider")
def api_ai_provider():
    """Returns active LLM provider metadata (local vs hosted) without exposing secrets."""
    from utils.llm_provider import get_provider_info
    return jsonify({"success": True, **get_provider_info()}), 200


@api_bp.route("/status", methods=["GET"], endpoint="system_status_page")
def system_status_page():
    """
    Public Status Page for Application Services (#460).
    Displays real-time operational status of Application, Database, and AI Integration
    without exposing secrets, internal credentials, or tokens.
    Returns HTML status dashboard, or JSON if requested via Accept header / ?format=json.
    """
    from utils.status_service import get_system_status
    status_data, http_code = get_system_status()

    is_json = (
        request.args.get("format") == "json"
        or "application/json" in request.headers.get("Accept", "")
        or request.is_json
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
    )
    if is_json:
        return jsonify(status_data), http_code

    return render_template("status.html", status_data=status_data), http_code


@api_bp.route("/api/status", methods=["GET"], endpoint="api_system_status")
@api_bp.route("/api/v1/status", methods=["GET"], endpoint="api_v1_system_status")
@csrf.exempt
def api_system_status():
    """
    Public JSON status endpoint for application services (#460).
    Reports standardized operational status ('operational', 'degraded', 'unavailable')
    for Application, Database, and AI Integration without exposing secrets or credentials.
    """
    from utils.status_service import get_system_status
    status_data, http_code = get_system_status()
    return jsonify(status_data), http_code


@api_bp.route("/set-language/<lang_code>", methods=["GET"], endpoint="set_language")
def set_language(lang_code):
    """Set the active UI locale for the current session."""
    current_locale = flask_session.get("locale") or DEFAULT_LOCALE
    normalized = (lang_code or "").strip().lower()

    if normalized in SUPPORTED_LOCALES:
        flask_session["locale"] = normalized
    elif current_locale in SUPPORTED_LOCALES:
        flask_session["locale"] = current_locale
    else:
        flask_session["locale"] = DEFAULT_LOCALE

    flash(get_translation("lang_switch_success", locale=flask_session["locale"]), "success")
    target = resolve_user_redirect(
        request.args.get("next"),
        request.referrer,
        default_url=url_for("index"),
        unsafe_fallback_url=url_for("index"),
    )
    return redirect(target)


@api_bp.route("/api/validate/input", methods=["POST"])
def api_validate_input():
    """
    Central input validation testing and client pre-flight check endpoint (#276).
    """
    from utils.input_validator import (
        validate_registration_payload,
        validate_job_application_payload,
        validate_interview_answer_payload,
        ValidationError
    )
    payload = request.get_json(silent=True) or request.form
    target_type = payload.get("type", "registration")
    data = payload.get("data") or {}

    try:
        if target_type == "registration":
            validated = validate_registration_payload(data)
        elif target_type == "job_application":
            validated = validate_job_application_payload(data)
        elif target_type == "interview_answer":
            validated = validate_interview_answer_payload(data)
        else:
            return jsonify({"success": False, "error": f"Unknown validation schema type '{target_type}'."}), 400

        return jsonify({"success": True, "validated": validated}), 200
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 422
    except Exception as e:
        logger.error(f"Error in input validation pre-flight: {e}")
        return jsonify({"success": False, "error": "Internal validation error."}), 500


@api_bp.route("/api/translations", methods=["GET"])
@api_bp.route("/api/translations/<locale>", methods=["GET"])
def api_translations(locale=None):
    """Return the translation catalog for the current or requested locale."""
    request_locale = (locale or flask_session.get("locale") or DEFAULT_LOCALE).strip().lower()
    if request_locale not in SUPPORTED_LOCALES:
        request_locale = flask_session.get("locale") or DEFAULT_LOCALE
    if request_locale not in SUPPORTED_LOCALES:
        request_locale = DEFAULT_LOCALE

    flask_session["locale"] = request_locale
    return jsonify({
        "status": "success",
        "locale": request_locale,
        "default_locale": DEFAULT_LOCALE,
        "supported_locales": SUPPORTED_LOCALES,
        "translations": get_all_translations_for_locale(request_locale),
    })


@api_bp.route("/api/migrations/status", methods=["GET"])
def api_migrations_status():
    """Report the authoritative registry against the configured database (#951)."""
    conn = get_db_connection()
    try:
        applied = set(migration_registry.get_applied_migrations(conn.cursor()))
    finally:
        conn.close()

    history = [
        {
            "version": mig.version,
            "description": mig.description,
            "status": "applied" if mig.version in applied else "pending",
        }
        for mig in migration_registry.MIGRATIONS
    ]
    return jsonify({
        "status": "success",
        "source": "db/migrations.py",
        "database_path": str(config.DATABASE_PATH),
        "migration_info": {
            "database_exists": os.path.exists(str(config.DATABASE_PATH)),
            "applied_count": sum(1 for entry in history if entry["status"] == "applied"),
            "pending_count": sum(1 for entry in history if entry["status"] == "pending"),
            "migrations": history,
        },
    })


@api_bp.route("/api/migrations/run", methods=["POST"])
def api_migrations_run():
    """Apply pending migrations from the authoritative registry (#951)."""
    try:
        conn = get_db_connection()
        try:
            already_applied = set(migration_registry.get_applied_migrations(conn.cursor()))
        finally:
            conn.close()

        pending_versions = [
            mig.version
            for mig in migration_registry.MIGRATIONS
            if mig.version not in already_applied
        ]
        applied_now = migration_registry.run_migrations()

        return jsonify({
            "status": "success",
            "message": "Database migrations processed successfully.",
            "source": "db/migrations.py",
            "applied_count": applied_now,
            "applied_versions": pending_versions,
            "total_versions": len(migration_registry.MIGRATIONS),
            "pending_count": 0,
        })
    except Exception as exc:
        logger.exception("Database migration run failed")
        return jsonify({
            "status": "error",
            "message": "Database migration execution failed.",
            "error": str(exc),
        }), 500


@api_bp.route("/api/walkthrough", methods=["GET"])
def api_walkthrough():
    """
    Returns structured walkthrough steps introducing the core application areas (#350).
    Allows first-time and returning users to learn about Resume Analysis, Interview Practice,
    Preparation Plans, and Application Tracking.
    """
    dismissed = bool(flask_session.get("walkthrough_dismissed", False))
    return jsonify({
        "success": True,
        "dismissed": dismissed,
        "recommended_next_step": {
            "feature": "resume_analysis",
            "title": "Start with Resume Analysis",
            "description": "Upload your resume in the Workspace to evaluate your ATS score and skill gaps.",
            "action_url": "/#analysisForm",
            "action_text": "Upload Resume"
        },
        "total_steps": len(WALKTHROUGH_STEPS_CATALOG),
        "steps": WALKTHROUGH_STEPS_CATALOG
    }), 200


@api_bp.route("/api/walkthrough/dismiss", methods=["POST"])
@csrf.exempt
def api_walkthrough_dismiss():
    """Marks the walkthrough as dismissed in the user session (#350)."""
    flask_session["walkthrough_dismissed"] = True
    return jsonify({
        "success": True,
        "dismissed": True,
        "message": "Walkthrough dismissed successfully."
    }), 200


@api_bp.route("/api/walkthrough/reset", methods=["POST"])
@csrf.exempt
def api_walkthrough_reset():
    """Resets the walkthrough dismissal state to re-enable it for the user (#350)."""
    flask_session["walkthrough_dismissed"] = False
    return jsonify({
        "success": True,
        "dismissed": False,
        "message": "Walkthrough reset successfully."
    }), 200


@api_bp.route("/api/grade-converter/convert", methods=["GET", "POST"])
def api_grade_converter():
    """Converts between 10-point CGPA, percentage, and 4.0 GPA with transparent formulas (#1148)."""
    from utils.grade_converter_service import (
        DEFAULT_CGPA_MULTIPLIER,
        GradeConversionError,
        convert_grade,
    )

    if request.method == "GET":
        raw_value = request.args.get("value")
        from_scale = request.args.get("from_scale", "cgpa_10")
        multiplier = request.args.get("multiplier", DEFAULT_CGPA_MULTIPLIER)
    else:
        payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
        if not isinstance(payload, dict):
            payload = {}
        raw_value = payload.get("value")
        from_scale = payload.get("from_scale", "cgpa_10")
        multiplier = payload.get("multiplier", DEFAULT_CGPA_MULTIPLIER)

    try:
        result = convert_grade(raw_value, from_scale=from_scale, multiplier=multiplier)
        return jsonify({"success": True, **result}), 200
    except GradeConversionError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@api_bp.route("/api/openapi.json", methods=["GET"])
def openapi_json():
    """Returns the complete OpenAPI 3.0.3 specification JSON for API endpoints (#410)."""
    from utils.openapi_spec import get_openapi_spec
    return jsonify(get_openapi_spec()), 200


@api_bp.route("/docs", methods=["GET"])
@api_bp.route("/api/docs", methods=["GET"])
def api_docs_ui():
    """Renders interactive Swagger UI for API exploration and testing (#410)."""
    return render_template("swagger_ui.html")


@api_bp.route("/redoc", methods=["GET"])
def api_redoc_ui():
    """Renders Redoc three-column API documentation reference viewer (#410)."""
    return render_template("redoc.html")


@api_bp.route("/api/ai/disclaimer", methods=["GET"])
def api_get_ai_disclaimer():
    """
    Returns standardized AI disclaimer text and HTML banners for
    front-end modules (resume reviews, interview feedback, etc.).
    """
    from utils.ai_disclaimer_service import ai_disclaimer_service

    category = request.args.get("category", "general_ai")
    data = ai_disclaimer_service.get_disclaimer_data(category)
    banner_html = ai_disclaimer_service.render_banner_html(category)
    footnote_html = ai_disclaimer_service.render_footnote_html(category)

    return jsonify({
        "success": True,
        "disclaimer": data,
        "banner_html": banner_html,
        "footnote_html": footnote_html
    }), 200


# =====================================================================
# PUBLIC APPLICATION STATUS & MAINTENANCE ROUTES (#524)
# =====================================================================

@api_bp.route("/system-status", methods=["GET"])
def public_system_status_view():
    """Renders the comprehensive public system health and scheduled maintenance page (#524)."""
    from utils.system_status_service import PublicStatusService
    from flask import render_template

    status_data = PublicStatusService.get_public_system_status()
    return render_template("public_status.html", status_data=status_data)


@api_bp.route("/api/system-status/public", methods=["GET"])
def api_public_system_status_probe():
    """Public JSON status probe for uptime monitors and health checks (#524)."""
    from utils.system_status_service import PublicStatusService

    status_data = PublicStatusService.get_public_system_status()
    http_code = 200 if status_data["overall_status"] in ["operational", "maintenance"] else 503
    return jsonify(status_data), http_code



@api_bp.route("/api/admin/status/incident", methods=["POST"])
def api_admin_log_incident():
    """Logs a maintenance advisory or incident (admin gated) (#524)."""
    from utils.system_status_service import PublicStatusService
    if flask_session.get("user_role") not in ["admin", "coordinator"] and flask_session.get("is_admin") is not True:
        if flask_session.get("user_id") != "admin_user":
            return jsonify({"status": "error", "message": "Admin authorization required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict()
    title = payload.get("title")
    message = payload.get("message")
    if not title or not message:
        return jsonify({"status": "error", "message": "title and message are required"}), 400

    result = PublicStatusService.log_incident(
        title=title,
        subsystem=payload.get("subsystem", "web"),
        severity=payload.get("severity", "maintenance"),
        message=message,
        scheduled_start=payload.get("scheduled_start"),
        scheduled_end=payload.get("scheduled_end")
    )
    return jsonify({"status": "success", "incident": result}), 201


@api_bp.route("/api/admin/status/incident/<int:incident_id>/resolve", methods=["POST"])
def api_admin_resolve_incident(incident_id):
    """Marks an active incident as resolved (#524)."""
    from utils.system_status_service import PublicStatusService
    if flask_session.get("user_role") not in ["admin", "coordinator"] and flask_session.get("is_admin") is not True:
        if flask_session.get("user_id") != "admin_user":
            return jsonify({"status": "error", "message": "Admin authorization required."}), 403

    resolved = PublicStatusService.resolve_incident(incident_id)
    return jsonify({"status": "success", "resolved": resolved}), 200


@api_bp.route("/api/diagnostics/request-size", methods=["GET"], endpoint="api_request_size_diagnostics_legacy")
@api_bp.route("/api/v1/diagnostics/request-size", methods=["GET"], endpoint="api_request_size_diagnostics_v1")
def api_request_size_diagnostics_endpoint():
    """
    Returns real-time request-size diagnostics summary, active limits,
    and recent size failure incidents (#784).
    """
    from utils.request_size_diagnostics import get_size_diagnostics_summary
    limit_param = request.args.get("limit", 50)
    try:
        limit = int(limit_param)
    except (ValueError, TypeError):
        limit = 50
    summary = get_size_diagnostics_summary(limit=limit)
    return jsonify(summary), 200


@api_bp.route("/api/warmup", methods=["GET", "POST"], endpoint="api_warmup_legacy")
@api_bp.route("/api/v1/warmup", methods=["GET", "POST"], endpoint="api_warmup_v1")
def api_warmup_endpoint():
    """
    Lightweight serverless warm-up endpoint (#788).
    Prevents cold starts, tests basic database reachability, and returns
    instance lifecycle and latency metrics.
    """
    from utils.coldstart_monitor import perform_warmup_check
    result = perform_warmup_check()
    return jsonify(result), 200


@api_bp.route("/api/diagnostics/coldstart", methods=["GET"], endpoint="api_coldstart_diagnostics_legacy")
@api_bp.route("/api/v1/diagnostics/coldstart", methods=["GET"], endpoint="api_coldstart_diagnostics_v1")
def api_coldstart_diagnostics_endpoint():
    """
    Returns serverless instance lifecycle metrics and warm-up recommendations (#788).
    """
    from utils.coldstart_monitor import get_coldstart_diagnostics
    diagnostics = get_coldstart_diagnostics()
    return jsonify(diagnostics), 200


@api_bp.route("/api/csp-report", methods=["POST"], endpoint="api_csp_report")
@csrf.exempt
@rate_limit(scope="csp_report", max_requests=30, window_seconds=60, is_api=True)
def api_csp_report_endpoint():
    """
    Receives, size-limits, validates, and stores de-duplicated CSP violation summaries (#928).
    Never stores full URLs with query strings or user identifiers.
    """
    from utils.csp_report_service import (
        CSPReportTooLargeError,
        CSPReportValidationError,
        get_max_report_bytes,
        parse_csp_report_payload,
        record_csp_violations,
    )

    max_bytes = get_max_report_bytes()
    if request.content_length is not None and request.content_length > max_bytes:
        return jsonify({
            "success": False,
            "error": f"CSP violation report payload exceeds maximum allowed size ({max_bytes} bytes).",
        }), 413

    raw_bytes = request.get_data(cache=False, as_text=False)
    try:
        items = parse_csp_report_payload(raw_bytes)
        recorded = record_csp_violations(items)
        return jsonify({
            "success": True,
            "recorded": len(recorded),
            "summaries": recorded,
        }), 202
    except CSPReportTooLargeError as exc:
        return jsonify({"success": False, "error": str(exc)}), 413
    except CSPReportValidationError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except Exception:
        logger.exception("Unexpected error recording CSP violation report")
        return jsonify({"success": False, "error": "Failed to store CSP violation report."}), 500


@api_bp.route("/api/analytics/group-counters", methods=["GET"], endpoint="api_privacy_group_counters")
def api_privacy_group_counters():
    """
    Returns aggregate group/feature counters subject to threshold suppression and
    granularity rounding. Raw exact integers are included only for authorized admins (#2942).
    """
    from routes.admin import _is_admin_request_authorized
    from utils.cohort_analytics import CohortAnalyticsService
    from utils.feature_usage_service import get_privacy_safe_feature_counters
    from utils.privacy_counter_service import (
        format_privacy_counter,
        get_privacy_counter_policy,
    )

    is_admin = _is_admin_request_authorized()
    days = request.args.get("days", 30, type=int)
    department = (request.args.get("department") or "").strip() or None
    raw_year = (request.args.get("graduation_year") or "").strip()
    grad_year = int(raw_year) if raw_year.isdigit() else None

    feature_counters = get_privacy_safe_feature_counters(
        days=days,
        is_admin=is_admin,
    )
    cohort_view = CohortAnalyticsService().get_leaderboard_view(
        department=department if department and department.lower() != "all" else None,
        grad_year=grad_year,
        is_admin=is_admin,
    )
    cohort_counters = cohort_view.get("stats", {}).get("privacy_counters", {})
    if not cohort_counters:
        cohort_counters = {
            "total_students": format_privacy_counter(0, is_admin=is_admin),
            "platinum_count": format_privacy_counter(0, is_admin=is_admin),
        }

    return jsonify({
        "success": True,
        "is_admin": is_admin,
        "policy": get_privacy_counter_policy(),
        "cohort_counters": cohort_counters,
        "feature_counters": feature_counters["features"],
        "total_feature_events": feature_counters["total_events"],
    }), 200
