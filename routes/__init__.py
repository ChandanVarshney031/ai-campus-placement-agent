"""
Routes package initialization & application factory (`create_app`) (#553).
Registers feature Blueprints, attaches security hooks, context processors,
and configures backwards-compatible URL endpoint aliases.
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
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify,
    Response,
    make_response,
    session as flask_session,
    current_app,
)
from werkzeug.exceptions import RequestEntityTooLarge, HTTPException
from utils.csrf import csrf, CSRFError
from utils.input_validator import ValidationError
from utils.api_error_schema import (
    is_json_error_request,
    make_json_error_response,
    normalize_json_error_response,
)
from utils.logger_config import (
    configure_logging,
    set_current_request_id,
)
from utils.migrations import run_database_migrations, get_migration_status
from utils.database import (
    get_active_auth_session,
    get_user_by_id,
    touch_auth_session,
    create_auth_session,
)
from db.migrations import init_db as initialize_database
from utils.deadline_reminders import send_upcoming_deadline_reminders
from utils.i18n import (
    get_translation,
    SUPPORTED_LOCALES,
    DEFAULT_LOCALE,
    LOCALE_NAMES,
)
from utils.response_optimizer import (
    apply_cache_headers,
    compress_response,
    get_static_file_version,
)
from utils.formatters import (
    format_date_ist,
    format_datetime_ist,
    format_time_ist,
    format_inr,
    format_lpa,
    format_crore,
    format_inr_words,
    format_indian_number,
    format_package,
    format_package_range,
    get_display_timezone,
)
from utils.text_sanitizer import (
    render_safe_notes,
    render_safe_markdown,
    sanitize_html,
    sanitize_url,
    is_safe_url,
    break_long_words,
)
from utils.image_optimizer import get_responsive_image_info
from utils.proxy_security import (
    configure_proxy_fix,
    validate_request_host,
)
from utils.safe_return_url import get_safe_redirect_target
from utils.malware_scanner import log_clamav_startup_status
import config

from .common import (
    APPLICATION_STAGES,
    WALKTHROUGH_STEPS_CATALOG,
    get_available_companies,
    _session_client_label,
    _format_session_timestamp,
    _is_student_authorized,
    get_analysis,
)

# Import Blueprints
from .auth import auth_bp
from .resume import resume_bp
from .analysis import analysis_bp
from .interview import interview_bp
from .practice import practice_bp
from .coding_practice import coding_practice_bp
from .tracker import tracker_bp
from .jobs import jobs_bp
from .reports import reports_bp
from .admin import admin_bp
from .api import api_bp
from .email_preview import email_preview_bp
from .portfolio import portfolio_bp
from .contributors import contributors_bp
from .pwa import PWA_ENDPOINTS, pwa_bp
from blueprints.situational_judgement import situational_judgement_bp
from blueprints.skill_confidence import skill_confidence_bp

logger = logging.getLogger(__name__)


def create_app(config_override=None) -> Flask:
    """
    Application factory pattern initializing the Flask app, extensions,
    and registering all feature Blueprints (#553, #2081).
    """
    root_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    app = Flask("app", root_path=root_path)

    configure_logging(app=app)
    app.secret_key = config.FLASK_SECRET_KEY
    app.config["DATABASE_PATH"] = getattr(config, "DATABASE_PATH", "placement_agent.db")
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
    app.config["DEBUG"] = getattr(config, "DEBUG", False)

    # Session Cookie Hardening & Environment Configuration (#300)
    app.config["SESSION_COOKIE_HTTPONLY"] = getattr(config, "SESSION_COOKIE_HTTPONLY", True)
    app.config["SESSION_COOKIE_SAMESITE"] = getattr(config, "SESSION_COOKIE_SAMESITE", "Lax")
    app.config["SESSION_COOKIE_SECURE"] = getattr(config, "SESSION_COOKIE_SECURE", False)
    app.config["WTF_CSRF_ENABLED"] = getattr(config, "WTF_CSRF_ENABLED", True)
    app.config["WTF_CSRF_CHECK_DEFAULT"] = getattr(config, "WTF_CSRF_CHECK_DEFAULT", True)
    app.config["WTF_CSRF_TIME_LIMIT"] = getattr(config, "WTF_CSRF_TIME_LIMIT", 3600)
    app.config["WTF_CSRF_HEADERS"] = ["X-CSRFToken", "X-CSRF-Token"]

    app.config["SESSION_TIMEOUT_SECONDS"] = getattr(config, "SESSION_TIMEOUT_SECONDS", 1800)
    app.config["SESSION_WARNING_SECONDS"] = getattr(config, "SESSION_WARNING_SECONDS", 120)
    app.config["SESSION_KEEPALIVE_INTERVAL_SECONDS"] = getattr(config, "SESSION_KEEPALIVE_INTERVAL_SECONDS", 60)
    app.config["SESSION_DRAFT_AUTOSAVE_MS"] = getattr(config, "SESSION_DRAFT_AUTOSAVE_MS", 400)
    app.config["DISPLAY_TIMEZONE"] = getattr(config, "DISPLAY_TIMEZONE", "Asia/Kolkata")
    app.config["TIMEZONE"] = getattr(config, "TIMEZONE", "Asia/Kolkata")

    # Register shared Indian localization and formatting filters (#650)
    app.jinja_env.filters["format_date_ist"] = format_date_ist
    app.jinja_env.filters["format_datetime_ist"] = format_datetime_ist
    app.jinja_env.filters["format_time_ist"] = format_time_ist
    app.jinja_env.filters["format_inr"] = format_inr
    app.jinja_env.filters["format_lpa"] = format_lpa
    app.jinja_env.filters["format_crore"] = format_crore
    app.jinja_env.filters["format_inr_words"] = format_inr_words
    app.jinja_env.filters["format_indian_number"] = format_indian_number
    app.jinja_env.filters["format_package"] = format_package
    app.jinja_env.filters["format_package_range"] = format_package_range

    # Register safe long-text, HTML allowlist, Markdown, and URL sanitization filters (#2077)
    app.jinja_env.filters["safe_notes"] = render_safe_notes
    app.jinja_env.filters["safe_text"] = render_safe_notes
    app.jinja_env.filters["sanitize_html"] = sanitize_html
    app.jinja_env.filters["safe_markdown"] = render_safe_markdown
    app.jinja_env.filters["render_safe_markdown"] = render_safe_markdown
    app.jinja_env.filters["safe_url"] = sanitize_url
    app.jinja_env.filters["is_safe_url"] = is_safe_url
    app.jinja_env.filters["safe_redirect_target"] = get_safe_redirect_target
    app.jinja_env.filters["safe_break"] = break_long_words

    from utils.submission_guard import generate_submission_token
    app.jinja_env.globals["submission_token"] = generate_submission_token
    app.jinja_env.globals["responsive_image_info"] = get_responsive_image_info

    app.config["ALLOWED_EMAIL_DOMAINS"] = getattr(config, "ALLOWED_EMAIL_DOMAINS", "")
    app.config["ALLOWED_HOSTS"] = getattr(config, "ALLOWED_HOSTS", "")
    app.config["CORS_ALLOWED_ORIGINS"] = getattr(config, "CORS_ALLOWED_ORIGINS", "")

    # CAPTCHA Protection Settings (#653)
    app.config["CAPTCHA_PROVIDER"] = getattr(config, "CAPTCHA_PROVIDER", "")
    app.config["CAPTCHA_SITE_KEY"] = getattr(config, "CAPTCHA_SITE_KEY", "")
    app.config["CAPTCHA_SECRET_KEY"] = getattr(config, "CAPTCHA_SECRET_KEY", "")
    app.config["CAPTCHA_FAIL_OPEN"] = getattr(config, "CAPTCHA_FAIL_OPEN", False)
    app.config["CAPTCHA_VERIFY_TIMEOUT"] = getattr(config, "CAPTCHA_VERIFY_TIMEOUT", 5.0)
    app.config["CAPTCHA_ALWAYS_ENFORCE"] = getattr(config, "CAPTCHA_ALWAYS_ENFORCE", True)
    app.config["CAPTCHA_REQUIRE_AFTER_FAILURES"] = getattr(config, "CAPTCHA_REQUIRE_AFTER_FAILURES", 0)
    app.config["INACTIVE_ACCOUNT_DAYS"] = getattr(config, "INACTIVE_ACCOUNT_DAYS", 0)
    app.config["BASE_URL"] = getattr(config, "BASE_URL", "http://localhost:5000")
    default_security_contact = "https://github.com/deepikagandla74/ai-campus-placement-agent/security/advisories/new"
    security_contact = getattr(config, "SECURITY_TXT_CONTACT", "") or default_security_contact
    if "security@aicampus.edu" in str(security_contact).lower():
        app.logger.warning(
            "Placeholder SECURITY_TXT_CONTACT (%s) is active. Configure a monitored disclosure contact.",
            security_contact,
        )
    app.config["SECURITY_TXT_CONTACT"] = security_contact
    app.config["SECURITY_TXT_EXPIRES"] = getattr(config, "SECURITY_TXT_EXPIRES", "2027-12-31T23:59:59Z")
    app.config["SECURITY_TXT_LANGUAGES"] = getattr(config, "SECURITY_TXT_LANGUAGES", "en")
    app.config["SECURITY_TXT_POLICY_URL"] = getattr(config, "SECURITY_TXT_POLICY_URL", "")
    app.config["SECURITY_TXT_CANONICAL_URL"] = getattr(config, "SECURITY_TXT_CANONICAL_URL", "")
    app.config["SECURITY_TXT_ACKNOWLEDGMENTS_URL"] = getattr(config, "SECURITY_TXT_ACKNOWLEDGMENTS_URL", "")
    app.config["SECURITY_TXT_ENCRYPTION_KEY_URL"] = getattr(config, "SECURITY_TXT_ENCRYPTION_KEY_URL", "")

    if config_override is not None:
        if isinstance(config_override, Mapping):
            app.config.update(config_override)
        else:
            app.config.from_object(config_override)
        if app.config.get("SECRET_KEY"):
            app.secret_key = app.config["SECRET_KEY"]

    is_prod_mode = (
        getattr(config, "IS_VERCEL", False)
        or os.getenv("FLASK_ENV", "").strip().lower() == "production"
        or os.getenv("APP_ENV", "").strip().lower() == "production"
    )
    if hasattr(config, "validate_secret_key") and not app.config.get("TESTING"):
        config.validate_secret_key(app.secret_key, is_production=is_prod_mode, target_logger=app.logger)

    # Log optional ClamAV upload-scanning status / configuration hint (#1812)
    log_clamav_startup_status(app, cfg=app.config)

    # Apply explicit ProxyFix middleware only when trusted proxy hops are configured (#1142)
    configure_proxy_fix(app)

    # Derived from the final SESSION_TIMEOUT_SECONDS, so an override cannot be
    # stranded behind a lifetime computed earlier in this function (#949).
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(
        seconds=app.config["SESSION_TIMEOUT_SECONDS"]
    )

    db_target = app.config.get("DATABASE_PATH", config.DATABASE_PATH)
    migrations_dir = app.config.get("MIGRATIONS_DIR")
    try:
        initialize_database(db_target)
        if migrations_dir:
            from utils.migrations import run_database_migrations
            run_database_migrations(db_path=str(db_target), migrations_directory=str(migrations_dir))
    except Exception as exc:
        startup_err = (
            f"Startup aborted: database migration failed and was rolled back: {exc}"
        )
        logger.critical(startup_err)
        raise RuntimeError(startup_err) from exc

    # Optional startup SQLite schema drift check (#3412)
    if app.config.get("ENABLE_SCHEMA_DRIFT_CHECK", getattr(config, "ENABLE_SCHEMA_DRIFT_CHECK", False)):
        from utils.schema_drift import run_startup_schema_drift_check

        app.config["SCHEMA_DRIFT_STARTUP_CHECK"] = run_startup_schema_drift_check(
            db_target,
            migrations_dir=migrations_dir,
            target_logger=app.logger,
        )

    # Log effective feature flag states at startup (#1808)
    try:
        from utils.feature_flags import log_feature_flags_startup_status
        log_feature_flags_startup_status()
    except Exception as ff_err:
        logger.warning(f"Could not log feature flags at startup: {ff_err}")

    # Validate & warm static JSON data caches at startup (#2000)
    try:
        from utils.dataset_cache_manager import validate_json_data_files

        data_dir_target = app.config.get("DATA_DIR") or (Path(root_path) / "data")
        data_check = validate_json_data_files(data_dir=data_dir_target, raise_on_error=False)
        app.config["DATA_FILES_STARTUP_CHECK"] = data_check
        if not data_check.get("valid", True):
            for bad_entry in data_check.get("invalid_files", []):
                app.logger.error(
                    "Invalid JSON data file detected at startup: %s (%s)",
                    bad_entry.get("file_name"),
                    bad_entry.get("error"),
                )
    except Exception as data_err:
        logger.error("Failed startup JSON data validation: %s", data_err)

    # Initialize performance monitoring & latency breakdown service (#task-performance-monitoring)
    try:
        from utils.performance_monitor import init_performance_table, init_performance_monitoring
        init_performance_table()
        init_performance_monitoring(app)
    except Exception as e:
        logger.error(f"Error initializing performance monitoring: {e}")

    # Initialize CSRF protection extension (#300)
    csrf.init_app(app)

    @app.teardown_appcontext
    def release_request_db_connections(exception=None):
        """Reliably closes any request-scoped DB connection without masking original errors."""
        from flask import g
        for attr in ("db_conn", "db", "_db_conn"):
            conn = g.pop(attr, None)
            if conn is not None:
                try:
                    if exception is not None and hasattr(conn, "rollback"):
                        conn.rollback()
                except Exception as rb_err:
                    logger.warning(f"Error rolling back g.{attr} on teardown: {rb_err}")
                try:
                    if hasattr(conn, "close"):
                        conn.close()
                except Exception as close_err:
                    logger.warning(f"Error closing g.{attr} on teardown: {close_err}")

    # Attach app-level hooks and error handlers
    @app.before_request
    def validate_host_header():
        allowed, reason = validate_request_host(request)
        if not allowed:
            logger.warning("Rejected request due to host validation: %s", reason)
            if is_json_error_request(request):
                from flask import g
                return make_json_error_response(
                    code="invalid_host",
                    message="Invalid or disallowed Host header.",
                    status_code=400,
                    error_label="invalid_host",
                    request_id=getattr(g, "request_id", None),
                )
            return make_response("Invalid or disallowed Host header.", 400)
        return None

    @app.before_request
    def handle_api_cors_preflight():
        """Handle CORS preflight OPTIONS requests for /api/* before login checks (#1947)."""
        if request.method != "OPTIONS":
            return None
        from utils.cors_service import is_api_route, is_origin_allowed

        if not is_api_route(request.path):
            return None

        origin = request.headers.get("Origin")
        if origin:
            allowed_origins = current_app.config.get(
                "CORS_ALLOWED_ORIGINS",
                getattr(config, "CORS_ALLOWED_ORIGINS", ""),
            )
            matched = is_origin_allowed(
                origin,
                allowed_origins=allowed_origins,
                request_scheme=request.scheme,
                request_host=request.host,
            )
            if not matched:
                return make_response("", 403)
        return make_response("", 204)

    @app.before_request
    def enforce_admin_support_read_only():
        """Block all write actions while an admin read-only support view session is active (#2381)."""
        from utils.admin_support_view_service import is_write_request_blocked

        if is_write_request_blocked(request.method, request.path, flask_session):
            msg = "Write action blocked: Read-Only Support View mode is active. End the support session before making changes."
            if is_json_error_request(request):
                from flask import g
                return make_json_error_response(
                    code="read_only_support_view",
                    message=msg,
                    status_code=403,
                    error_label="read_only_support_view",
                    request_id=getattr(g, "request_id", None),
                )
            return make_response(msg, 403)
        return None

    @app.before_request
    def require_login():
        endpoint_name = (request.endpoint or "").split(".")[-1]
        # PWA files are public and must never redirect, whatever state the session is in (#931).
        if endpoint_name in PWA_ENDPOINTS:
            return None
        if flask_session.get("admin_support_view"):
            return None
        now = time.time()
        timeout_seconds = current_app.config.get("SESSION_TIMEOUT_SECONDS", getattr(config, "SESSION_TIMEOUT_SECONDS", 1800))

        if current_app.config.get("TESTING") and not current_app.config.get("ENFORCE_LOGIN_IN_TESTS") and not flask_session.get("auth_session_id"):
            aid = None
            if request.view_args:
                aid = request.view_args.get("analysis_id") or request.view_args.get("id_a") or request.view_args.get("id")
            if aid:
                rec = get_analysis(aid)
                if rec and rec.get("student_id"):
                    flask_session["user_id"] = rec["student_id"]
                    flask_session["user_name"] = rec["student_id"]
                    if "last_activity" not in flask_session:
                        flask_session["last_activity"] = now
                    return None
            if request.view_args and "student_id" in request.view_args:
                flask_session["user_id"] = request.view_args["student_id"]
                flask_session["user_name"] = request.view_args["student_id"]
                if "last_activity" not in flask_session:
                    flask_session["last_activity"] = now
                return None
            student_param = request.args.get("student_id")
            if (
                student_param
                and endpoint_name not in {
                    "api_account_export_manifest",
                    "api_student_data_export_manifest",
                    "api_student_data_export_download",
                }
                and (
                    "user_id" not in flask_session
                    or flask_session.get("user_id") in (None, "", "default_student")
                )
            ):
                flask_session["user_id"] = student_param
                flask_session["user_name"] = student_param
                if "last_activity" not in flask_session:
                    flask_session["last_activity"] = now
                return None
            if "user_id" not in flask_session:
                flask_session["user_id"] = "default_student"
                flask_session["user_name"] = "Default Student"
            if "last_activity" not in flask_session:
                flask_session["last_activity"] = now
            return None

        public_endpoints = {
            "index",
            "login",
            "register",
            "verify_email",
            "verify_email_change_token",
            "cancel_email_change_by_token",
            "resend_verification",
            "forgot_password",
            "reset_password",
            "dev_email_preview_view",
            "privacy_policy",
            "terms_of_service",
            "limitations_page",
            "limitations",
            "security_txt",
            "security_policy",
            "accept_updated_terms",
            "contributors_page",
            "companies_search_view",
            "robots_txt",
            "sitemap_xml",
            "favicon",
            "healthz",
            "health",
            "api_health",
            "static",
            "system_status_page",
            "status",
            "api_system_status",
            "api_docs_ui",
            "api_redoc_ui",
            "api_openapi_spec",
            "gemini_api_usage_dashboard",
            "api_gemini_usage_summary",
            "api_session_status",
            "api_session_keep_alive",
            "api_session_logout",
            "logout",
            "api_walkthrough",
            "api_walkthrough_dismiss",
            "api_walkthrough_reset",
            "api_grade_converter",
            "admin_moderation_queue_endpoint",
            "admin_moderate_experience_action_endpoint",
            "admin_experience_moderation_logs_endpoint",
            "demo_mode_view",
            "demo_mode_exit",
            "api_demo_sample_resume",
            "api_demo_sample_job_description",
            "download_company_cheat_sheet",
            "aptitude_view",
            "api_aptitude_start",
            "api_aptitude_submit",
            "api_aptitude_history",
            "api_aptitude_weak_topics",
            "adaptive_aptitude_page",
            "api_start_adaptive_aptitude",
            "api_submit_adaptive_answer",
            "api_get_adaptive_session",
            "verify_two_factor",
            "view_shared_report",
            "view_public_portfolio",
            "report_public_portfolio",
            "resume_templates_gallery",
            "resume_templates_gallery_by_uuid",
            "api_resume_preview",
            "resume_template_download",
            "resume_template_download_by_uuid",
            "session_resume_compare_view",
            "session_resume_compare_reset",
            "api_session_resume_compare",
            "api_session_resume_compare_reset",
            "api_get_role_templates",
            "api_get_role_template_by_id",
            "api_get_retry_records",
            "api_create_retry_record",
            "api_get_retry_record_item",
            "api_replay_retry_record",
            "api_cancel_retry_record",
            "api_warmup_legacy",
            "api_warmup_v1",
            "api_data_ml_interview_questions",
            "api_coldstart_diagnostics_legacy",
            "api_coldstart_diagnostics_v1",
            "api_csp_report",
            "pronunciation_practice_page",
            "api_get_pronunciation_practice",
            "api_add_custom_pronunciation_term",
            "api_delete_custom_pronunciation_term",
            "calm_reset_view",
            "answer_shortener_page",
            "api_shorten_portal_answer",
            "tools_directory_page",
            "api_tools_directory",
        }

        user_id = flask_session.get("user_id")

        # Validate the server-side registry before allowing a signed cookie to access the account.
        if user_id and endpoint_name not in ("logout", "api_session_logout"):
            # Check if user account is deactivated (#853)
            user_record = get_user_by_id(user_id)
            if user_record and user_record.get("is_active") is not None and not bool(user_record.get("is_active", 1)):
                logger.info("Rejected request for deactivated user_id=%s", user_id)
                flask_session.clear()
                if is_json_error_request(request):
                    from flask import g
                    resp = make_json_error_response(
                        code="account_deactivated",
                        message="Your account has been deactivated. Please contact an administrator.",
                        status_code=403,
                        error_label="account_deactivated",
                        request_id=getattr(g, "request_id", None),
                        extra={"status": "error"},
                    )
                    resp.delete_cookie(current_app.config.get("SESSION_COOKIE_NAME", "session"))
                    return resp
                flash("Your account has been deactivated. Please contact an administrator for assistance.", "error")
                resp = make_response(redirect(url_for("login")))
                resp.delete_cookie(current_app.config.get("SESSION_COOKIE_NAME", "session"))
                return resp

            auth_session_id = flask_session.get("auth_session_id")
            auth_session_token = flask_session.get("auth_session_token")
            if auth_session_id and auth_session_token:
                active_auth_session = get_active_auth_session(auth_session_id, auth_session_token, user_id)
                if not active_auth_session:
                    logger.info("Rejected revoked or invalid authenticated session for user_id=%s", user_id)
                    flask_session.clear()
                    if is_json_error_request(request):
                        from flask import g
                        resp = make_json_error_response(
                            code="session_revoked",
                            message="This session is no longer active. Please sign in again.",
                            status_code=401,
                            error_label="session_revoked",
                            request_id=getattr(g, "request_id", None),
                            extra={"status": "error"},
                        )
                        resp.delete_cookie(current_app.config.get("SESSION_COOKIE_NAME", "session"))
                        return resp
                    flash("This session is no longer active. Please sign in again.", "warning")
                    resp = make_response(redirect(url_for("login")))
                    resp.delete_cookie(current_app.config.get("SESSION_COOKIE_NAME", "session"))
                    return resp
                if endpoint_name not in ("api_session_status", "static"):
                    touch_auth_session(auth_session_id, user_id)
            elif not current_app.config.get("TESTING") or current_app.config.get("ENFORCE_LOGIN_IN_TESTS"):
                new_auth_session = create_auth_session(user_id, _session_client_label())
                flask_session["auth_session_id"] = new_auth_session["id"]
                flask_session["auth_session_token"] = new_auth_session["token"]

        # Inactivity check for authenticated sessions
        if user_id:
            last_activity = flask_session.get("last_activity")
            if last_activity is None:
                # Gracefully initialize for existing active session
                flask_session["last_activity"] = now
                last_activity = now

            try:
                last_act_float = float(last_activity)
            except (ValueError, TypeError):
                last_act_float = now
                flask_session["last_activity"] = now

            if (now - last_act_float) > timeout_seconds:
                logger.info(
                    "Session expired due to inactivity for user_id=%s (inactive %.1fs > %ss)",
                    user_id,
                    now - last_act_float,
                    timeout_seconds,
                )
                flask_session.clear()

                if is_json_error_request(request):
                    from flask import g
                    resp = make_json_error_response(
                        code="session_expired",
                        message="Your session has expired due to inactivity. Please log in again.",
                        status_code=401,
                        error_label="session_expired",
                        request_id=getattr(g, "request_id", None),
                        extra={"status": "error"},
                    )
                    resp.delete_cookie(current_app.config.get("SESSION_COOKIE_NAME", "session"))
                    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
                    resp.headers["Pragma"] = "no-cache"
                    return resp

                if request.endpoint not in public_endpoints and endpoint_name not in public_endpoints:
                    flash("Your session has expired due to inactivity. Please log in again.", "warning")
                    raw_next = (request.full_path.rstrip("?") if request.method == "GET" and not request.path.startswith("/static") else None)
                    next_url = get_safe_redirect_target(raw_next, fallback_url="") or None
                    login_url = url_for("login", next=next_url) if next_url and next_url not in ("/", "/?") else url_for("login")
                    resp = make_response(redirect(login_url))
                    resp.delete_cookie(current_app.config.get("SESSION_COOKIE_NAME", "session"))
                    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
                    resp.headers["Pragma"] = "no-cache"
                    return resp
            else:
                # Active session: update activity timestamp for non-polling requests
                if endpoint_name not in ("api_session_status", "static"):
                    flask_session["last_activity"] = now

        if (
            (request.endpoint in public_endpoints or endpoint_name in public_endpoints)
            or (request.view_args and request.view_args.get("analysis_id") in ("demo-sample-analysis", "demo_sample_analysis", "demo"))
            or flask_session.get("is_demo_mode")
            or flask_session.get("user_id") == "demo_visitor"
        ):
            return None

        if not flask_session.get("user_id"):
            if current_app.config.get("TESTING") and not current_app.config.get("ENFORCE_LOGIN_IN_TESTS"):
                flask_session["user_id"] = "default_student"
                flask_session["last_activity"] = now
                return None

            if is_json_error_request(request):
                from flask import g
                return make_json_error_response(
                    code="unauthorized",
                    message="Authentication required.",
                    status_code=401,
                    error_label="unauthorized",
                    request_id=getattr(g, "request_id", None),
                    extra={"status": "error"},
                )

            raw_next = (request.full_path.rstrip("?") if request.method == "GET" and not request.path.startswith("/static") else None)
            next_url = get_safe_redirect_target(raw_next, fallback_url="") or None
            login_url = url_for("login", next=next_url) if next_url and next_url not in ("/", "/?") else url_for("login")
            return redirect(login_url)

    @app.before_request
    def enforce_alumni_read_only():
        """Block mutating requests from graduated alumni accounts marked read-only (#1139)."""
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            return None
        endpoint_name = (request.endpoint or "").split(".")[-1]
        if endpoint_name in ("logout", "api_session_logout", "api_session_keep_alive", "login"):
            return None
        if endpoint_name.startswith(("admin_", "api_admin_")):
            return None

        active_user_id = flask_session.get("user_id")
        if not active_user_id:
            return None

        from utils.season_rollover_service import is_user_read_only

        if is_user_read_only(active_user_id, db_path=current_app.config.get("DATABASE_PATH")):
            msg = "This alumni account is read-only following batch rollover. Historical records remain viewable and exportable."
            if is_json_error_request(request):
                from flask import g
                return make_json_error_response(
                    code="alumni_read_only",
                    message=msg,
                    status_code=403,
                    error_label="alumni_read_only",
                    request_id=getattr(g, "request_id", None),
                    extra={"status": "error"},
                )
            flash(msg, "warning")
            return make_response(msg, 403)
        return None

    @app.before_request
    def enforce_alumni_read_only():
        """Blocks mutating actions for graduated alumni accounts marked read-only (#1139)."""
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        endpoint_name = (request.endpoint or "").split(".")[-1]
        if endpoint_name in ("logout", "api_session_logout", "api_session_keep_alive", "login"):
            return None
        if endpoint_name.startswith(("admin_", "api_admin_")):
            return None
        uid = flask_session.get("user_id")
        if not uid or uid in ("default_student", "demo_visitor"):
            return None
        from utils.season_rollover_service import is_user_read_only

        db_path = current_app.config.get("DATABASE_PATH")
        if not is_user_read_only(uid, db_path=db_path):
            return None

        msg = "Graduated alumni accounts are read-only. You can still view and export historical records."
        if is_json_error_request(request):
            from flask import g
            return make_json_error_response(
                code="alumni_read_only",
                message=msg,
                status_code=403,
                error_label="alumni_read_only",
                request_id=getattr(g, "request_id", None),
                extra={"status": "error"},
            )
        flash(msg, "warning")
        return redirect(get_safe_redirect_target(request.referrer, fallback_url="/"))


    @app.context_processor
    def inject_i18n():
        """
        Injects internationalization helpers and active locale into all Jinja templates (#214).
        """
        current_locale = flask_session.get("locale") or DEFAULT_LOCALE
        return {
            "current_locale": current_locale,
            "supported_locales": SUPPORTED_LOCALES,
            "locale_names": LOCALE_NAMES,
            "_t": lambda key, default=None, **kwargs: get_translation(key, locale=current_locale, default=default, **kwargs)
        }


    @app.context_processor
    def inject_rate_limit():
        """
        Injects rate limit inspection helper into Jinja templates (#652).
        """
        from utils.rate_limiter import get_rate_limit_status
        return {
            "rate_limit_status": get_rate_limit_status,
        }

    @app.context_processor
    def inject_ai_advisory_context():
        """Inject AI limitations advisory notice and pre-filled GitHub issue helper (#2316)."""
        from utils.ai_disclaimer_service import (
            LIMITATIONS_SHORT_NOTICE,
            build_report_problem_issue_url,
        )

        return {
            "ai_advisory_short_notice": LIMITATIONS_SHORT_NOTICE,
            "build_report_problem_url": build_report_problem_issue_url,
        }


    @app.context_processor
    def inject_session_config():
        """
        Injects session expiration and timeout settings into all Jinja templates.
        """
        from utils.session_timeout_service import get_session_timing_config

        timing = get_session_timing_config(current_app.config)
        try:
            from utils.glossary_quiz_engine import get_glossary_tooltip_entries
            glossary_tooltip_terms = get_glossary_tooltip_entries()
        except Exception:
            glossary_tooltip_terms = []
        return {
            "session_timeout_seconds": timing["timeout_seconds"],
            "session_warning_seconds": timing["warning_seconds"],
            "session_keepalive_interval_seconds": timing["keepalive_interval_seconds"],
            "session_draft_autosave_ms": timing["draft_autosave_ms"],
            "is_authenticated": bool(flask_session.get("user_id")),
            "glossary_tooltip_terms": glossary_tooltip_terms,
        }


    @app.context_processor
    def inject_simple_english_setting():
        """
        Injects the active Simple English feedback preference into templates (#1955).
        """
        try:
            from utils.simple_english_settings import get_simple_english_preference
            student_id = flask_session.get("user_id") or flask_session.get("student_id")
            enabled = get_simple_english_preference(
                student_id=student_id,
                session_store=flask_session,
            )
        except Exception:
            enabled = False
        return {"simple_english_enabled": enabled}


    @app.context_processor
    def inject_table_density_setting():
        """
        Injects per-student table density preference ('comfortable' or 'compact') (#2446).
        """
        student_id = None
        try:
            from utils.ui_density_service import (
                DEFAULT_TABLE_DENSITY,
                get_table_density_preference,
            )
            student_id = flask_session.get("user_id") or flask_session.get("student_id")
            density = get_table_density_preference(
                student_id=student_id,
                session_store=flask_session,
                db_path=current_app.config.get("DATABASE_PATH"),
            )
        except Exception:
            density = "comfortable"
        clean_student = str(student_id or "guest").strip() or "guest"
        return {
            "table_density": density,
            "table_density_student_key": clean_student,
        }


    @app.context_processor
    def inject_captcha_config():
        """
        Injects CAPTCHA configuration flags and evaluation helper into all templates (#653).
        """
        from utils.captcha import (
            is_captcha_enabled,
            get_captcha_provider,
            get_captcha_site_key,
            should_require_captcha,
        )
        return {
            "captcha_enabled": is_captcha_enabled(),
            "captcha_provider": get_captcha_provider(),
            "captcha_site_key": get_captcha_site_key(),
            "should_require_captcha": lambda form_type="login", identifier=None: should_require_captcha(
                ip=request.remote_addr if request else None,
                identifier=identifier,
                form_type=form_type,
            ),
        }

    @app.context_processor
    def inject_persistence_notice():
        """
        Exposes persistence status & ephemeral preview warning when running on
        serverless hosts without an external persistent database (#2078).
        """
        try:
            from utils.persistent_db import get_persistence_status

            status = get_persistence_status()
        except Exception:
            status = {
                "is_serverless": getattr(config, "IS_SERVERLESS", False),
                "is_persistent": False,
                "storage_mode": "local_sqlite",
                "ephemeral_notice": None,
                "warning": None,
            }
        return {
            "persistence_status": status,
            "persistence_notice": status.get("ephemeral_notice"),
        }

    @app.before_request
    def enforce_inactivity_privacy_cleanup():
        """Clear session resume data automatically after inactivity timeout (#1386)."""
        if request.path.startswith("/static") or request.path in ("/api/session/extend", "/api/session/clear-now"):
            return None
        from utils.session_privacy_cleaner import check_and_enforce_inactivity
        timeout_sec = current_app.config.get("SESSION_TIMEOUT_SECONDS", getattr(config, "SESSION_TIMEOUT_SECONDS", 1800))
        warning_sec = current_app.config.get("SESSION_WARNING_SECONDS", getattr(config, "SESSION_WARNING_SECONDS", 120))
        check_and_enforce_inactivity(
            flask_session,
            timeout_seconds=timeout_sec,
            warning_seconds=warning_sec,
        )

    @app.context_processor
    def inject_feature_flags():
        """
        Injects feature flag evaluation helpers into all Jinja templates (#854).
        Enables `is_enabled(flag_key, user)` in templates.
        """
        from utils.feature_flags import is_feature_enabled
        def _check_flag(flag: str, user=None, default=None):
            # If user is not provided, automatically fallback to current session user
            if user is None:
                user = flask_session.get("user_id")
            return is_feature_enabled(flag, user=user, default=default)

        return {
            "is_enabled": _check_flag,
            "is_feature_enabled": _check_flag,
        }

    @app.context_processor
    def inject_announcements():
        """
        Injects active announcements into all Jinja templates (#924).
        """
        try:
            from utils.announcement_service import get_active_announcements_for_request
            announcements = get_active_announcements_for_request()
        except Exception:
            announcements = []
        return {
            "active_announcements": announcements,
        }

    @app.context_processor
    def inject_branding():
        """
        Injects white-label college branding configuration and running SemVer version (#991, #2228).
        """
        from utils.branding_service import get_branding_config
        from utils.version import get_app_version

        return {
            "branding": get_branding_config(),
            "app_version": get_app_version(),
        }

    @app.context_processor
    def inject_seo_context():
        """
        Injects request-aware SEO, Open Graph, Twitter Card, and robots metadata (#1240).
        """
        from utils.branding_service import get_branding_config
        from utils.seo_service import build_seo_metadata, normalize_base_url

        branding_cfg = get_branding_config()
        product_name = (
            branding_cfg.get("product_name")
            if isinstance(branding_cfg, dict)
            else None
        )
        req_path = request.path if request else "/"
        base_url = (
            normalize_base_url(request.host_url)
            if request and request.host_url
            else normalize_base_url(
                current_app.config.get("APP_BASE_URL")
                or current_app.config.get("BASE_URL")
            )
        )
        seo_defaults = build_seo_metadata(
            path=req_path,
            base_url=base_url,
            product_name=product_name,
        )
        return {
            "seo": seo_defaults,
            "seo_base_url": base_url,
        }

    @app.context_processor
    def inject_whats_new():
        """
        Injects newest-first 'What's new' changelog entries and unseen badge state (#1150).
        """
        try:
            from utils.changelog_service import get_whats_new_state

            state = get_whats_new_state(
                user_id=flask_session.get("user_id"),
                session=flask_session,
            )
        except Exception:
            state = {
                "entries": [],
                "latest_entry_id": None,
                "last_seen_entry_id": None,
                "unseen_count": 0,
                "has_unseen": False,
            }
        return {"whats_new": state}

    @app.context_processor
    def inject_admin_support_view():
        """Expose active read-only admin support session metadata to all templates (#2381)."""
        from utils.admin_support_view_service import get_active_support_view

        return {"admin_support_view": get_active_support_view(flask_session)}

    @app.url_defaults
    def add_static_version(endpoint, values):
        """Append deterministic content hash query string (?v=...) to static asset URLs (#857)."""
        if (endpoint == "static" or endpoint.endswith(".static")) and "filename" in values:
            if "v" not in values:
                version = get_static_file_version(values["filename"], app.static_folder)
                if version:
                    values["v"] = version


    @app.before_request
    def enforce_inactivity_privacy_cleanup():
        """Clear session resume data automatically after inactivity timeout (#1386)."""
        if request.path.startswith("/static") or request.path in ("/api/session/extend", "/api/session/clear-now"):
            return None
        from utils.session_privacy_cleaner import check_and_enforce_inactivity
        timeout_sec = current_app.config.get("SESSION_TIMEOUT_SECONDS", getattr(config, "SESSION_TIMEOUT_SECONDS", 1800))
        warning_sec = current_app.config.get("SESSION_WARNING_SECONDS", getattr(config, "SESSION_WARNING_SECONDS", 120))
        check_and_enforce_inactivity(
            flask_session,
            timeout_seconds=timeout_sec,
            warning_seconds=warning_sec,
        )

    @app.before_request
    def assign_request_id():
        """Assign X-Request-ID and per-request CSP nonce for tracing and script policy (#301, #1501, #3409)."""
        import re
        from flask import g
        from utils.csp_nonce import generate_csp_nonce
        from utils.logger import bind_log_context

        raw_req_id = request.headers.get("X-Request-ID") or ""
        req_id = re.sub(r"[\r\n]+", "", raw_req_id).strip()[:128]
        if not req_id:
            req_id = str(uuid.uuid4())
        g.request_id = req_id
        g.csp_nonce = generate_csp_nonce()
        set_current_request_id(req_id)
        sess_id = flask_session.get("user_id") or flask_session.get("_id") or "-"
        bind_log_context(request_id=req_id, session_id=str(sess_id))

    @app.context_processor
    def inject_csp_nonce():
        """Expose per-request CSP nonce helper to all Jinja templates (#3409)."""
        from utils.csp_nonce import get_csp_nonce

        return {"csp_nonce": get_csp_nonce}


    @app.before_request
    def check_request_size_limits():
        """
        Enforces size limits on JSON request bodies, text parameters, and uploaded files (#784).
        Returns field-specific error details, max allowed size, and logs with request ID.
        """
        # Validate size on API endpoints or endpoints receiving JSON/payload
        if request.path.startswith("/api/") or request.is_json:
            from utils.request_size_diagnostics import validate_request_size, build_size_error_response
            error_info = validate_request_size(request)
            if error_info:
                resp, code = build_size_error_response(error_info, request, status_code=413)
                return resp, code


    @app.after_request
    def inject_correlation_headers(response):
        """Echo the X-Request-ID correlation header in every response for client observability."""
        from flask import g
        from utils.seo_service import NOINDEX_ROBOTS_CONTENT, is_private_path

        req_id = getattr(g, "request_id", None)
        if req_id:
            response.headers["X-Request-ID"] = req_id
        if request and is_private_path(request.path) and "X-Robots-Tag" not in response.headers:
            response.headers["X-Robots-Tag"] = NOINDEX_ROBOTS_CONTENT
        return response


    @app.errorhandler(ValidationError)
    def handle_validation_error(error):
        """Return unified JSON validation errors with field_errors across all blueprints (#3408)."""
        from flask import g

        req_id = getattr(g, "request_id", None)
        if is_json_error_request(request):
            return make_json_error_response(
                code="validation_error",
                message=error.message,
                status_code=400,
                field_errors=getattr(error, "field_errors", None),
                request_id=req_id,
            )
        flash(error.message, "error")
        return redirect(url_for("index"))

    @app.errorhandler(400)
    @app.errorhandler(422)
    def handle_bad_request_error(error):
        """Return unified JSON shape for malformed JSON or validation abort errors (#3408)."""
        from flask import g

        req_id = getattr(g, "request_id", None)
        status = getattr(error, "code", 400) or 400
        description = getattr(error, "description", None)
        if is_json_error_request(request):
            return make_json_error_response(
                code="validation_error",
                message=description,
                status_code=status,
                request_id=req_id,
            )
        return render_template("csrf_error.html", error_message=description or "Bad request."), status

    @app.errorhandler(401)
    def handle_unauthorized_error(error):
        """Return unified JSON error when an endpoint calls abort(401) (#3408)."""
        from flask import g

        req_id = getattr(g, "request_id", None)
        description = getattr(error, "description", None) or "Authentication required."
        if is_json_error_request(request):
            return make_json_error_response(
                code="unauthorized",
                message=description,
                status_code=401,
                error_label="unauthorized",
                request_id=req_id,
            )
        return redirect(url_for("login"))

    @app.errorhandler(405)
    def handle_method_not_allowed_error(error):
        """Return unified JSON error for unsupported HTTP methods on JSON routes (#3408)."""
        from flask import g

        req_id = getattr(g, "request_id", None)
        if is_json_error_request(request):
            return make_json_error_response(
                code="method_not_allowed",
                message="The HTTP method is not allowed for this endpoint.",
                status_code=405,
                error_label="Method Not Allowed",
                request_id=req_id,
                extra={"path": request.path},
            )
        return make_response("Method Not Allowed", 405)

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        """
        Renders a clear user-friendly error page or JSON response when CSRF token
        validation fails (#300).
        """
        from flask import g

        req_id = getattr(g, "request_id", None)
        reason = getattr(error, "description", "CSRF token missing or invalid.")
        logger.warning(f"CSRF protection validation failed for {request.method} {request.path}: {reason}")

        if is_json_error_request(request):
            return make_json_error_response(
                code="csrf_error",
                message="Your security token was missing or has expired. Please refresh the page and try again.",
                status_code=400,
                error_label="CSRF validation failed",
                request_id=req_id,
                extra={"details": str(reason)},
            )

        return render_template("csrf_error.html", error_message=reason), 400


    @app.errorhandler(413)
    @app.errorhandler(RequestEntityTooLarge)
    def request_entity_too_large(error):
        """
        Handles HTTP 413 Payload Too Large / RequestEntityTooLarge errors (#153, #784).
        Extracts field-specific details (file field, JSON body, etc.), includes the
        maximum allowed size, and logs the failure with the correlation Request ID.
        """
        from utils.request_size_diagnostics import (
            diagnose_413_exception,
            build_size_error_response,
            log_size_failure,
        )

        error_info = diagnose_413_exception(error, request)
        req_id = log_size_failure(error_info, request)

        is_api = (
            request.path.startswith("/api/")
            or request.is_json
            or request.args.get("async") == "true"
            or request.headers.get("Accept") == "application/json"
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        )

        if is_api:
            resp, code = build_size_error_response(error_info, request, status_code=413)
            return resp, code

        msg = error_info["message"]
        flash(msg, "error")
        return redirect(url_for("index"))


    @app.errorhandler(404)
    def not_found_error(error):
        """
        Handles HTTP 404 Not Found errors (#362).
        Returns JSON for API/AJAX requests and a styled, accessible 404 page with safe navigation
        and request correlation details for browser UI requests.
        """
        from flask import g
        req_id = getattr(g, "request_id", None)
        if is_json_error_request(request):
            return make_json_error_response(
                code="not_found",
                message="The requested resource could not be found.",
                status_code=404,
                error_label="Not Found",
                request_id=req_id,
                extra={"path": request.path},
            )

        return render_template(
            "404.html",
            path=request.path,
            request_id=req_id,
        ), 404


    @app.errorhandler(403)
    def forbidden_error(error):
        """
        Handles HTTP 403 Forbidden errors (#362).
        Returns JSON for API/AJAX requests and a styled, accessible 403 page with authentication
        guidance and safe navigation for browser UI requests.
        """
        from flask import g
        req_id = getattr(g, "request_id", None)
        description = getattr(error, "description", None) or "You do not have permission to access this page or resource."
        if is_json_error_request(request):
            return make_json_error_response(
                code="forbidden",
                message=description,
                status_code=403,
                error_label="Forbidden",
                request_id=req_id,
                extra={"path": request.path},
            )

        return render_template(
            "403.html",
            message=description,
            path=request.path,
            request_id=req_id,
        ), 403


    @app.errorhandler(429)
    def rate_limit_exceeded(error):
        """
        Handles HTTP 429 Too Many Requests errors (#160, #362, #652).
        Returns JSON for API/AJAX requests and a styled 429 page for browser UI requests.
        """
        from flask import g
        req_id = getattr(g, "request_id", None)
        description = getattr(error, "description", None) or "You have temporarily exceeded the request rate limit for this action."
        retry_hint = getattr(error, "retry_hint", "try again in a few minutes")
        retry_after = getattr(error, "retry_after", 60)
        try:
            retry_after_int = int(retry_after)
        except (ValueError, TypeError):
            retry_after_int = 60

        if is_json_error_request(request):
            return make_json_error_response(
                code="rate_limit_exceeded",
                message=description,
                status_code=429,
                error_label="Too Many Requests",
                request_id=req_id,
                extra={
                    "retry_after": retry_after_int,
                    "retry_after_seconds": retry_after_int,
                    "retry_after_hint": retry_hint,
                },
                headers={
                    "Retry-After": str(retry_after_int),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(retry_after_int),
                },
            )

        rendered = render_template(
            "429.html",
            message=description,
            retry_hint=retry_hint,
            retry_after=retry_after_int,
            retry_after_seconds=retry_after_int,
            request_id=req_id,
        )
        resp = make_response(rendered, 429)
        resp.headers["Retry-After"] = str(retry_after_int)
        resp.headers["X-RateLimit-Remaining"] = "0"
        resp.headers["X-RateLimit-Reset"] = str(retry_after_int)
        return resp


    @app.errorhandler(500)
    def internal_server_error(error):
        """
        Handles HTTP 500 errors safely (#263, #362), generating a unique human-shareable
        Error Reference ID (ERR-YYYYMMDD-XXXXXX) for support correlation while ensuring
        internal secrets, API keys, and stack traces are never exposed to clients or user views.
        """
        from utils.prompt_security import redact_sensitive_information
        from utils.error_reference_service import record_application_error
        from flask import g

        req_id = getattr(g, "request_id", None)
        user_id = flask_session.get("user_id")

        # Record error and obtain reference details
        err_info = record_application_error(
            error=error if isinstance(error, Exception) else Exception(str(error)),
            endpoint=request.path,
            http_method=request.method,
            status_code=500,
            user_id=user_id,
            request_id=req_id,
        )

        ref_id = err_info["reference_id"]

        if is_json_error_request(request):
            return make_json_error_response(
                code="internal_error",
                message="An internal error occurred. Please quote the reference ID when contacting support.",
                status_code=500,
                error_label="Internal Server Error",
                request_id=req_id,
                reference_id=ref_id,
            )

        return render_template(
            "500.html",
            reference_id=ref_id,
            request_id=req_id,
            path=request.path,
        ), 500


    @app.teardown_appcontext
    def _cleanup_request_db_connections(exception=None):
        """Roll back and close any per-request DB connections on request teardown or error (#2939)."""
        from db.connection import close_request_connections

        close_request_connections(exception=exception)

    @app.after_request
    def set_security_headers(response):
        """
        Applies standard defense-in-depth security headers to every HTTP response (#1502, #3409).
        """
        from utils.csp_nonce import get_csp_nonce
        from utils.security_headers import apply_security_headers

        report_only_enabled = current_app.config.get(
            "CSP_REPORT_ONLY_ENABLED",
            getattr(config, "CSP_REPORT_ONLY_ENABLED", True),
        )
        enforcement_stage = current_app.config.get(
            "CSP_ENFORCEMENT_STAGE",
            getattr(config, "CSP_ENFORCEMENT_STAGE", "enforce"),
        )
        apply_security_headers(
            response,
            report_only_enabled=report_only_enabled,
            nonce=get_csp_nonce(),
            enforcement_stage=enforcement_stage,
        )

        from flask import g

        response = normalize_json_error_response(
            response,
            req=request,
            request_id=getattr(g, "request_id", None),
        )

        # Apply caching directives and personal data protection (#857)
        is_authenticated = bool(flask_session.get("user_id"))
        max_age_ver = current_app.config.get(
            "STATIC_CACHE_MAX_AGE_VERSIONED",
            getattr(config, "STATIC_CACHE_MAX_AGE_VERSIONED", 31536000),
        )
        max_age_def = current_app.config.get(
            "STATIC_CACHE_MAX_AGE_DEFAULT",
            getattr(config, "STATIC_CACHE_MAX_AGE_DEFAULT", 86400),
        )
        response = apply_cache_headers(
            response,
            request,
            is_authenticated=is_authenticated,
            max_age_versioned=max_age_ver,
            max_age_default=max_age_def,
        )

        # Apply gzip response compression (#857)
        comp_enabled = current_app.config.get(
            "RESPONSE_COMPRESSION_ENABLED",
            getattr(config, "RESPONSE_COMPRESSION_ENABLED", True),
        )
        comp_min_size = current_app.config.get(
            "RESPONSE_COMPRESSION_MIN_SIZE",
            getattr(config, "RESPONSE_COMPRESSION_MIN_SIZE", 500),
        )
        response = compress_response(
            response,
            request,
            min_size=comp_min_size,
            enabled=comp_enabled,
        )

        # Apply explicit CORS headers only on /api/* for permitted origins (#1947)
        from utils.cors_service import apply_cors_headers

        cors_allowed_origins = current_app.config.get(
            "CORS_ALLOWED_ORIGINS",
            getattr(config, "CORS_ALLOWED_ORIGINS", ""),
        )
        response = apply_cors_headers(
            response,
            request,
            allowed_origins=cors_allowed_origins,
        )

        return response


    import click

    @app.cli.command("send-deadline-reminders")
    def send_deadline_reminders_cli():
        """
        CLI scheduled command to find items due in the next 2 days and dispatch reminder emails (#298).
        Designed for crontab, systemd timers, or APScheduler invocations.
        """
        logger.info("Executing scheduled CLI job: send-deadline-reminders...")
        result = send_upcoming_deadline_reminders()
        click.echo(
            f"Deadline reminders complete: sent={result['sent_count']}, "
            f"skipped={result['skipped_count']}, failed={result['failed_count']}"
        )

    @app.cli.command("process-inactive-accounts")
    @click.option(
        "--days",
        type=int,
        default=None,
        help="Retention period in days (overrides INACTIVE_ACCOUNT_DAYS).",
    )
    @click.option(
        "--dry-run",
        is_flag=True,
        default=False,
        help="Simulate inactivity check without sending emails or deleting data.",
    )
    def process_inactive_accounts_cli(days, dry_run):
        """
        Scheduled CLI command to identify inactive accounts, send 30d/7d warnings,
        and delete expired accounts and associated personal data (#888).
        """
        logger.info("Executing scheduled CLI job: process-inactive-accounts...")
        from utils.account_retention_service import process_inactive_accounts

        result = process_inactive_accounts(retention_days=days, dry_run=dry_run)
        click.echo(
            f"Inactive account processing complete: status={result.get('status')}, "
            f"evaluated={result.get('evaluated_users', 0)}, "
            f"warnings_30d={result.get('warnings_30d_sent', 0)}, "
            f"warnings_7d={result.get('warnings_7d_sent', 0)}, "
            f"deleted={result.get('deleted_count', 0)}"
        )

    @app.cli.command("validate-company-data")
    @click.argument("paths", nargs=-1, type=click.Path())
    @click.option("--live", "--check-live-links", "check_live_links", is_flag=True, default=False, help="Verify external URLs via live HTTP requests.")
    @click.option("--strict", is_flag=True, default=False, help="Treat warnings as errors.")
    @click.option("--json", "json_output", is_flag=True, default=False, help="Output validation findings as JSON.")
    @click.option("--quiet", is_flag=True, default=False, help="Suppress output on successful validation.")
    def validate_company_data_cli(paths, check_live_links, strict, json_output, quiet):
        """
        Validate contributor company JSON files for schema, required fields, duplicates, and broken links (#785).
        """
        from utils.company_data_validator import validate_paths, format_terminal_report
        import json as json_module

        results = validate_paths(
            paths=list(paths) if paths else None,
            check_live_links=check_live_links,
            strict=strict,
        )

        if json_output:
            payload = {
                "all_valid": all(r.is_valid for r in results),
                "total_files": len(results),
                "total_companies": sum(r.company_count for r in results),
                "total_errors": sum(len(r.errors) for r in results),
                "total_warnings": sum(len(r.warnings) for r in results),
                "files": [r.to_dict() for r in results],
            }
            click.echo(json_module.dumps(payload, indent=2))
        else:
            report_text = format_terminal_report(results, quiet=quiet)
            click.echo(report_text)

        is_success = all(r.is_valid for r in results)
        if strict and any(len(r.warnings) > 0 for r in results):
            is_success = False

        if not is_success:
            raise SystemExit(1)

    @app.cli.command("reset-demo")
    @click.option("--db-path", default=None, help="Optional SQLite database path override.")
    def reset_demo_cli(db_path: Optional[str] = None) -> None:
        """Development-only command to reset and reload demo account & sample reports (#2081)."""
        from utils.demo_manager import DemoResetEnvironmentError, reset_demo_data

        try:
            summary = reset_demo_data(db_path=db_path)
        except DemoResetEnvironmentError as exc:
            raise click.ClickException(str(exc)) from exc

        click.echo(
            f"Demo data reset complete in '{summary['environment']}' mode. "
            f"Created demo account '{summary['created_demo_account']['id']}' and "
            f"{len(summary['created_demo_report_ids'])} sample reports "
            f"(preserved {summary['preserved_real_analyses_count']} real user analyses)."
        )

    # Register all feature Blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(resume_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(interview_bp)
    from blueprints.coding_debrief import coding_debrief_bp
    app.register_blueprint(coding_debrief_bp)
    from blueprints.system_design_whiteboard import system_design_bp
    app.register_blueprint(system_design_bp)
    app.register_blueprint(practice_bp)
    from blueprints.parsing_drills import parsing_drills_bp
    app.register_blueprint(parsing_drills_bp)
    from blueprints.devtools_lab import devtools_lab_bp
    app.register_blueprint(devtools_lab_bp)
    from blueprints.rest_api_trainer import rest_api_trainer_bp
    app.register_blueprint(rest_api_trainer_bp)
    from blueprints.oop_drills import oop_drills_bp
    app.register_blueprint(oop_drills_bp)
    from blueprints.oa_test_series import oa_test_series_bp
    app.register_blueprint(oa_test_series_bp)
    app.register_blueprint(coding_practice_bp)
    from blueprints.sql_builder import sql_builder_bp
    app.register_blueprint(sql_builder_bp)
    from blueprints.clean_code import clean_code_bp
    app.register_blueprint(clean_code_bp)
    from blueprints.dsa_pattern_mastery import dsa_pattern_mastery_bp
    app.register_blueprint(dsa_pattern_mastery_bp)
    app.register_blueprint(tracker_bp)
    from blueprints.habit_stacking import habit_stacking_bp
    app.register_blueprint(habit_stacking_bp)
    from blueprints.study_ritual import study_ritual_bp
    app.register_blueprint(study_ritual_bp)
    app.register_blueprint(jobs_bp)
    app.register_blueprint(reports_bp)
    from blueprints.caffeine_optimizer import caffeine_optimizer_bp
    app.register_blueprint(caffeine_optimizer_bp)
    from blueprints.mastery_velocity import mastery_velocity_bp
    app.register_blueprint(mastery_velocity_bp)
    from blueprints.burnout_risk import burnout_risk_bp
    app.register_blueprint(burnout_risk_bp)
    from blueprints.tpo_analytics import tpo_analytics_bp
    app.register_blueprint(tpo_analytics_bp)
    from blueprints.weekly_review import weekly_review_bp
    app.register_blueprint(weekly_review_bp)
    app.register_blueprint(admin_bp)
    from blueprints.placement_broadcast import placement_broadcast_bp
    app.register_blueprint(placement_broadcast_bp)
    from blueprints.student_value_feedback import student_value_feedback_bp
    app.register_blueprint(student_value_feedback_bp)
    app.register_blueprint(api_bp)
    from blueprints.distraction_analyzer import distraction_analyzer_bp
    app.register_blueprint(distraction_analyzer_bp)
    app.register_blueprint(email_preview_bp)
    app.register_blueprint(portfolio_bp)
    from blueprints.elevator_pitch import elevator_pitch_bp
    app.register_blueprint(elevator_pitch_bp)
    app.register_blueprint(contributors_bp)
    app.register_blueprint(pwa_bp)
    app.register_blueprint(situational_judgement_bp)
    app.register_blueprint(skill_confidence_bp)
    from blueprints.vark_quiz import vark_quiz_bp
    app.register_blueprint(vark_quiz_bp)
    from blueprints.resume_diff import resume_diff_bp
    app.register_blueprint(resume_diff_bp)
    from blueprints.higher_studies import higher_studies_bp
    app.register_blueprint(higher_studies_bp)
    from blueprints.group_study import group_study_bp
    app.register_blueprint(group_study_bp)
    from blueprints.digital_footprint import digital_footprint_bp
    app.register_blueprint(digital_footprint_bp)
    from blueprints.course_tracker import course_tracker_bp
    app.register_blueprint(course_tracker_bp)
    from blueprints.branding_consistency import branding_consistency_bp
    app.register_blueprint(branding_consistency_bp)
    from blueprints.phone_screening import phone_screening_bp
    app.register_blueprint(phone_screening_bp)
    from blueprints.interview_optimizer import interview_optimizer_bp
    app.register_blueprint(interview_optimizer_bp)
    from blueprints.code_review_practice import code_review_bp
    app.register_blueprint(code_review_bp)
    from blueprints.exam_hall_logistics import exam_hall_bp
    app.register_blueprint(exam_hall_bp)
    from blueprints.ctc_benchmarks import ctc_benchmarks_bp
    app.register_blueprint(ctc_benchmarks_bp)
    from blueprints.recruiter_skim import recruiter_skim_bp
    app.register_blueprint(recruiter_skim_bp)
    from blueprints.international_resume import international_resume_bp
    app.register_blueprint(international_resume_bp)
    from blueprints.company_culture_fit import company_culture_fit_bp
    app.register_blueprint(company_culture_fit_bp)
    from blueprints.career_goals import career_goals_bp
    app.register_blueprint(career_goals_bp)
    from blueprints.bullet_quantifier import bullet_quantifier_bp
    app.register_blueprint(bullet_quantifier_bp)
    from blueprints.sms_reminders import sms_reminders_bp
    app.register_blueprint(sms_reminders_bp)
    from blueprints.dashboard_layout import dashboard_layout_bp
    app.register_blueprint(dashboard_layout_bp)
    from blueprints.admin_support_view import admin_support_view_bp
    app.register_blueprint(admin_support_view_bp)
    from blueprints.tracker_forwarding import tracker_forwarding_bp
    app.register_blueprint(tracker_forwarding_bp)
    from blueprints.reasonable_adjustments import reasonable_adjustments_bp
    app.register_blueprint(reasonable_adjustments_bp)
    from blueprints.cloud_fundamentals import cloud_fundamentals_bp
    app.register_blueprint(cloud_fundamentals_bp)
    from blueprints.vocabulary_practice import vocabulary_practice_bp
    app.register_blueprint(vocabulary_practice_bp)
    from blueprints.offer_safety import offer_safety_bp
    app.register_blueprint(offer_safety_bp)
    from blueprints.web_fundamentals import web_fundamentals_bp
    app.register_blueprint(web_fundamentals_bp)
    from blueprints.funding_mentorship import funding_mentorship_bp
    app.register_blueprint(funding_mentorship_bp)
    from blueprints.skill_endorsements import skill_endorsements_bp
    app.register_blueprint(skill_endorsements_bp)
    from blueprints.degree_tracks import degree_tracks_bp
    app.register_blueprint(degree_tracks_bp)
    from blueprints.non_verbal_aptitude import non_verbal_aptitude_bp
    app.register_blueprint(non_verbal_aptitude_bp)
    from blueprints.question_difficulty import question_difficulty_bp
    app.register_blueprint(question_difficulty_bp)
    from blueprints.admin_audit_log import admin_audit_log_bp
    app.register_blueprint(admin_audit_log_bp)
    from blueprints.founder_path import founder_path_bp
    app.register_blueprint(founder_path_bp)
    from blueprints.internship_stipend import internship_stipend_bp
    app.register_blueprint(internship_stipend_bp)
    from blueprints.offer_extension import offer_extension_bp
    app.register_blueprint(offer_extension_bp)
    from blueprints.rejection_feedback import rejection_feedback_bp
    app.register_blueprint(rejection_feedback_bp)
    from blueprints.reference_check import reference_check_bp
    app.register_blueprint(reference_check_bp)
    from blueprints.roadmap_checkpoints import roadmap_checkpoints_bp
    app.register_blueprint(roadmap_checkpoints_bp)
    from blueprints.weekly_targets import weekly_targets_bp
    app.register_blueprint(weekly_targets_bp)
    from blueprints.boolean_search import boolean_search_bp
    app.register_blueprint(boolean_search_bp)
    from blueprints.careers_watcher import careers_watcher_bp
    app.register_blueprint(careers_watcher_bp)
    from blueprints.typing_test import typing_test_bp
    app.register_blueprint(typing_test_bp)
    from blueprints.linkedin_visual_guide import linkedin_visual_guide_bp
    app.register_blueprint(linkedin_visual_guide_bp)
    from blueprints.freelance_guide import freelance_guide_bp
    app.register_blueprint(freelance_guide_bp)
    from blueprints.answer_shortener import answer_shortener_bp
    app.register_blueprint(answer_shortener_bp)
    from blueprints.adaptive_aptitude import adaptive_aptitude_bp
    app.register_blueprint(adaptive_aptitude_bp)
    from blueprints.answer_blocks import answer_blocks_bp
    app.register_blueprint(answer_blocks_bp)
    from blueprints.post_drive_feedback import post_drive_feedback_bp
    app.register_blueprint(post_drive_feedback_bp)
    from blueprints.drive_student_export import drive_student_export_bp
    app.register_blueprint(drive_student_export_bp)
    from blueprints.drive_registration import drive_registration_bp
    app.register_blueprint(drive_registration_bp)
    from blueprints.weekly_digest import weekly_digest_bp
    app.register_blueprint(weekly_digest_bp)
    from blueprints.startup_hiring import startup_hiring_bp
    app.register_blueprint(startup_hiring_bp)
    from blueprints.offer_announcement import offer_announcement_bp
    app.register_blueprint(offer_announcement_bp)
    from blueprints.role_explainers import role_explainers_bp
    app.register_blueprint(role_explainers_bp)
    from blueprints.senior_stories import senior_stories_bp
    app.register_blueprint(senior_stories_bp)
    from blueprints.language_checker import language_checker_bp
    app.register_blueprint(language_checker_bp)
    from blueprints.intro_video import intro_video_bp
    app.register_blueprint(intro_video_bp)
    from blueprints.ats_percentile import ats_percentile_bp
    app.register_blueprint(ats_percentile_bp)
    from blueprints.tools_directory import tools_directory_bp
    app.register_blueprint(tools_directory_bp)
    from blueprints.placement_progress import placement_progress_bp
    app.register_blueprint(placement_progress_bp)
    from blueprints.company_reports import company_reports_bp
    app.register_blueprint(company_reports_bp)

    # Dynamic URL build error handler for backwards-compatibility with bare & alias endpoint names (#553, #2081)
    _blueprint_alias_map = {
        "resume": "analysis",
        "analysis": "resume",
        "practice": "coding_practice",
        "coding_practice": "practice",
    }

    def url_build_error_handler(error, endpoint, values):
        if endpoint == "preparation_notes_view":
            return url_for("interview.interview_notes_view", **values)
        if "." in endpoint:
            prefix, target_name = endpoint.split(".", 1)
            alt_prefix = _blueprint_alias_map.get(prefix)
            if alt_prefix:
                alt_ep = f"{alt_prefix}.{target_name}"
                if alt_ep in current_app.view_functions:
                    return url_for(alt_ep, **values)
        bare_target = endpoint.split(".")[-1]
        for rule in current_app.url_map.iter_rules():
            if rule.endpoint.endswith("." + bare_target):
                return url_for(rule.endpoint, **values)
        raise error

    app.url_build_error_handlers.append(url_build_error_handler)

    # Register bare endpoint aliases on app.view_functions and url_map
    for rule in list(app.url_map.iter_rules()):
        if "." in rule.endpoint:
            bare_endpoint = rule.endpoint.split(".", 1)[1]
            if bare_endpoint not in app.view_functions:
                app.view_functions[bare_endpoint] = app.view_functions[rule.endpoint]
            try:
                app.add_url_rule(
                    rule.rule,
                    endpoint=bare_endpoint,
                    view_func=app.view_functions[rule.endpoint],
                    methods=rule.methods,
                    strict_slashes=rule.strict_slashes,
                    defaults=rule.defaults,
                )
            except AssertionError:
                pass

    if "interview.interview_notes_view" in app.view_functions:
        app.view_functions["preparation_notes_view"] = app.view_functions["interview.interview_notes_view"]
        app.view_functions["interview_notes_view"] = app.view_functions["interview.interview_notes_view"]

    @app.route("/favicon.ico")
    def favicon():
        """Serve the app SVG icon at /favicon.ico with the proper image MIME type (#2238)."""
        return app.send_static_file("icons/icon.svg"), 200, {"Content-Type": "image/svg+xml"}

    return app
