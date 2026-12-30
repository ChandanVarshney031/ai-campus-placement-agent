"""
Auth feature area routes & endpoints (#553).
Handles authentication, registration, session management, 2FA, and password security.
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
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import RequestEntityTooLarge, HTTPException
from utils.rate_limiter import rate_limit
from utils.proxy_security import (
    build_external_url,
    get_client_ip,
    get_configured_base_url,
)
from utils.safe_return_url import get_safe_redirect_target, resolve_user_redirect
from utils.migrations import run_database_migrations, get_migration_status
import config
from utils.email_service import EmailNotificationService
from utils.database import (
    calculate_profile_completion,
    change_user_password,
    create_auth_session,
    create_password_reset_token,
    create_user,
    delete_user_account_and_personal_data,
    disable_user_two_factor,
    enable_user_two_factor,
    generate_email_verification_token,
    get_active_auth_sessions,
    get_user_by_email,
    get_user_data_export_manifest,
    get_user_two_factor_status,
    invalidate_password_reset_token,
    reset_user_password,
    revoke_auth_session,
    revoke_other_auth_sessions,
    save_student_profile,
    update_email_notification_preferences,
    update_user_backup_codes,
    verify_user_email_token,
)
from utils.student_data_exporter import (
    build_student_data_export_manifest,
    generate_student_data_zip_package,
    stream_student_data_json_chunks,
)
from utils.deadline_reminders import (
    get_email_notification_preferences,
    update_student_deadline_preferences,
)
from utils.totp import (
    format_totp_secret,
    generate_backup_codes,
    generate_totp_secret,
    generate_totp_uri,
    hash_backup_code,
    verify_and_consume_backup_code,
    verify_totp_code,
)
from .common import (
    _format_session_timestamp,
    _session_client_label,
    email_service,
    get_valid_password_reset_token,
)
from utils.interview_helpful_service import get_contributor_helped_students_count
from utils.password_security import evaluate_password_strength, validate_password_security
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
from utils.captcha import (
    verify_captcha,
    record_failed_attempt,
    reset_failed_attempts,
)
from utils.email_domain_validator import (
    is_email_domain_allowed,
    get_email_domain_error_message,
)
from utils.logger_config import (
    configure_logging,
    get_current_request_id,
    set_current_request_id,
    register_sensitive_text,
    clear_sensitive_texts,
)

logger = logging.getLogger(__name__)

auth_bp = Blueprint("auth", __name__)

@auth_bp.route("/api/session/status", methods=["GET"])
def api_session_status():
    """
    Returns current session authentication status, inactivity duration, and remaining seconds.
    Does NOT bump last_activity so periodic client polling does not prevent inactivity logout.
    """
    from utils.session_timeout_service import compute_session_countdown, get_session_timing_config

    timing = get_session_timing_config(current_app.config)
    timeout_seconds = timing["timeout_seconds"]
    warning_seconds = timing["warning_seconds"]
    user_id = flask_session.get("user_id")

    if not user_id:
        return jsonify({
            "authenticated": False,
            "timeout_seconds": timeout_seconds,
            "warning_seconds": warning_seconds,
            "keepalive_interval_seconds": timing["keepalive_interval_seconds"],
            "draft_autosave_ms": timing["draft_autosave_ms"],
            "remaining_seconds": 0,
            "warning": False,
            "expired": False,
        })

    now = time.time()
    if "last_activity" not in flask_session:
        flask_session["last_activity"] = now
    countdown = compute_session_countdown(
        flask_session.get("last_activity"),
        now=now,
        timeout_seconds=timeout_seconds,
        warning_seconds=warning_seconds,
    )

    if countdown["expired"]:
        flask_session.clear()
        return jsonify({
            "authenticated": False,
            "timeout_seconds": timeout_seconds,
            "warning_seconds": warning_seconds,
            "keepalive_interval_seconds": timing["keepalive_interval_seconds"],
            "draft_autosave_ms": timing["draft_autosave_ms"],
            "remaining_seconds": 0,
            "warning": False,
            "expired": True,
        })

    return jsonify({
        "authenticated": True,
        "user_id": user_id,
        "user_name": flask_session.get("user_name", ""),
        "timeout_seconds": timeout_seconds,
        "warning_seconds": warning_seconds,
        "keepalive_interval_seconds": timing["keepalive_interval_seconds"],
        "draft_autosave_ms": timing["draft_autosave_ms"],
        "inactivity_seconds": countdown["inactivity_seconds"],
        "remaining_seconds": countdown["remaining_seconds"],
        "warning": countdown["warning"],
        "expired": False,
    })


@auth_bp.route("/api/session/keep-alive", methods=["POST"])
def api_session_keep_alive():
    """
    Extends the current session by refreshing last_activity to the current timestamp.
    Returns 401 if already expired or unauthenticated.
    """
    from utils.session_timeout_service import compute_session_countdown, get_session_timing_config

    timing = get_session_timing_config(current_app.config)
    timeout_seconds = timing["timeout_seconds"]
    warning_seconds = timing["warning_seconds"]
    user_id = flask_session.get("user_id")

    if not user_id:
        return jsonify({
            "status": "error",
            "error": "session_expired",
            "message": "Your session has expired or you are not logged in."
        }), 401

    now = time.time()
    countdown = compute_session_countdown(
        flask_session.get("last_activity", now),
        now=now,
        timeout_seconds=timeout_seconds,
        warning_seconds=warning_seconds,
    )

    if (now - float(flask_session.get("last_activity", now) or now)) > timeout_seconds and countdown["expired"]:
        flask_session.clear()
        resp = jsonify({
            "status": "error",
            "error": "session_expired",
            "message": "Your session has already expired due to inactivity. Please log in again."
        })
        resp.status_code = 401
        resp.delete_cookie(current_app.config.get("SESSION_COOKIE_NAME", "session"))
        return resp

    flask_session["last_activity"] = now
    auth_session_id = flask_session.get("auth_session_id")
    if auth_session_id:
        try:
            touch_auth_session(auth_session_id, user_id)
        except Exception:
            pass
    return jsonify({
        "status": "ok",
        "message": "Session extended successfully.",
        "remaining_seconds": timeout_seconds,
        "timeout_seconds": timeout_seconds,
        "warning_seconds": warning_seconds,
        "keepalive_interval_seconds": timing["keepalive_interval_seconds"],
        "draft_autosave_ms": timing["draft_autosave_ms"],
    })


@auth_bp.route("/api/session/logout", methods=["POST"])
def api_session_logout():
    """
    API endpoint to securely terminate session and clear credentials.
    """
    current_user_id = flask_session.get("user_id")
    current_session_id = flask_session.get("auth_session_id")
    if current_user_id and current_session_id:
        revoke_auth_session(current_user_id, current_session_id)
    flask_session.clear()
    resp = jsonify({
        "status": "ok",
        "message": "Logged out successfully."
    })
    resp.delete_cookie(current_app.config.get("SESSION_COOKIE_NAME", "session"))
    resp.set_cookie("interview_drafts_cleared", "1", max_age=60, path="/")
    resp.set_cookie("session_drafts_cleared", "1", max_age=60, path="/")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    return resp


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    was_expired = request.args.get("expired") == "1"
    next_url = request.args.get("next", "")
    current_user_id = flask_session.get("user_id")
    current_session_id = flask_session.get("auth_session_id")
    if current_user_id and current_session_id:
        revoke_auth_session(current_user_id, current_session_id)
    flask_session.clear()
    if was_expired:
        flash("Your session has expired due to inactivity. Please log in again.", "warning")
        safe_next = get_safe_redirect_target(next_url, fallback_url="") or None
        target = url_for("login", next=safe_next, expired="1") if safe_next else url_for("login", expired="1")
        resp = make_response(redirect(target))
        resp.set_cookie("session_expired_preserve_drafts", "1", max_age=120, path="/")
    else:
        flash("You have been logged out.", "success")
        resp = make_response(redirect(url_for("index")))
        resp.set_cookie("session_drafts_cleared", "1", max_age=60, path="/")
    resp.delete_cookie(current_app.config.get("SESSION_COOKIE_NAME", "session"))
    resp.set_cookie("interview_drafts_cleared", "1", max_age=60, path="/")
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Email and password are required.", "error")
            return render_template("login.html")

        client_ip = get_client_ip(request)

        from utils.account_lockout_service import lockout_service
        is_locked, remaining_seconds, delay_seconds = lockout_service.check_lockout(email, client_ip)
        if is_locked:
            flash("Too many failed login attempts. Please try again later.", "error")
            return render_template("login.html")

        if delay_seconds > 0 and not current_app.config.get("TESTING"):
            time.sleep(delay_seconds)

        is_valid_captcha, captcha_error = verify_captcha(request, form_type="login", identifier=email)
        if not is_valid_captcha:
            flash(captcha_error, "error")
            return render_template("login.html")

        user = get_user_by_email(email)

        if user and not user.get("password_hash"):
            flash("This account uses Google Sign-In. Click 'Continue with Google' or reset your password.", "info")
            return render_template("login.html")

        if not user or not user.get("password_hash") or not check_password_hash(user["password_hash"], password):
            is_now_locked, failure_count = lockout_service.record_failed_attempt(email, client_ip)
            record_failed_attempt(request.remote_addr, email)
            if is_now_locked:
                flash("Too many failed login attempts. Please try again later.", "error")
            else:
                flash("Invalid email or password.", "error")
            return render_template("login.html")

        lockout_service.reset_failed_attempts(email, client_ip)
        reset_failed_attempts(request.remote_addr, email)

        # Deactivated account enforcement (#853)
        if user.get("is_active") is not None and not bool(user.get("is_active", 1)):
            flash("Your account has been deactivated. Please contact an administrator for assistance.", "error")
            return render_template("login.html")

        # Two-Factor Authentication Second Step (#380)
        if bool(user.get("two_factor_enabled", 0)):
            flask_session.clear()
            flask_session["2fa_pending_user_id"] = user["id"]
            flask_session["2fa_pending_email"] = user["email"]
            flask_session["2fa_pending_time"] = time.time()
            next_page = request.args.get("next") or request.form.get("next")
            safe_next = get_safe_redirect_target(next_page, fallback_url="")
            if safe_next:
                flask_session["2fa_pending_next"] = safe_next
            return redirect(url_for("verify_two_factor"))

        next_page = request.args.get("next") or request.form.get("next")
        terms_redirect = _maybe_prompt_terms(user, next_page=next_page)
        if terms_redirect is not None:
            return terms_redirect

        return _complete_user_login(user, next_page=next_page, flash_msg="Login successful.")

    return render_template("login.html")


def _maybe_prompt_terms(user: Dict[str, Any], next_page: Optional[str] = None):
    """Redirect to /terms/accept once when user's accepted Terms version is outdated (#992)."""
    from utils.terms_service import get_current_terms_version, needs_terms_reacceptance

    if not needs_terms_reacceptance(user):
        return None
    flask_session.clear()
    flask_session["pending_terms_user_id"] = user["id"]
    safe_next = get_safe_redirect_target(next_page, fallback_url="")
    if safe_next:
        flask_session["pending_terms_next"] = safe_next
    flash(
        f"Our Terms of Service have been updated (v{get_current_terms_version()}). Please review and accept them to continue.",
        "info",
    )
    return redirect(url_for("accept_updated_terms"))


def _complete_user_login(user: Dict[str, Any], next_page: Optional[str] = None, flash_msg: str = "Login successful."):
    """Establish an authenticated user session and redirect cleanly."""
    flask_session.clear()
    now = time.time()
    flask_session["user_id"] = user["id"]
    flask_session["user_name"] = user["name"]
    flask_session["last_activity"] = now
    flask_session["login_time"] = now
    auth_session = create_auth_session(user["id"], _session_client_label())
    flask_session["auth_session_id"] = auth_session["id"]
    flask_session["auth_session_token"] = auth_session["token"]
    flask_session.permanent = True

    try:
        from utils.account_retention_service import cancel_account_deletion_on_login
        cancel_account_deletion_on_login(user["id"])
    except Exception:
        pass

    flash(flash_msg, "success")
    return redirect(get_safe_redirect_target(next_page, fallback_url=url_for("index")))


@auth_bp.route("/terms/accept", methods=["GET", "POST"])
def accept_updated_terms():
    """Prompt existing users once on login to accept an updated Terms of Service version (#992)."""
    from utils.terms_service import (
        get_current_terms_version,
        has_terms_acceptance_in_request,
        record_terms_acceptance,
    )

    pending_uid = flask_session.get("pending_terms_user_id")
    if not pending_uid:
        return redirect(url_for("login"))

    user = get_user_by_id(pending_uid)
    if not user:
        flask_session.pop("pending_terms_user_id", None)
        return redirect(url_for("login"))

    current_version = get_current_terms_version()
    if request.method == "POST":
        if not has_terms_acceptance_in_request(request, allow_legacy_test_omission=False):
            flash("Please check the box confirming you accept the updated Terms of Service.", "error")
            return render_template("terms_accept.html", terms_version=current_version), 400

        record_terms_acceptance(
            user_id=user["id"],
            terms_version=current_version,
            source="reaccept",
        )
        next_page = flask_session.get("pending_terms_next")
        return _complete_user_login(
            user,
            next_page=next_page,
            flash_msg=f"Terms of Service (v{current_version}) accepted. Welcome back!",
        )

    return render_template("terms_accept.html", terms_version=current_version)


@auth_bp.route("/login/2fa", methods=["GET", "POST"])
def verify_two_factor():
    """
    Second sign-in step: Verifies 6-digit TOTP code or emergency backup recovery code (#380, #993).
    """
    pending_user_id = flask_session.get("2fa_pending_user_id")
    pending_time = flask_session.get("2fa_pending_time", 0)

    # 10-minute timeout for completing the second sign-in step
    if not pending_user_id or (time.time() - float(pending_time)) > 600:
        flask_session.pop("2fa_pending_user_id", None)
        flask_session.pop("2fa_pending_email", None)
        flask_session.pop("2fa_pending_time", None)
        flask_session.pop("2fa_pending_next", None)
        flash("Two-factor verification session expired or invalid. Please sign in again.", "warning")
        return redirect(url_for("login"))

    user = get_user_by_id(pending_user_id)
    if not user or not bool(user.get("two_factor_enabled", 0)):
        flask_session.clear()
        flash("Two-factor authentication is not active on this account.", "error")
        return redirect(url_for("login"))

    if user.get("is_active") is not None and not bool(user.get("is_active", 1)):
        flask_session.clear()
        flash("Your account has been deactivated. Please contact an administrator for assistance.", "error")
        return redirect(url_for("login"))

    email = user.get("email", "")
    parts = email.split("@")
    if len(parts) == 2 and len(parts[0]) > 2:
        masked_email = f"{parts[0][0]}***{parts[0][-1]}@{parts[1]}"
    elif len(parts) == 2:
        masked_email = f"***@{parts[1]}"
    else:
        masked_email = email

    if request.method == "POST":
        from utils.two_factor_policy import check_two_factor_rate_limit

        allowed, retry_after = check_two_factor_rate_limit(
            scope="login_2fa",
            identifier=f"{_client_ip_for_2fa()}:{user['id']}",
            max_attempts=5,
            window_seconds=300,
        )
        if not allowed:
            _log_2fa_security_event(
                user["id"],
                "Blocked excessive two-factor authentication attempts.",
                status="Blocked",
            )
            flash(
                "Too many two-factor verification attempts. Please wait a few minutes before trying again.",
                "error",
            )
            resp = make_response(
                render_template("login_two_factor.html", masked_email=masked_email),
                429,
            )
            resp.headers["Retry-After"] = str(max(1, int(round(retry_after))))
            return resp

        totp_code = (request.form.get("code") or "").strip()
        backup_code = (request.form.get("backup_code") or "").strip()

        # 1. Verify emergency backup recovery code if provided (#380, #406)
        if backup_code:
            # Check dedicated account recovery codes table first (#406)
            from utils.recovery_code_service import recovery_code_service
            is_valid_rec, rec_msg = recovery_code_service.verify_and_consume_code(user["id"], backup_code)

            if is_valid_rec:
                logger.info("User %s signed in using an account recovery code (#406).", user["id"])
                _log_2fa_security_event(
                    user["id"],
                    "Signed in using a one-time two-factor recovery code.",
                    status="Warning",
                )
                next_page = flask_session.get("2fa_pending_next")
                _finalize_2fa_login_session(user)

                flash(
                    f"Signed in using an emergency recovery code. This code has been consumed. {rec_msg}",
                    "warning"
                )
                return redirect(get_safe_redirect_target(next_page, fallback_url=url_for("index")))

            # Fallback to legacy 2FA backup codes (#380)
            stored_hashes = user.get("two_factor_backup_codes")
            is_valid, remaining_hashes = verify_and_consume_backup_code(stored_hashes, backup_code)
            if is_valid:
                update_user_backup_codes(user["id"], remaining_hashes)
                logger.info("User %s signed in using a backup recovery code.", user["id"])
                _log_2fa_security_event(
                    user["id"],
                    "Signed in using a one-time two-factor recovery code.",
                    status="Warning",
                )

                next_page = flask_session.get("2fa_pending_next")
                _finalize_2fa_login_session(user)

                remaining_count = len(remaining_hashes)
                flash(
                    f"Signed in using an emergency backup recovery code. This code has been consumed. "
                    f"You have {remaining_count} backup code{'s' if remaining_count != 1 else ''} remaining.",
                    "warning"
                )
                return redirect(get_safe_redirect_target(next_page, fallback_url=url_for("index")))
            else:
                _log_2fa_security_event(
                    user["id"],
                    "Failed two-factor backup recovery code verification attempt.",
                    status="Failed",
                )
                flash("Invalid or already used backup recovery code. Please check your saved codes.", "error")
                return render_template("login_two_factor.html", masked_email=masked_email)

        # 2. Verify 6-digit TOTP authenticator app code
        if not totp_code:
            flash("Please enter the 6-digit verification code from your authenticator app.", "error")
            return render_template("login_two_factor.html", masked_email=masked_email)

        secret = user.get("two_factor_secret", "")
        if verify_totp_code(secret, totp_code):
            next_page = flask_session.get("2fa_pending_next")
            terms_redirect = _maybe_prompt_terms(user, next_page=next_page)
            if terms_redirect is not None:
                return terms_redirect
            return _complete_user_login(
                user,
                next_page=next_page,
                flash_msg="Two-factor authentication verified successfully. Welcome back!",
            )
        else:
            _log_2fa_security_event(
                user["id"],
                "Failed two-factor TOTP verification attempt.",
                status="Failed",
            )
            flash("Invalid verification code. Please check your authenticator app and try again.", "error")
            return render_template("login_two_factor.html", masked_email=masked_email)

    return render_template("login_two_factor.html", masked_email=masked_email)


@auth_bp.route("/account/two-factor", methods=["GET"])
def two_factor_settings():
    """
    Displays current two-factor authentication security status and recovery guidance (#380).
    """
    user_id = flask_session.get("user_id")
    user = get_user_by_id(user_id) if user_id else None
    if not user:
        flash("Authentication required.", "error")
        return redirect(url_for("login"))

    two_factor_status = get_user_two_factor_status(user_id)
    return render_template(
        "two_factor_settings.html",
        user=user,
        two_factor=two_factor_status
    )


@auth_bp.route("/account/two-factor/setup", methods=["GET", "POST"])
def setup_two_factor():
    """
    Two-factor authentication setup flow (#380).
    Generates TOTP secret and backup recovery codes, and verifies confirmation code before enabling.
    """
    user_id = flask_session.get("user_id")
    user = get_user_by_id(user_id) if user_id else None
    if not user:
        flash("Authentication required.", "error")
        return redirect(url_for("login"))

    if bool(user.get("two_factor_enabled", 0)):
        flash("Two-factor authentication is already enabled for your account.", "info")
        return redirect(url_for("two_factor_settings"))

    if request.method == "POST":
        from utils.two_factor_policy import check_two_factor_rate_limit

        allowed, retry_after = check_two_factor_rate_limit(
            scope="setup_2fa",
            identifier=f"{_client_ip_for_2fa()}:{user_id}",
            max_attempts=10,
            window_seconds=300,
        )
        if not allowed:
            flash("Too many setup verification attempts. Please wait a moment and try again.", "error")
            resp = make_response(redirect(url_for("setup_two_factor")), 429)
            resp.headers["Retry-After"] = str(max(1, int(round(retry_after))))
            return resp

        verification_code = (request.form.get("code") or "").strip()
        current_password = request.form.get("password") or ""

        # Verify password to authorize security change
        if not check_password_hash(user["password_hash"], current_password):
            flash("Incorrect account password. Please enter your current password to confirm setup.", "error")
            secret = flask_session.get("pending_2fa_secret", "")
            raw_codes = flask_session.get("pending_2fa_raw_codes", [])
            formatted_secret = format_totp_secret(secret)
            otpauth_uri = generate_totp_uri(secret, user["email"])
            return render_template(
                "setup_two_factor.html",
                secret=secret,
                formatted_secret=formatted_secret,
                otpauth_uri=otpauth_uri,
                backup_codes=raw_codes
            )

        secret = flask_session.get("pending_2fa_secret")
        raw_codes = flask_session.get("pending_2fa_raw_codes")
        if not secret or not raw_codes:
            flash("Setup session expired. Please restart the two-factor setup process.", "warning")
            return redirect(url_for("setup_two_factor"))

        # Verify confirmation code against pending secret
        if not verify_totp_code(secret, verification_code):
            flash("Invalid verification code. Please ensure your authenticator app time is synced and enter the 6-digit code currently shown.", "error")
            formatted_secret = format_totp_secret(secret)
            otpauth_uri = generate_totp_uri(secret, user["email"])
            return render_template(
                "setup_two_factor.html",
                secret=secret,
                formatted_secret=formatted_secret,
                otpauth_uri=otpauth_uri,
                backup_codes=raw_codes
            )

        # Hash emergency recovery codes and persist to database
        hashed_codes = [hash_backup_code(c) for c in raw_codes]
        enable_user_two_factor(user_id, secret, hashed_codes)
        _log_2fa_security_event(user_id, "Two-factor authentication (TOTP) enabled.", status="Success")

        flask_session.pop("pending_2fa_secret", None)
        flask_session.pop("pending_2fa_raw_codes", None)
        flask_session.pop("require_2fa_setup", None)

        flash("Two-factor authentication has been successfully enabled! Be sure you have saved your recovery codes.", "success")
        return redirect(url_for("two_factor_settings"))

    # GET: Generate fresh secret and 8 backup recovery codes
    secret = generate_totp_secret()
    raw_codes = generate_backup_codes(8)
    flask_session["pending_2fa_secret"] = secret
    flask_session["pending_2fa_raw_codes"] = raw_codes

    formatted_secret = format_totp_secret(secret)
    otpauth_uri = generate_totp_uri(secret, user["email"])

    return render_template(
        "setup_two_factor.html",
        secret=secret,
        formatted_secret=formatted_secret,
        otpauth_uri=otpauth_uri,
        backup_codes=raw_codes
    )


@auth_bp.route("/account/two-factor/disable", methods=["POST"])
def disable_two_factor():
    """
    Disables two-factor authentication after verifying user password or current 2FA code (#380).
    """
    user_id = flask_session.get("user_id")
    user = get_user_by_id(user_id) if user_id else None
    if not user:
        flash("Authentication required.", "error")
        return redirect(url_for("login"))

    if not bool(user.get("two_factor_enabled", 0)):
        flash("Two-factor authentication is not currently enabled.", "info")
        return redirect(url_for("two_factor_settings"))

    from utils.two_factor_policy import check_two_factor_rate_limit, is_admin_2fa_required

    if user.get("role") == "admin" and is_admin_2fa_required():
        flash(
            "Administrator policy requires Two-Factor Authentication for admin accounts; it cannot be disabled while required.",
            "warning",
        )
        return redirect(url_for("two_factor_settings"))

    allowed, retry_after = check_two_factor_rate_limit(
        scope="disable_2fa",
        identifier=f"{_client_ip_for_2fa()}:{user_id}",
        max_attempts=5,
        window_seconds=300,
    )
    if not allowed:
        flash("Too many verification attempts while trying to disable 2FA. Please wait before retrying.", "error")
        resp = make_response(redirect(url_for("two_factor_settings")), 429)
        resp.headers["Retry-After"] = str(max(1, int(round(retry_after))))
        return resp

    password = request.form.get("password") or ""
    verification_code = (request.form.get("code") or "").strip()

    is_verified = False
    if password and check_password_hash(user["password_hash"], password):
        is_verified = True
    elif verification_code and verify_totp_code(user.get("two_factor_secret", ""), verification_code):
        is_verified = True

    if not is_verified:
        _log_2fa_security_event(
            user_id,
            "Failed attempt to disable two-factor authentication.",
            status="Failed",
        )
        flash("Verification failed. Please enter your correct account password or a valid 6-digit code to disable two-factor authentication.", "error")
        return redirect(url_for("two_factor_settings"))

    disable_user_two_factor(user_id)
    _log_2fa_security_event(user_id, "Two-factor authentication disabled.", status="Warning")
    flash("Two-factor authentication has been disabled. Your account is now protected by password only.", "warning")
    return redirect(url_for("two_factor_settings"))


@auth_bp.route("/account/two-factor/regenerate-backup-codes", methods=["POST"])
def regenerate_backup_codes():
    """
    Regenerates a new set of 8 emergency backup recovery codes after verifying password (#380).
    """
    user_id = flask_session.get("user_id")
    user = get_user_by_id(user_id) if user_id else None
    if not user:
        flash("Authentication required.", "error")
        return redirect(url_for("login"))

    if not bool(user.get("two_factor_enabled", 0)):
        flash("Two-factor authentication must be enabled before generating recovery codes.", "warning")
        return redirect(url_for("two_factor_settings"))

    password = request.form.get("password") or ""
    if not check_password_hash(user["password_hash"], password):
        flash("Incorrect password. Recovery codes could not be regenerated.", "error")
        return redirect(url_for("two_factor_settings"))

    new_raw_codes = generate_backup_codes(8)
    new_hashed_codes = [hash_backup_code(c) for c in new_raw_codes]
    update_user_backup_codes(user_id, new_hashed_codes)
    _log_2fa_security_event(user_id, "Regenerated emergency two-factor backup recovery codes.", status="Success")

    return render_template(
        "two_factor_recovery_codes.html",
        backup_codes=new_raw_codes
    )


@auth_bp.route("/account/recovery-codes", methods=["GET"])
def account_recovery_codes_dashboard():
    """
    Displays the user's account recovery codes dashboard with status and generation history (#406).
    """
    user_id = flask_session.get("user_id")
    user = get_user_by_id(user_id) if user_id else None
    if not user:
        flash("Authentication required to access recovery codes.", "error")
        return redirect(url_for("login"))

    from utils.recovery_code_service import recovery_code_service
    status = recovery_code_service.get_recovery_codes_status(user_id)

    return render_template(
        "account_recovery_codes_dashboard.html",
        user=user,
        status=status
    )


@auth_bp.route("/account/recovery-codes/generate", methods=["POST"])
def generate_account_recovery_codes():
    """
    Generates a fresh set of one-time account recovery codes after verifying password (#406).
    Invalidates any existing recovery codes and displays plaintext codes strictly once.
    """
    user_id = flask_session.get("user_id")
    user = get_user_by_id(user_id) if user_id else None
    if not user:
        flash("Authentication required to generate recovery codes.", "error")
        return redirect(url_for("login"))

    password = request.form.get("password") or ""
    if not check_password_hash(user["password_hash"], password):
        flash("Incorrect password. Recovery codes were not generated.", "error")
        return redirect(url_for("account_recovery_codes_dashboard"))

    from utils.recovery_code_service import recovery_code_service
    code_set = recovery_code_service.generate_new_code_set(user_id, count=10)

    # Store ephemeral plaintext codes in session strictly for the download route or immediate view
    flask_session["ephemeral_recovery_codes"] = code_set["recovery_codes"]
    flask_session["ephemeral_recovery_user_email"] = user["email"]

    return render_template(
        "account_recovery_codes_generated.html",
        recovery_codes=code_set["recovery_codes"]
    )


@auth_bp.route("/account/recovery-codes/download", methods=["GET"])
def download_account_recovery_codes():
    """
    Streams a downloadable .txt file of newly generated recovery codes (#406).
    Codes are only available immediately following generation.
    """
    user_id = flask_session.get("user_id")
    user = get_user_by_id(user_id) if user_id else None
    if not user:
        flash("Authentication required.", "error")
        return redirect(url_for("login"))

    codes = flask_session.get("ephemeral_recovery_codes")
    email = flask_session.get("ephemeral_recovery_user_email") or user.get("email", "user")

    if not codes:
        flash("No recovery codes available for download. Codes are only downloadable immediately upon generation.", "warning")
        return redirect(url_for("account_recovery_codes_dashboard"))

    from utils.recovery_code_service import recovery_code_service
    download_text = recovery_code_service.generate_download_text(email, codes)

    response = Response(download_text, mimetype="text/plain; charset=utf-8")
    response.headers["Content-Disposition"] = "attachment; filename=placement-account-recovery-codes.txt"
    return response


@auth_bp.route("/api/account/recovery-codes/status", methods=["GET"])
def api_recovery_codes_status():
    """
    API endpoint returning recovery codes metadata (remaining count, status) (#406).
    """
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    from utils.recovery_code_service import recovery_code_service
    status = recovery_code_service.get_recovery_codes_status(user_id)
    return jsonify({"success": True, "status": status}), 200


@auth_bp.route("/api/account/recovery-codes/generate", methods=["POST"])
def api_generate_recovery_codes():
    """
    API endpoint to generate a new set of recovery codes after password authentication (#406).
    """
    user_id = flask_session.get("user_id")
    user = get_user_by_id(user_id) if user_id else None
    if not user:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    payload = request.get_json(silent=True) or request.form
    password = payload.get("password") or ""

    if not check_password_hash(user["password_hash"], password):
        return jsonify({"success": False, "error": "Incorrect account password"}), 403

    from utils.recovery_code_service import recovery_code_service
    code_set = recovery_code_service.generate_new_code_set(user_id, count=10)

    # Ephemeral session storage for download
    flask_session["ephemeral_recovery_codes"] = code_set["recovery_codes"]
    flask_session["ephemeral_recovery_user_email"] = user["email"]

    return jsonify({
        "success": True,
        "message": "New recovery codes generated. Existing codes have been invalidated.",
        "batch_id": code_set["batch_id"],
        "total_count": code_set["total_count"],
        "recovery_codes": code_set["recovery_codes"]
    }), 201


@auth_bp.route("/api/account/recovery-codes/verify", methods=["POST"])
def api_verify_recovery_code():
    """
    API endpoint to verify and consume a recovery code (#406).
    """
    payload = request.get_json(silent=True) or request.form
    user_id = flask_session.get("2fa_pending_user_id") or flask_session.get("user_id") or payload.get("user_id")
    code = payload.get("code") or ""

    if not user_id or not code:
        return jsonify({"success": False, "error": "user_id and code are required"}), 400

    from utils.recovery_code_service import recovery_code_service
    is_valid, msg = recovery_code_service.verify_and_consume_code(user_id, code)

    if not is_valid:
        return jsonify({"success": False, "error": msg}), 400

    return jsonify({"success": True, "message": msg}), 200


@auth_bp.route("/profile", methods=["GET", "POST"])
def profile_view():
    """
    Renders candidate student profile, completion tracker, and active sessions (#199, #473).
    """
    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        college_raw = request.form.get("college", "").strip()
        other_college = request.form.get("other_college", "").strip()
        phone = request.form.get("phone", "").strip()
        department_raw = request.form.get("department", "").strip()
        other_department = request.form.get("other_department", "").strip()

        from utils.vocabulary_service import (
            normalize_branch,
            normalize_college,
            submit_vocabulary_moderation,
        )

        college_candidate = other_college if college_raw.lower() in ("other", "__other__") else college_raw
        college_norm = normalize_college(college_candidate)
        if college_norm["matched"]:
            college = college_norm["canonical"]
        else:
            college = college_candidate
            if college_candidate:
                submit_vocabulary_moderation("college", college_candidate, submitted_by=student_id)

        dept_candidate = other_department if department_raw.lower() in ("other", "__other__") else department_raw
        dept_norm = normalize_branch(dept_candidate)
        if dept_norm["matched"]:
            department = dept_norm["canonical"]
        else:
            department = dept_candidate
            if dept_candidate:
                submit_vocabulary_moderation("branch", dept_candidate, submitted_by=student_id)
        grad_year_raw = request.form.get("grad_year", "").strip()
        cgpa_raw = request.form.get("cgpa", "").strip()
        grade_value_raw = request.form.get("grade_value", "").strip()
        grade_scale_raw = request.form.get("grade_scale", "cgpa_10").strip()
        cgpa_multiplier_raw = request.form.get("cgpa_multiplier", "").strip()
        backlogs_raw = request.form.get("backlogs", "").strip()
        target_role = request.form.get("target_role", "").strip()
        target_company = request.form.get("target_company", "").strip()
        skills_raw = request.form.get("skills", "").strip()
        linkedin_url = request.form.get("linkedin_url", "").strip()
        github_url = request.form.get("github_url", "").strip()

        # Check email domain restriction (#654)
        if email and not is_email_domain_allowed(email):
            flash(get_email_domain_error_message(), "error")
            return redirect("/profile")

        try:
            grad_year = int(grad_year_raw) if grad_year_raw else None
        except ValueError:
            grad_year = None

        from utils.grade_converter_service import (
            DEFAULT_CGPA_MULTIPLIER,
            GradeConversionError,
            convert_grade,
            normalize_scale_key,
            validate_multiplier,
        )

        grade_value = None
        grade_scale = "cgpa_10"
        cgpa_multiplier = DEFAULT_CGPA_MULTIPLIER
        cgpa = None

        try:
            grade_scale = normalize_scale_key(grade_scale_raw)
            cgpa_multiplier = validate_multiplier(cgpa_multiplier_raw or DEFAULT_CGPA_MULTIPLIER)
        except GradeConversionError as g_err:
            flash(str(g_err), "error")
            return redirect("/profile")

        score_str = grade_value_raw if grade_value_raw else cgpa_raw
        if score_str:
            try:
                conv = convert_grade(score_str, from_scale=grade_scale, multiplier=cgpa_multiplier)
                grade_value = conv["input_value"]
                cgpa = conv["converted"]["cgpa_10"]
            except GradeConversionError as g_err:
                flash(str(g_err), "error")
                return redirect("/profile")

        try:
            backlogs = int(backlogs_raw) if backlogs_raw else 0
            if backlogs < 0:
                flash("Active backlogs cannot be negative.", "error")
                return redirect("/profile")
        except ValueError:
            backlogs = 0

        skills = [s.strip() for s in skills_raw.split(",") if s.strip()] if skills_raw else []

        save_student_profile(
            student_id=student_id,
            full_name=full_name,
            email=email,
            phone=phone,
            department=department,
            grad_year=grad_year,
            cgpa=cgpa,
            backlogs=backlogs,
            target_role=target_role,
            target_company=target_company,
            skills=skills,
            linkedin_url=linkedin_url,
            github_url=github_url,
            college=college,
            grade_value=grade_value,
            grade_scale=grade_scale,
            cgpa_multiplier=cgpa_multiplier,
        )
        degree_track_choice = request.form.get("degree_track", "__omit__")
        if degree_track_choice != "__omit__":
            try:
                from utils.degree_tracks_service import set_student_degree_track
                saved_deg = set_student_degree_track(student_id, degree_track_choice)
                if saved_deg:
                    flask_session["active_degree_track"] = saved_deg["id"]
                else:
                    flask_session.pop("active_degree_track", None)
            except Exception as deg_err:
                logger.warning(f"Ignoring invalid degree track selection: {deg_err}")
        flash("Profile information updated successfully!", "success")
        return redirect("/profile")

    completion_info = calculate_profile_completion(student_id=student_id)
    skills_csv = ", ".join(completion_info["profile"].get("skills", []))

    # Fetch active sessions for the signed-in user (#473)
    user_id = flask_session.get("user_id") or student_id
    timeout_seconds = current_app.config.get("SESSION_TIMEOUT_SECONDS", getattr(config, "SESSION_TIMEOUT_SECONDS", 1800))
    session_rows = get_active_auth_sessions(user_id, timeout_seconds)
    current_session_id = flask_session.get("auth_session_id")
    sessions = []
    for session_row in session_rows:
        session_item = dict(session_row)
        session_item["is_current"] = (session_item["id"] == current_session_id)
        session_item["created_display"] = _format_session_timestamp(session_item.get("created_at"))
        session_item["last_seen_display"] = _format_session_timestamp(session_item.get("last_seen_at"))
        sessions.append(session_item)

    helped_students_count = get_contributor_helped_students_count(student_id)

    from utils.skill_quiz_service import (
        build_verified_skill_lookup,
        get_verified_badge_for_skill,
        get_verified_skills_for_student,
    )

    verified_skills = get_verified_skills_for_student(student_id)
    verified_lookup = build_verified_skill_lookup(student_id)
    claimed_skills_status = [
        {
            "name": s,
            "verified": get_verified_badge_for_skill(s, verified_lookup),
        }
        for s in completion_info["profile"].get("skills", [])
    ]

    from utils.grade_converter_service import (
        DEFAULT_CGPA_MULTIPLIER,
        SUPPORTED_SCALES,
        format_profile_grade_summary,
    )

    grade_conversion = format_profile_grade_summary(completion_info["profile"])

    try:
        from utils.achievement_badge_service import get_student_badges_summary
        badge_summary = get_student_badges_summary(student_id, evaluate=True)
    except Exception:
        badge_summary = {"earned_count": 0, "total_badges": 0, "public_count": 0, "badges": []}

    try:
        from utils.coding_profile_service import (
            build_coding_profile_snapshot,
            get_student_coding_handles,
        )
        coding_handles = get_student_coding_handles(student_id)
        force_coding_refresh = request.args.get("refresh_coding", "").strip() in ("1", "true", "yes")
        coding_profile_snapshot = build_coding_profile_snapshot(
            coding_handles,
            force_refresh=force_coding_refresh,
        )
    except Exception:
        coding_handles = {"leetcode": "", "codeforces": ""}
        coding_profile_snapshot = {
            "configured": False,
            "has_valid_profiles": False,
            "total_solved": 0,
            "difficulty_split": {"easy": 0, "medium": 0, "hard": 0},
            "platforms": [],
            "errors": [],
            "public_data_only": True,
        }

    is_authenticated_student = bool(
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
    )
    invite_summary = None
    if is_authenticated_student:
        try:
            from utils.student_referral_invite_service import get_student_invite_summary
            invite_summary = get_student_invite_summary(
                student_id,
                base_url=request.host_url.rstrip("/"),
            )
        except Exception as inv_err:
            logger.warning(f"Error loading student invite link summary: {inv_err}")

    try:
        from utils.skill_endorsements_service import get_student_endorsement_dashboard
        endorsement_dashboard = get_student_endorsement_dashboard(
            student_id,
            base_url=request.host_url.rstrip("/"),
        )
    except Exception as end_err:
        logger.warning(f"Error loading student skill endorsements: {end_err}")
        endorsement_dashboard = {
            "links": [],
            "approved": [],
            "pending": [],
            "hidden": [],
            "visible_count": 0,
            "allowed_relationships": [],
            "verification_source": "peer_teacher_endorsement",
            "separate_from_quiz": True,
        }
        from utils.degree_tracks_service import (
            load_degree_tracks_catalog,
            resolve_degree_context,
        )
        degree_tracks_catalog = load_degree_tracks_catalog()
        selected_degree_track = resolve_degree_context(
            student_id,
            session_store=flask_session,
        )
    except Exception as deg_load_err:
        logger.warning(f"Error loading degree tracks context: {deg_load_err}")
        degree_tracks_catalog = {"tracks": [], "last_reviewed": ""}
        selected_degree_track = None

    try:
        from utils.practice_question_history_service import (
            get_student_practice_question_history_summary,
        )
        practice_history_summary = get_student_practice_question_history_summary(student_id)
    except Exception as pq_err:
        logger.warning(f"Error loading practice question history summary: {pq_err}")
        practice_history_summary = {
            "student_id": student_id,
            "exclude_recent_sessions": 3,
            "total_exposures": 0,
            "unique_questions": 0,
            "total_sessions": 0,
            "scopes": [],
        }
    benchmark_opted_in = True
    try:
        from utils.role_score_benchmark_service import is_student_benchmark_opted_in
        benchmark_opted_in = is_student_benchmark_opted_in(student_id)
    except Exception:
        benchmark_opted_in = True

    return render_template(
        "profile.html",
        benchmark_opted_in=benchmark_opted_in,
        completion=completion_info,
        profile=completion_info["profile"],
        skills_csv=skills_csv,
        verified_skills=verified_skills,
        claimed_skills_status=claimed_skills_status,
        student_id=student_id,
        sessions=sessions,
        current_session_id=current_session_id,
        helped_students_count=helped_students_count,
        grade_conversion=grade_conversion,
        grade_scales=SUPPORTED_SCALES,
        default_cgpa_multiplier=DEFAULT_CGPA_MULTIPLIER,
        badge_summary=badge_summary,
        coding_handles=coding_handles,
        coding_profile_snapshot=coding_profile_snapshot,
        invite_summary=invite_summary,
        endorsement_dashboard=endorsement_dashboard,
        degree_tracks=degree_tracks_catalog.get("tracks", []),
        selected_degree_track=selected_degree_track,
        practice_history_summary=practice_history_summary,
    )


@auth_bp.route("/api/profile/invite-link", methods=["GET"])
def api_student_invite_link():
    """Return signed-in student's stable personal invite link and signup count (zero PII) (#2223)."""
    uid = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
    )
    if not uid:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    from utils.student_referral_invite_service import get_student_invite_summary

    summary = get_student_invite_summary(
        str(uid),
        base_url=request.host_url.rstrip("/"),
    )
    return jsonify({"success": True, **summary}), 200


@auth_bp.route("/profile/coding-handles", methods=["POST"])
def profile_save_coding_handles_view():
    """Save public coding platform usernames for the signed-in student (#1941)."""
    from utils.coding_profile_service import save_student_coding_handles

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )
    lc_user = request.form.get("leetcode_username", "").strip()
    cf_user = request.form.get("codeforces_username", "").strip()
    save_student_coding_handles(
        student_id,
        leetcode_username=lc_user,
        codeforces_username=cf_user,
    )
    flash("Public coding profile usernames updated.", "success")
    return redirect("/profile?refresh_coding=1")


@auth_bp.route("/api/coding-profile/snapshot", methods=["GET", "POST"])
def api_coding_profile_snapshot():
    """Return cached public coding profile snapshot for LeetCode and Codeforces (#1941)."""
    from utils.coding_profile_service import (
        build_coding_profile_snapshot,
        get_student_coding_handles,
        save_student_coding_handles,
    )

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        handles = save_student_coding_handles(
            student_id,
            leetcode_username=payload.get("leetcode_username"),
            codeforces_username=payload.get("codeforces_username"),
        )
        force_refresh = bool(payload.get("force_refresh", True))
    else:
        handles = get_student_coding_handles(student_id)
        if request.args.get("leetcode"):
            handles["leetcode"] = request.args.get("leetcode", "").strip()
        if request.args.get("codeforces"):
            handles["codeforces"] = request.args.get("codeforces", "").strip()
        force_refresh = request.args.get("refresh", "").strip().lower() in ("1", "true", "yes")

    snapshot = build_coding_profile_snapshot(handles, force_refresh=force_refresh)
    return jsonify({"success": True, "handles": handles, "snapshot": snapshot}), 200


@auth_bp.route("/api/profile/completion", methods=["GET"])
def api_profile_completion():
    """
    REST API endpoint returning candidate profile completion percentage and checklist (#199).
    """
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )
    data = calculate_profile_completion(student_id=student_id)
    helped_students_count = get_contributor_helped_students_count(student_id)
    data["helped_students_count"] = helped_students_count
    return jsonify({
        "status": "success",
        "data": data,
        "helped_students_count": helped_students_count,
    }), 200


@auth_bp.route("/api/badges", methods=["GET"])
def api_get_student_badges():
    """Return all milestone achievement badges and earned status for the current student (#1222)."""
    from utils.achievement_badge_service import get_student_badges_summary

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )
    summary = get_student_badges_summary(str(student_id), evaluate=True)
    return jsonify({"success": True, **summary}), 200


@auth_bp.route("/api/badges/visibility", methods=["POST"])
def api_toggle_badge_visibility():
    """Toggle whether an earned milestone badge is showcased on the public portfolio (#1222)."""
    from utils.achievement_badge_service import set_badge_public_visibility

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )
    data = request.get_json(silent=True) or request.form or {}
    badge_id = str(data.get("badge_id") or "").strip()
    if not badge_id:
        return jsonify({"success": False, "error": "badge_id is required."}), 400

    raw_public = data.get("is_public", True)
    if isinstance(raw_public, str):
        is_public = raw_public.strip().lower() in ("1", "true", "yes", "on")
    else:
        is_public = bool(raw_public)

    try:
        res = set_badge_public_visibility(str(student_id), badge_id, is_public)
        return jsonify(res), 200
    except LookupError as exc:
        return jsonify({"success": False, "error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@auth_bp.route("/account/sessions", methods=["GET"])
def account_sessions():
    """Show the signed-in user's active sessions with privacy-conscious details (#473)."""
    user_id = flask_session.get("user_id")
    session_rows = get_active_auth_sessions(
        user_id,
        current_app.config.get("SESSION_TIMEOUT_SECONDS", getattr(config, "SESSION_TIMEOUT_SECONDS", 1800)),
    )
    current_session_id = flask_session.get("auth_session_id")
    sessions = []
    for session_row in session_rows:
        session_item = dict(session_row)
        session_item["is_current"] = session_item["id"] == current_session_id
        session_item["created_display"] = _format_session_timestamp(session_item.get("created_at"))
        session_item["last_seen_display"] = _format_session_timestamp(session_item.get("last_seen_at"))
        sessions.append(session_item)
    return render_template("account_sessions.html", sessions=sessions)


@auth_bp.route("/account/sessions/revoke", methods=["POST"])
def revoke_account_session():
    """Revoke one of the current user's sessions, including the current session (#473)."""
    user_id = flask_session.get("user_id")
    data = request.get_json(silent=True) if request.is_json else request.form
    session_id = (data.get("session_id") or "").strip()
    next_url = resolve_user_redirect(
        request.form.get("next"),
        request.referrer,
        default_url=url_for("account_sessions"),
        unsafe_fallback_url=url_for("index"),
    )
    current_session_id = flask_session.get("auth_session_id")
    is_json = request.is_json or "application/json" in request.headers.get("Accept", "")

    if not session_id or not revoke_auth_session(user_id, session_id):
        if is_json:
            return jsonify({"status": "error", "success": False, "error": "That session is no longer active."}), 404
        flash("That session is no longer active.", "warning")
        return redirect(next_url)

    if session_id == current_session_id:
        flask_session.clear()
        if is_json:
            return jsonify({"status": "success", "success": True, "is_current": True, "message": "This session has been revoked. Please sign in again."}), 200
        flash("This session has been revoked. Please sign in again.", "success")
        return redirect(url_for("login"))

    if is_json:
        return jsonify({"status": "success", "success": True, "is_current": False, "message": "The selected session was revoked."}), 200
    flash("The selected session was revoked.", "success")
    return redirect(next_url)


@auth_bp.route("/account/sessions/revoke-others", methods=["POST"])
def revoke_other_account_sessions():
    """Revoke every active session except the session making this request (#473)."""
    user_id = flask_session.get("user_id")
    next_url = resolve_user_redirect(
        request.form.get("next"),
        request.referrer,
        default_url=url_for("account_sessions"),
        unsafe_fallback_url=url_for("index"),
    )
    current_session_id = flask_session.get("auth_session_id")
    revoked_count = revoke_other_auth_sessions(user_id, current_session_id)
    is_json = request.is_json or "application/json" in request.headers.get("Accept", "")

    if is_json:
        return jsonify({
            "status": "success",
            "success": True,
            "revoked_count": revoked_count,
            "message": f"Signed out of {revoked_count} other device{'s' if revoked_count != 1 else ''}."
        }), 200

    flash(
        f"Signed out of {revoked_count} other device{'s' if revoked_count != 1 else ''}.",
        "success",
    )
    return redirect(next_url)


@auth_bp.route("/account/change-password", methods=["POST"])
def account_change_password():
    """Change the authenticated user's password and revoke all other sessions (#473)."""
    user_id = flask_session.get("user_id")
    is_json = request.is_json or "application/json" in request.headers.get("Accept", "")
    if not user_id:
        if is_json:
            return jsonify({"status": "error", "success": False, "error": "Authentication required."}), 401
        flash("Please log in to change your password.", "error")
        return redirect(url_for("login"))

    data = request.get_json(silent=True) if request.is_json else request.form
    current_password = data.get("current_password", "")
    new_password = data.get("new_password", "")
    confirm_password = data.get("confirm_password", "")
    next_url = resolve_user_redirect(
        request.form.get("next"),
        request.referrer,
        default_url=url_for("profile_view"),
        unsafe_fallback_url=url_for("index"),
    )

    user = get_user_by_id(user_id)
    if not user:
        if is_json:
            return jsonify({"status": "error", "success": False, "error": "User account not found."}), 404
        flash("User account not found.", "error")
        return redirect(url_for("login"))

    if not current_password or not new_password or not confirm_password:
        msg = "All password fields are required."
        if is_json:
            return jsonify({"status": "error", "success": False, "error": msg}), 400
        flash(msg, "error")
        return redirect(next_url)

    if not check_password_hash(user.get("password_hash", ""), current_password):
        msg = "Current password is incorrect."
        if is_json:
            return jsonify({"status": "error", "success": False, "error": msg}), 400
        flash(msg, "error")
        return redirect(next_url)

    valid, pwd_err = validate_password_security(
        new_password,
        email=user.get("email"),
        name=user.get("name"),
    )
    if not valid:
        if is_json:
            return jsonify({"status": "error", "success": False, "error": pwd_err}), 400
        flash(pwd_err, "error")
        return redirect(next_url)

    if new_password != confirm_password:
        msg = "New passwords do not match."
        if is_json:
            return jsonify({"status": "error", "success": False, "error": msg}), 400
        flash(msg, "error")
        return redirect(next_url)

    new_hash = generate_password_hash(new_password)
    current_session_id = flask_session.get("auth_session_id")
    changed = change_user_password(user_id, new_hash, keep_session_id=current_session_id)
    if changed:
        msg = "Password updated successfully. All other active sessions have been signed out."
        if is_json:
            return jsonify({"status": "success", "success": True, "message": msg}), 200
        flash(msg, "success")
    else:
        msg = "Failed to update password. Please try again."
        if is_json:
            return jsonify({"status": "error", "success": False, "error": msg}), 500
        flash(msg, "error")
    return redirect(next_url)


@auth_bp.route("/api/account/sessions", methods=["GET"])
def api_get_account_sessions():
    """Returns the authenticated user's active sessions in JSON (#473)."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"status": "error", "success": False, "error": "unauthorized"}), 401

    timeout_seconds = current_app.config.get("SESSION_TIMEOUT_SECONDS", getattr(config, "SESSION_TIMEOUT_SECONDS", 1800))
    session_rows = get_active_auth_sessions(user_id, timeout_seconds)
    current_session_id = flask_session.get("auth_session_id")
    sessions = []
    for s in session_rows:
        item = dict(s)
        item["is_current"] = (item["id"] == current_session_id)
        item["created_display"] = _format_session_timestamp(item.get("created_at"))
        item["last_seen_display"] = _format_session_timestamp(item.get("last_seen_at"))
        sessions.append(item)

    return jsonify({"status": "success", "success": True, "sessions": sessions}), 200


@auth_bp.route("/account/delete", methods=["GET", "POST"])
def delete_account():
    """Render and process the GDPR-style account deletion confirmation page."""
    student_id = flask_session.get("user_id") or request.args.get("student_id") or "default_student"
    if not student_id or student_id.strip() == "":
        flash("Authentication required.", "error")
        return redirect(url_for("login"))

    manifest = get_user_data_export_manifest(student_id)

    if request.method == "POST":
        confirm_phrase = (request.form.get("confirm_phrase") or "").strip()
        password = request.form.get("password") or ""

        if confirm_phrase != "DELETE MY ACCOUNT":
            flash("Please type 'DELETE MY ACCOUNT' exactly as shown.", "error")
            return render_template("delete_account.html", manifest=manifest)

        user = get_user_by_id(student_id)
        password_hash = user.get("password_hash") if user else None
        if user is None or not password_hash or not check_password_hash(password_hash, password):
            flash("Incorrect password.", "error")
            return render_template("delete_account.html", manifest=manifest)

        result = delete_user_account_and_personal_data(student_id)
        flask_session.clear()
        flash(f"Your account and {result.get('total_deleted', 0)} associated data records have been permanently removed.", "success")
        return redirect(url_for("index"))

    return render_template("delete_account.html", manifest=manifest)


def _resolve_authenticated_export_user_id() -> Optional[str]:
    """Return ONLY the signed-in user's ID from session; never trust query parameters."""
    raw_uid = (
        flask_session.get("user_id")
        or (flask_session.get("user") or {}).get("id")
        or flask_session.get("student_id")
    )
    uid = str(raw_uid).strip() if raw_uid is not None else ""
    return uid or None


@auth_bp.route("/api/account/export-manifest")
def api_account_export_manifest():
    """Return the signed-in student's GDPR export manifest for auditing and deletion review."""
    student_id = _resolve_authenticated_export_user_id()
    if not student_id:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    manifest = get_user_data_export_manifest(student_id)
    return jsonify({"status": "success", "student_id": student_id, "manifest": manifest})


@auth_bp.route("/api/student/data-export/manifest", methods=["GET"])
def api_student_data_export_manifest():
    """
    Returns a summary manifest of all placement records, applications, notes,
    and analyses owned by the authenticated student (#258, #469, #1811).
    """
    student_id = _resolve_authenticated_export_user_id()
    if not student_id:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    try:
        manifest = build_student_data_export_manifest(student_id)
        return jsonify({
            "status": "success",
            "manifest": manifest
        }), 200
    except Exception as e:
        logger.error(f"Error compiling student data manifest: {e}")
        return jsonify({"status": "error", "message": "Failed to compile personal data manifest."}), 500


@auth_bp.route("/api/student/data-export/download", methods=["GET"])
@auth_bp.route("/profile/download-data", methods=["GET"])
def api_student_data_export_download():
    """
    Generates and streams a downloadable data export (JSON or ZIP) containing all personal
    placement preparation data, strictly sanitized of passwords, hashes, and tokens (#469, #1811).
    Generated on demand and streamed directly without writing to server disk.
    """
    student_id = _resolve_authenticated_export_user_id()
    if not student_id:
        return jsonify({"status": "error", "message": "Authentication required."}), 401

    default_format = "json" if request.path.rstrip("/") == "/profile/download-data" else "zip"
    export_format = (request.args.get("format") or default_format).strip().lower()
    safe_sid = re.sub(r"[^A-Za-z0-9_.-]+", "_", student_id) or "student"

    from utils.utc_datetime import utc_now

    timestamp = utc_now().strftime("%Y%m%d_%H%M%S")

    try:
        if export_format == "json":
            filename = f"placement_data_export_{safe_sid}_{timestamp}.json"
            return Response(
                stream_with_context(stream_student_data_json_chunks(student_id)),
                mimetype="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="{filename}"',
                    "Cache-Control": "no-cache, no-store, must-revalidate",
                    "Pragma": "no-cache",
                    "Expires": "0"
                }
            )
        else:
            # Default ZIP package for /api/student/data-export/download when format omitted
            zip_buffer = generate_student_data_zip_package(student_id)
            filename = f"placement_data_export_{safe_sid}_{timestamp}.zip"
            return send_file(
                zip_buffer,
                mimetype="application/zip",
                as_attachment=True,
                download_name=filename
            )
    except Exception as e:
        logger.error(f"Error building student data export: {e}")
        return jsonify({"status": "error", "message": "Failed to generate personal data download package."}), 500


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
@rate_limit(max_requests=5, window_seconds=900, scope="forgot_password", is_api=False)
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()

        is_valid_captcha, captcha_error = verify_captcha(request, form_type="forgot_password", identifier=email)
        if not is_valid_captcha:
            flash(captcha_error, "error")
            return render_template("forgot_password.html")

        # Always show the same response to prevent email enumeration
        generic_message = (
            "If an account with that email exists, "
            "a password reset link has been sent."
        )

        if not email:
            flash(generic_message, "success")
            return redirect(url_for("forgot_password"))

        if not is_email_domain_allowed(email):
            flash(get_email_domain_error_message(), "error")
            return render_template("forgot_password.html")

        user = get_user_by_email(email)

        if user:
            # Generate a cryptographically secure random token
            raw_token = secrets.token_urlsafe(32)

            # Store only the SHA-256 hash of the token
            token_hash = hashlib.sha256(
                raw_token.encode("utf-8")
            ).hexdigest()

            # Token expires after 30 minutes
            expires_at = int(time.time()) + 1800

            token_created = create_password_reset_token(
                user_id=user["id"],
                token_hash=token_hash,
                expires_at=expires_at
            )

            if token_created:
                reset_path = url_for("reset_password", token=raw_token, _external=False)
                reset_url = build_external_url(reset_path)
                try:
                    email_sent = email_service.send_password_reset_email(
                            recipient_email=user["email"],
                            reset_url=reset_url,
                            student_name=user["name"]
                        )

                    if not email_sent:
                            invalidate_password_reset_token(token_hash)

                except Exception:
                    invalidate_password_reset_token(token_hash)
                    logger.exception("Failed to send password reset email")
        flash(generic_message, "success")
        return redirect(url_for("forgot_password"))

    return render_template("forgot_password.html")


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
@rate_limit(max_requests=10, window_seconds=900, scope="reset_password", is_api=False)
def reset_password(token):
    # Hash the token received from the reset URL
    token_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()

    # Reject invalid, expired, or already-used tokens
    reset_record = get_valid_password_reset_token(token_hash)

    if not reset_record:
        flash(
            "This password reset link is invalid or has expired. "
            "Please request a new one.",
            "error"
        )
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        new_password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not new_password or not confirm_password:
            flash("Both password fields are required.", "error")
            return render_template("reset_password.html", token=token)

        if new_password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("reset_password.html", token=token)

        user = get_user_by_id(reset_record.get("user_id")) if reset_record else None
        valid, pwd_err = validate_password_security(
            new_password,
            email=user.get("email") if user else None,
            name=user.get("name") if user else None,
        )
        if not valid:
            flash(pwd_err, "error")
            return render_template("reset_password.html", token=token)

        # Hash the new password before storing it
        new_password_hash = generate_password_hash(new_password)

        success = reset_user_password(
            token_hash=token_hash,
            new_password_hash=new_password_hash
        )

        if not success:
            flash(
                "This password reset link is invalid or has expired. "
                "Please request a new one.",
                "error"
            )
            return redirect(url_for("forgot_password"))

        flash(
            "Your password has been reset successfully. Please log in.",
            "success"
        )
        return redirect(url_for("login"))

    return render_template("reset_password.html", token=token)


@auth_bp.route("/invite/accept/<token>", methods=["GET"])
def accept_invite_view(token: str):
    """Deep-link shortcut for student invitation acceptance (#690)."""
    return redirect(url_for("register", invite_token=token))


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    invite_token = (
        request.form.get("invite_token")
        if request.method == "POST"
        else request.args.get("invite_token")
    )
    invite_token = (invite_token or "").strip()
    ref_code = (
        request.form.get("ref")
        if request.method == "POST"
        else request.args.get("ref")
    )
    ref_code = (ref_code or "").strip()
    invited_info = None

    if invite_token:
        from utils.student_invitation_service import verify_invitation_token
        token_check = verify_invitation_token(invite_token)
        if not token_check.get("valid"):
            flash(token_check.get("error", "Invalid or expired invitation link."), "error")
        else:
            invited_info = token_check.get("invitation")

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        college = request.form.get("college", "").strip()

        # If registered via invite, re-verify token
        if invite_token:
            from utils.student_invitation_service import verify_invitation_token
            token_check = verify_invitation_token(invite_token)
            if not token_check.get("valid"):
                flash(token_check.get("error", "This invitation link is no longer valid."), "error")
                return render_template(
                    "register.html",
                    name=name,
                    email=email,
                    college=college,
                    invite_token=invite_token,
                    ref_code=ref_code,
                )
            invited_info = token_check.get("invitation")

        is_valid_captcha, captcha_error = verify_captcha(request, form_type="register", identifier=email)
        if not is_valid_captcha:
            flash(captcha_error, "error")
            return render_template(
                "register.html",
                name=name,
                email=email,
                college=college,
                invite_token=invite_token,
                invited_info=invited_info,
                ref_code=ref_code,
            )

        if not name or not email or not password:
            flash("All fields are required.", "error")
            return render_template(
                "register.html",
                name=name,
                email=email,
                college=college,
                invite_token=invite_token,
                invited_info=invited_info,
                ref_code=ref_code,
            )

        if not is_email_domain_allowed(email):
            flash(get_email_domain_error_message(), "error")
            return render_template(
                "register.html",
                name=name,
                email=email,
                college=college,
                invite_token=invite_token,
                invited_info=invited_info,
                ref_code=ref_code,
            )

        valid, pwd_err = validate_password_security(password, email=email, name=name)
        if not valid:
            flash(pwd_err, "error")
            return render_template(
                "register.html",
                name=name,
                email=email,
                college=college,
                invite_token=invite_token,
                invited_info=invited_info,
                ref_code=ref_code,
            )

        from utils.terms_service import (
            get_current_terms_version,
            has_terms_acceptance_in_request,
            record_terms_acceptance,
        )

        if not has_terms_acceptance_in_request(request):
            flash("Please agree to the Terms of Service before creating an account.", "error")
            return render_template(
                "register.html",
                name=name,
                email=email,
                college=college,
                invite_token=invite_token,
                invited_info=invited_info,
                ref_code=ref_code,
            ), 400

        password_hash = generate_password_hash(password)
        user_id = str(uuid.uuid4())
        terms_version = get_current_terms_version()
        accepted_ts = datetime.now(timezone.utc).isoformat()

        try:
            created = create_user(
                user_id,
                name,
                email,
                password_hash,
                terms_version_accepted=terms_version,
                terms_accepted_at=accepted_ts,
            )
        except Exception as create_err:
            logger.error("Account creation failed for %s: %s", email, create_err)
            flash("We could not create your account because the database is temporarily unavailable. Please try again shortly.", "error")
            return redirect(url_for("register"))

        if not created:
            flash("An account with this email already exists.", "error")
            return render_template(
                "register.html",
                name=name,
                email=email,
                college=college,
                invite_token=invite_token,
                invited_info=invited_info,
                ref_code=ref_code,
            )

        try:
            record_terms_acceptance(
                user_id=user_id,
                terms_version=terms_version,
                source="registration",
            )
        except Exception as terms_err:
            # create_user already stores the accepted terms; the audit record is
            # supplemental and must not turn a successful account creation into 500.
            logger.warning(
                "Could not record terms acceptance audit for user %s: %s",
                user_id,
                terms_err,
            )

        # Record privacy-safe classmate invite signup count once per new account (#2223)
        if ref_code:
            try:
                from utils.student_referral_invite_service import record_referral_signup
                record_referral_signup(
                    ref_code,
                    user_id,
                    new_email=email,
                    active_session_student_id=str(flask_session.get("user_id") or ""),
                )
            except Exception as ref_err:
                logger.warning(f"Could not record classmate referral signup: {ref_err}")

        # Consume single-use invitation token (#690)
        if invite_token and invited_info:
            try:
                from utils.student_invitation_service import accept_invitation_token
                accept_invitation_token(
                    invite_token,
                    registered_user_id=user_id,
                    ip_address=request.remote_addr,
                )
            except Exception as invite_err:
                logger.warning(
                    "Could not consume invitation token for user %s: %s",
                    user_id,
                    invite_err,
                )

        # Initialize student profile with optional college (#654, #1149)
        if college:
            try:
                from utils.vocabulary_service import normalize_college, submit_vocabulary_moderation

                reg_col_norm = normalize_college(college)
                if reg_col_norm["matched"]:
                    college = reg_col_norm["canonical"]
                else:
                    submit_vocabulary_moderation("college", college, submitted_by=user_id)
            except Exception as college_err:
                logger.warning(
                    "Could not normalize or moderate college for user %s: %s",
                    user_id,
                    college_err,
                )

        try:
            save_student_profile(
                student_id=user_id,
                full_name=name,
                email=email,
                college=college if college else None,
            )
        except Exception as profile_err:
            logger.warning(
                "Could not initialize student profile for user %s: %s",
                user_id,
                profile_err,
            )

        # Enroll batch profile if specified on invitation (#690, #514)
        if invited_info and (invited_info.get("branch") or invited_info.get("graduation_year")):
            from utils.batch_analytics_service import BatchAnalyticsService
            try:
                BatchAnalyticsService.enroll_student_profile(
                    user_id=user_id,
                    graduation_year=int(invited_info.get("graduation_year") or 2026),
                    department=invited_info.get("branch") or "Computer Science",
                )
            except Exception as batch_err:
                logger.warning(f"Could not enroll batch profile from invitation: {batch_err}")

        # Initialize email preferences. Account email verification is intentionally
        # disabled; email delivery is reserved for password recovery.
        try:
            update_email_notification_preferences(student_id=user_id, email=email, email_enabled=True)
        except Exception as preferences_err:
            logger.warning(
                "Could not initialize email preferences for user %s: %s",
                user_id,
                preferences_err,
            )

        flash("Registration successful! You can now log in.", "success")
        return redirect(url_for("login"))

    initial_name = invited_info.get("name") if invited_info else ""
    initial_email = invited_info.get("email") if invited_info else ""
    return render_template(
        "register.html",
        name=initial_name,
        email=initial_email,
        invite_token=invite_token,
        invited_info=invited_info,
        ref_code=ref_code,
    )


@auth_bp.route("/api/auth/password-strength", methods=["POST"])
def api_password_strength():
    """
    Evaluates password strength across length, casing, numbers, and symbols (#290).
    Returns rating level, criteria pass flags, and improvement suggestions.
    Does not log or store the password.
    """
    payload = request.get_json(silent=True) or request.form
    password = payload.get("password", "") if payload else ""
    evaluation = evaluate_password_strength(password)
    return jsonify({
        "status": "success",
        "evaluation": evaluation
    }), 200


@auth_bp.route("/verify-email/<token>", methods=["GET"])
def verify_email(token: str):
    """
    Validates token and activates student account (#206).
    """
    user = verify_user_email_token(token)
    if not user:
        flash("This verification link is invalid or expired. Account email verification is disabled.", "error")
        return redirect(url_for("login"))

    flash(f"Congratulations {user.get('name', '')}! Your email has been verified. You can now log in.", "success")
    return redirect(url_for("login"))


@auth_bp.route("/resend-verification", methods=["GET", "POST"])
def resend_verification():
    """
    Account verification is disabled. Keep a compatibility endpoint that redirects
    users to login instead of exposing a resend-verification flow.
    """
    flash("Account email verification is disabled.", "info")
    return redirect(url_for("login"))


@auth_bp.route("/notification-settings", methods=["GET", "POST"])
def notification_settings_view():
    """
    Candidate Email Notification Settings View and Preference Handler (#186, #298).
    Allows students to enable/disable transactional emails and schedule interview & deadline reminders.
    """
    student_id = request.args.get("student_id") or flask_session.get("user_id") or "default_student"

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        if email and not is_email_domain_allowed(email):
            flash(get_email_domain_error_message(), "error")
            return redirect(url_for("notification_settings_view", student_id=student_id))

        email_enabled = request.form.get("email_enabled") == "on"
        notify_welcome = request.form.get("notify_welcome") == "on"
        notify_application_created = request.form.get("notify_application_created") == "on"
        notify_status_change = request.form.get("notify_status_change") == "on"
        notify_interview_reminder = request.form.get("notify_interview_reminder") == "on"
        notify_deadline_reminder = request.form.get("notify_deadline_reminder") == "on"
        notify_skill_refresh = request.form.get("notify_skill_refresh") == "on"
        requested_output_language = request.form.get("output_language", DEFAULT_OUTPUT_LOCALE)
        output_language, output_language_fallback = resolve_output_locale(requested_output_language)

        submitted_tz = (request.form.get("timezone_id") or "").strip()
        if submitted_tz:
            from utils.user_timezone_service import is_valid_timezone_name, set_user_timezone

            if not is_valid_timezone_name(submitted_tz):
                flash(f"Invalid timezone '{submitted_tz}'.", "error")
                return redirect(url_for("notification_settings_view", student_id=student_id))
            tz_meta = set_user_timezone(student_id, submitted_tz, auto_detect=False, source="manual")
            flask_session["user_timezone"] = tz_meta["timezone_id"]

        update_email_notification_preferences(
            student_id=student_id,
            email=email or None,
            output_language=output_language,
            email_enabled=email_enabled,
            notify_welcome=notify_welcome,
            notify_application_created=notify_application_created,
            notify_status_change=notify_status_change,
            notify_interview_reminder=notify_interview_reminder,
            notify_deadline_reminder=notify_deadline_reminder,
            notify_skill_refresh=notify_skill_refresh,
        )
        try:
            update_student_deadline_preferences(
                student_id=student_id,
                email_alerts_enabled=(email_enabled and notify_deadline_reminder)
            )
        except Exception as pref_err:
            logger.debug(f"Could not update student deadline preferences: {pref_err}")

        if "simple_english" in request.form or "simple_english_field_present" in request.form:
            from utils.simple_english_settings import set_simple_english_preference
            simple_english_flag = request.form.get("simple_english") in ("on", "true", "1", "yes")
            set_simple_english_preference(
                simple_english_flag,
                student_id=student_id,
                session_store=flask_session,
            )

        if "ats_percentile_opt_in" in request.form or "ats_percentile_field_present" in request.form:
            from utils.ats_percentile_service import set_student_ats_percentile_opt_in
            ats_opt_in_flag = request.form.get("ats_percentile_opt_in") in ("on", "true", "1", "yes")
            set_student_ats_percentile_opt_in(
                student_id=student_id,
                opted_in=ats_opt_in_flag,
            )

        if output_language_fallback:
            flash(
                "The selected output language is not supported. Generated reports and summaries will use English.",
                "warning",
            )
        else:
            flash("Email notification preferences updated successfully!", "success")
        return redirect(url_for("notification_settings_view", student_id=student_id))

    from utils.simple_english_settings import get_simple_english_preference
    from utils.user_timezone_service import get_user_timezone_metadata
    from utils.notification_policy_service import COMMON_TIMEZONES, get_quiet_hours_settings

    from utils.ats_percentile_service import (
        WHAT_IS_SHARED_EXPLANATION,
        get_student_ats_percentile_opt_in,
    )
    prefs = get_email_notification_preferences(student_id)
    simple_english_enabled = get_simple_english_preference(
        student_id=student_id,
        session_store=flask_session,
    )
    try:
        from utils.practice_question_history_service import (
            get_student_practice_question_history_summary,
        )
        practice_history_summary = get_student_practice_question_history_summary(student_id)
    except Exception:
        practice_history_summary = {
            "student_id": student_id,
            "exclude_recent_sessions": 3,
            "total_exposures": 0,
            "unique_questions": 0,
            "total_sessions": 0,
            "scopes": [],
        }
    timezone_info = get_user_timezone_metadata(
        student_id,
        browser_timezone=flask_session.get("user_timezone"),
    )
    ats_percentile_opted_in = get_student_ats_percentile_opt_in(student_id)
    quiet_hours = get_quiet_hours_settings(student_id)
    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "success": True,
            "preferences": {
                **prefs,
                "simple_english": simple_english_enabled,
                "ats_percentile_opted_in": ats_percentile_opted_in,
            },
            "practice_history": practice_history_summary,
            "timezone": timezone_info,
            "quiet_hours": quiet_hours,
        }), 200

    return render_template(
        "notification_settings.html",
        prefs=prefs,
        student_id=student_id,
        output_locale_names=OUTPUT_LOCALE_NAMES,
        supported_output_locales=SUPPORTED_OUTPUT_LOCALES,
        simple_english_enabled=simple_english_enabled,
        practice_history_summary=practice_history_summary,
        timezone_info=timezone_info,
        ats_percentile_opted_in=ats_percentile_opted_in,
        ats_percentile_explanation=WHAT_IS_SHARED_EXPLANATION,
        quiet_hours=quiet_hours,
        available_timezones=COMMON_TIMEZONES,
    )


@auth_bp.route("/api/user/timezone", methods=["GET", "POST", "PUT"])
def api_user_timezone():
    """Retrieve, auto-sync from browser, or manually update per-user timezone (#2949)."""
    from utils.user_timezone_service import (
        get_user_timezone_metadata,
        is_valid_timezone_name,
        set_user_timezone,
        sync_browser_timezone,
    )

    user_id = (
        flask_session.get("user_id")
        or flask_session.get("student_id")
        or ""
    ).strip()
    if request.method == "GET":
        browser_tz = (
            request.args.get("browser_timezone")
            or request.headers.get("X-Browser-Timezone")
            or flask_session.get("user_timezone")
            or ""
        ).strip() or None
        info = get_user_timezone_metadata(user_id, browser_timezone=browser_tz)
        flask_session["user_timezone"] = info["timezone_id"]
        return jsonify({"success": True, "timezone": info}), 200

    payload = request.get_json(silent=True) or {}
    tz_id = str(payload.get("timezone_id") or "").strip()
    if not tz_id or not is_valid_timezone_name(tz_id):
        return jsonify({
            "success": False,
            "error": f"Invalid IANA timezone identifier: {tz_id}",
        }), 400

    auto_detect = bool(payload.get("auto_detect", False))
    try:
        target_uid = user_id or "default_student"
        if auto_detect:
            updated = sync_browser_timezone(target_uid, tz_id)
        else:
            updated = set_user_timezone(target_uid, tz_id, auto_detect=False, source="manual")
        flask_session["user_timezone"] = updated["timezone_id"]
        return jsonify({"success": True, "timezone": updated}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@auth_bp.route("/api/notifications/preferences", methods=["GET"])
def api_get_notification_preferences():
    """Retrieve full notification preference configuration for the logged-in student."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    try:
        from utils.notification_preferences_manager import get_student_preferences
        data = get_student_preferences(user_id)
        return jsonify({
            "success": True,
            **data
        }), 200
    except Exception as e:
        logger.error(f"Error fetching notification preferences: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@auth_bp.route("/api/notifications/preferences", methods=["PUT"])
def api_update_notification_preferences():
    """Update notification preferences for the logged-in student."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    payload = request.get_json(silent=True) or {}
    preferences_list = payload.get("preferences")
    if not isinstance(preferences_list, list):
        return jsonify({"success": False, "error": "Payload must contain 'preferences' list"}), 400

    try:
        from utils.notification_preferences_manager import update_student_preferences
        updated = update_student_preferences(user_id, preferences_list)
        return jsonify({
            "success": True,
            "message": "Notification preferences updated successfully",
            **updated
        }), 200
    except Exception as e:
        logger.error(f"Error updating notification preferences: {e}")
        return jsonify({"success": False, "error": "Could not update notification preferences."}), 500


@auth_bp.route("/api/notifications/quiet-hours", methods=["GET", "PUT", "POST"])
def api_user_notification_quiet_hours():
    """Retrieve or update per-user timezone-aware quiet hours and defer/drop rules (#2947)."""
    from utils.notification_policy_service import (
        get_quiet_hours_settings,
        update_quiet_hours_settings,
    )

    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    if request.method == "GET":
        return jsonify({"success": True, "quiet_hours": get_quiet_hours_settings(user_id)}), 200

    payload = request.get_json(silent=True) or {}
    try:
        updated = update_quiet_hours_settings(
            user_id,
            quiet_hours_enabled=payload.get("quiet_hours_enabled") if "quiet_hours_enabled" in payload else None,
            quiet_start=payload.get("quiet_start") if "quiet_start" in payload else None,
            quiet_end=payload.get("quiet_end") if "quiet_end" in payload else None,
            timezone_id=payload.get("timezone_id") if "timezone_id" in payload else None,
            deadlines_quiet_action=payload.get("deadlines_quiet_action") if "deadlines_quiet_action" in payload else None,
            streak_quiet_action=payload.get("streak_quiet_action") if "streak_quiet_action" in payload else None,
            system_quiet_action=payload.get("system_quiet_action") if "system_quiet_action" in payload else None,
        )
        return jsonify({"success": True, "quiet_hours": updated}), 200
    except ValueError as exc:
        logger.warning(f"Invalid quiet hours configuration: {exc}")
        return jsonify({"success": False, "error": "Invalid quiet hours or delivery policy settings."}), 400


@auth_bp.route("/api/notifications/preferences/master-toggle", methods=["POST"])
def api_toggle_master_notifications():
    """Turn all notifications on or off simultaneously for the student."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    payload = request.get_json(silent=True) or {}
    enabled = bool(payload.get("enabled", True))

    try:
        from utils.notification_preferences_manager import set_master_notification_toggle
        res = set_master_notification_toggle(user_id, enabled)
        return jsonify({
            "success": True,
            "message": f"All notifications {'enabled' if enabled else 'disabled'}",
            **res
        }), 200
    except Exception as e:
        logger.error(f"Error toggling master notifications: {e}")
        return jsonify({"success": False, "error": "Could not update master notification setting."}), 500


@auth_bp.route("/notification-preferences", methods=["GET"])
def notification_preferences_view():
    """Render notification preferences management page (#260, #1135)."""
    user_id = flask_session.get("user_id")
    if not user_id:
        flash("Please log in to manage your notification preferences.", "warning")
        return redirect(url_for("login"))

    return redirect(url_for("notification_settings_view"))


@auth_bp.route("/api/push/vapid-public-key", methods=["GET"])
def api_get_vapid_public_key():
    """Returns VAPID public key from environment for service worker subscription (#1135)."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    from utils.web_push_service import get_vapid_config

    vapid = get_vapid_config()
    if not vapid["configured"]:
        return jsonify({"success": False, "error": "Web push VAPID keys are not configured."}), 503
    return jsonify({"success": True, "public_key": vapid["public_key"]}), 200


@auth_bp.route("/api/push/status", methods=["GET"])
def api_get_push_status():
    """Returns push opt-in status, quiet hours, and registered device count (#1135)."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    from utils.web_push_service import (
        get_push_preferences,
        get_vapid_config,
        list_user_push_subscriptions,
    )

    uid = str(user_id)
    prefs = get_push_preferences(uid)
    vapid = get_vapid_config()
    subs = list_user_push_subscriptions(uid)
    return jsonify({
        "success": True,
        "vapid_configured": vapid["configured"],
        "vapid_public_key": vapid["public_key"] if vapid["configured"] else "",
        "device_count": len(subs),
        "preferences": prefs,
    }), 200


@auth_bp.route("/api/push/subscribe", methods=["POST"])
def api_push_subscribe():
    """Registers a browser service-worker push subscription endpoint for the current user (#1135)."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    from utils.web_push_service import register_push_subscription

    payload = request.get_json(silent=True) or {}
    sub_obj = payload.get("subscription") if isinstance(payload.get("subscription"), dict) else payload
    try:
        result = register_push_subscription(str(user_id), sub_obj)
        return jsonify(result), 200
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception as exc:
        logger.error(f"Failed to register push subscription: {exc}")
        return jsonify({"success": False, "error": "Failed to save push subscription."}), 500


@auth_bp.route("/api/push/unsubscribe", methods=["POST"])
def api_push_unsubscribe():
    """Unsubscribes the current device endpoint or disables all push devices for user (#1135)."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    from utils.web_push_service import unsubscribe_push_device

    payload = request.get_json(silent=True) or {}
    endpoint = payload.get("endpoint")
    disable_all = bool(payload.get("disable_all", False))
    try:
        result = unsubscribe_push_device(
            str(user_id),
            endpoint=endpoint,
            disable_all=disable_all,
        )
        return jsonify(result), 200
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception as exc:
        logger.error(f"Failed to unsubscribe push device: {exc}")
        return jsonify({"success": False, "error": "Failed to unsubscribe push device."}), 500


@auth_bp.route("/api/push/preferences", methods=["PUT", "POST"])
def api_update_push_preferences():
    """Updates browser push opt-in and quiet hours preferences (#1135)."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    from utils.web_push_service import update_push_preferences

    payload = request.get_json(silent=True) or {}
    try:
        prefs = update_push_preferences(
            str(user_id),
            push_enabled=payload.get("push_enabled") if "push_enabled" in payload else None,
            quiet_hours_enabled=payload.get("quiet_hours_enabled") if "quiet_hours_enabled" in payload else None,
            quiet_start=payload.get("quiet_start") if "quiet_start" in payload else None,
            quiet_end=payload.get("quiet_end") if "quiet_end" in payload else None,
            timezone_offset_minutes=(
                payload.get("timezone_offset_minutes")
                if "timezone_offset_minutes" in payload
                else None
            ),
        )
        return jsonify({"success": True, "preferences": prefs}), 200
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception as exc:
        logger.error(f"Failed to update push preferences: {exc}")
        return jsonify({"success": False, "error": "Failed to update push preferences."}), 500


@auth_bp.route("/api/notifications/unread-count", methods=["GET"])
def api_get_unread_notification_count():
    """
    Returns unread in-app notification count for the active student.
    """
    from utils.in_app_notification_service import in_app_notification_service

    student_id = flask_session.get("user_id") or "default_student"
    count = in_app_notification_service.get_unread_count(student_id)
    return jsonify({"success": True, "unread_count": count}), 200


@auth_bp.route("/api/notifications", methods=["GET", "POST"])
def api_in_app_notifications():
    """
    Retrieves or creates in-app notifications.
    """
    from utils.in_app_notification_service import in_app_notification_service

    student_id = flask_session.get("user_id") or "default_student"

    if request.method == "GET":
        from utils.pagination_helper import build_pagination_headers, parse_list_limit_params

        is_read_param = request.args.get("is_read")
        is_read = None
        if is_read_param is not None:
            is_read = is_read_param.lower() in ("true", "1")
        category = request.args.get("category")
        limit_params = parse_list_limit_params(request.args)

        items = in_app_notification_service.list_notifications(
            student_id=student_id,
            is_read=is_read,
            category=category,
            limit=limit_params.limit,
        )
        unread = in_app_notification_service.get_unread_count(student_id)
        payload = {
            "success": True,
            "unread_count": unread,
            "count": len(items),
            "notifications": items,
            "pagination": {
                "limit": limit_params.limit,
                "default_limit": limit_params.default_limit,
                "max_limit": limit_params.max_limit,
                "offset": limit_params.offset,
                "page": limit_params.page,
                "returned": len(items),
                "clamped": limit_params.was_clamped,
                **({"notice": limit_params.clamp_reason} if limit_params.clamp_reason else {}),
            },
        }
        if limit_params.clamp_reason:
            payload["limit_notice"] = limit_params.clamp_reason
        return jsonify(payload), 200, build_pagination_headers(limit_params)

    if request.method == "POST":
        payload = request.get_json(silent=True) or request.form
        title = payload.get("title", "New Alert")
        message = payload.get("message", "")
        category = payload.get("category", "system_alert")
        priority = payload.get("priority", "normal")
        action_url = payload.get("action_url")
        target_student = student_id

        if not message:
            return jsonify({"success": False, "error": "message is required"}), 400

        nid = in_app_notification_service.create_notification(
            student_id=target_student,
            title=title,
            message=message,
            category=category,
            priority=priority,
            action_url=action_url
        )
        return jsonify({"success": True, "notification_id": nid}), 201


@auth_bp.route("/api/notifications/<int:nid>/read", methods=["POST"])
def api_mark_notification_read(nid):
    """Marks a single notification as read."""
    from utils.in_app_notification_service import in_app_notification_service

    student_id = flask_session.get("user_id") or "default_student"
    success = in_app_notification_service.mark_as_read(student_id, nid)
    return jsonify({"success": success}), 200 if success else 404


@auth_bp.route("/api/notifications/mark-all-read", methods=["POST"])
def api_mark_all_notifications_read():
    """Marks all notifications as read for current student."""
    from utils.in_app_notification_service import in_app_notification_service

    student_id = flask_session.get("user_id") or "default_student"
    count = in_app_notification_service.mark_all_as_read(student_id)
    return jsonify({"success": True, "updated_count": count}), 200


@auth_bp.route("/api/notifications/<int:nid>", methods=["DELETE"])
def api_delete_in_app_notification(nid):
    """Deletes an in-app notification."""
    from utils.in_app_notification_service import in_app_notification_service

    student_id = flask_session.get("user_id") or "default_student"
    deleted = in_app_notification_service.delete_notification(student_id, nid)
    return jsonify({"success": deleted}), 200 if deleted else 404


@auth_bp.route("/api/notifications/delivery-history", methods=["POST"])
def api_log_delivery_attempt():
    """
    Records an outbound notification delivery attempt into the history log.
    """
    from utils.delivery_history_service import delivery_history_service

    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form

    channel = payload.get("channel", "email")
    recipient = payload.get("recipient", "student@example.com")
    template_name = payload.get("template_name", "general_alert")
    subject = payload.get("subject", "Campus Placement Alert")
    status = payload.get("status", "DELIVERED")
    error_summary = payload.get("error_summary")
    latency_ms = int(payload.get("latency_ms", 120))

    log_id = delivery_history_service.log_delivery(
        student_id=student_id,
        channel=channel,
        recipient=recipient,
        template_name=template_name,
        subject=subject,
        status=status,
        error_summary=error_summary,
        latency_ms=latency_ms
    )

    return jsonify({
        "success": True,
        "log_id": log_id,
        "message": "Delivery logged successfully."
    }), 201


@auth_bp.route("/api/user/security-activity", methods=["GET"])
def api_user_security_activity():
    """
    Returns the user's security event history (#407).
    """
    from utils.security_activity_service import get_user_security_activity
    user_id = flask_session.get("user_id") or "default_student"
    events = get_user_security_activity(user_id)
    return jsonify({"success": True, "events": events}), 200


@auth_bp.route("/security-activity", methods=["GET"])
def security_activity_page():
    """
    Renders the account security activity log page (#407).
    """
    from utils.security_activity_service import get_user_security_activity
    user_id = flask_session.get("user_id") or "default_student"
    events = get_user_security_activity(user_id)
    return render_template("security_activity.html", user_id=user_id, events=events)


@auth_bp.route("/api/user/storage-quota", methods=["GET"])
def api_user_storage_quota():
    """
    Returns the authenticated student's storage quota and usage summary (#353).
    """
    from utils.storage_quota_service import get_user_storage_summary
    student_id = flask_session.get("user_id") or "default_student"
    summary = get_user_storage_summary(student_id)
    return jsonify(summary), 200


# =====================================================================
# EMAIL ADDRESS CHANGE WITH VERIFICATION ROUTES (#405)
# =====================================================================

def _dispatch_email_change_notifications(user: Optional[Dict[str, Any]], details: Dict[str, Any]) -> None:
    """Send verification email to the new address and cancel-and-secure alert to the old address (#995)."""
    raw_token = details.get("verification_token")
    cancel_token = details.get("cancel_token")
    old_email = details.get("old_email")
    new_email = details.get("new_email")
    new_email_masked = details.get("new_email_masked") or ""
    if not raw_token or not new_email:
        return

    student_name = (user or {}).get("name") or "Student"
    base_url = get_configured_base_url()
    try:
        email_service.send_email_change_verification_email(
            recipient_email=new_email,
            student_name=student_name,
            verification_token=raw_token,
            base_url=base_url,
        )
    except Exception as mail_err:
        logger.warning("Failed to send verification email to new address: %s", mail_err)

    if old_email and cancel_token:
        try:
            email_service.send_email_change_security_alert_email(
                old_email=old_email,
                student_name=student_name,
                new_email_masked=new_email_masked,
                cancel_token=cancel_token,
                base_url=base_url,
            )
        except Exception as alert_err:
            logger.warning("Failed to send security alert email to old address: %s", alert_err)


def _record_email_change_security_event(user_id: Optional[str], description: str, status: str = "Success") -> None:
    """Record email change security events without disrupting user flow."""
    if not user_id:
        return
    try:
        from utils.security_activity_service import record_security_event

        record_security_event(
            user_id=user_id,
            event_type="EMAIL_CHANGE",
            description=description,
            ip_address=request.remote_addr,
            user_agent=request.headers.get("User-Agent"),
            status=status,
        )
    except Exception as exc:
        logger.warning("Could not record email change security event: %s", exc)


@auth_bp.route("/settings/email", methods=["GET", "POST"])
def request_email_change_view():
    """
    Renders and handles email address change requests for authenticated users (#405, #995).
    Sends a verification link to the new address and a security alert with cancel link to the old address.
    """
    user_id = flask_session.get("user_id")
    if not user_id:
        flash("Please log in to update your account email.", "warning")
        return redirect(url_for("login", next=request.path))

    from utils.email_change_service import EmailChangeService
    from db.users import get_user_by_id

    user = get_user_by_id(user_id)
    current_email = user.get("email") if user else "Unknown"

    if request.method == "POST":
        new_email = (request.form.get("new_email") or "").strip()
        confirm_password = (request.form.get("confirm_password") or "").strip()

        # Require password authorization if user has password
        if user and user.get("password_hash"):
            if not confirm_password or not check_password_hash(user["password_hash"], confirm_password):
                flash("Incorrect password. Please enter your current password to authorize this change.", "error")
                pending = EmailChangeService.get_pending_request(user_id)
                return render_template("change_email.html", current_email=current_email, pending_request=pending), 403

        if new_email and not is_email_domain_allowed(new_email):
            flash(get_email_domain_error_message(), "error")
            pending = EmailChangeService.get_pending_request(user_id)
            return render_template("change_email.html", current_email=current_email, pending_request=pending), 400

        details = EmailChangeService.request_email_change_with_details(user_id, new_email)
        if details["success"]:
            _dispatch_email_change_notifications(user, details)
            flash(details["message"], "success")
        else:
            flash(details["message"], "error")

        return redirect(url_for("auth.request_email_change_view"))

    pending = EmailChangeService.get_pending_request(user_id)
    return render_template("change_email.html", current_email=current_email, pending_request=pending)


@auth_bp.route("/settings/email/cancel", methods=["POST"])
def cancel_email_change_request():
    """Cancels any pending unverified email change request (#405)."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    from utils.email_change_service import EmailChangeService
    EmailChangeService.cancel_pending_request(user_id)
    _record_email_change_security_event(user_id, "Pending email change request cancelled by user.", status="Warning")
    flash("Pending email change request cancelled.", "info")
    return redirect(url_for("auth.request_email_change_view"))


@auth_bp.route("/settings/session-backup", methods=["GET"])
def session_backup_view():
    """Render the Session Backup & Restore page."""
    from utils.session_bundle_service import (
        CURRENT_SCHEMA_VERSION,
        RESUME_PRIVACY_NOTE,
        export_session_bundle,
    )

    preview = export_session_bundle(flask_session, include_resume_text=False)
    return render_template(
        "session_backup.html",
        bundle_preview=preview,
        schema_version=CURRENT_SCHEMA_VERSION,
        privacy_note=RESUME_PRIVACY_NOTE,
    )


@auth_bp.route("/api/session/bundle/export", methods=["GET"])
def api_export_session_bundle():
    """Download a versioned JSON export of session trackers, journals, checklists, progress, and settings."""
    from flask import Response
    from utils.session_bundle_service import export_session_bundle

    include_resume = request.args.get("include_resume_text", "0").strip().lower() in ("1", "true", "yes")
    bundle = export_session_bundle(flask_session, include_resume_text=include_resume)
    return Response(
        json.dumps(bundle, indent=2),
        mimetype="application/json",
        headers={
            "Content-Disposition": "attachment; filename=placement-session-backup.json"
        },
    )


@auth_bp.route("/api/session/bundle/import", methods=["POST"])
def api_import_session_bundle():
    """Validate, migrate, and import a session backup JSON file using merge or replace mode."""
    from utils.session_bundle_service import import_session_bundle

    mode = (request.form.get("mode") or (request.get_json(silent=True) or {}).get("mode") or "merge").strip().lower()
    raw_json = ""
    if "bundle_file" in request.files and request.files["bundle_file"].filename:
        raw_json = request.files["bundle_file"].read().decode("utf-8", errors="replace")
    elif request.is_json:
        raw_json = request.get_data(as_text=True)
    else:
        raw_json = request.form.get("bundle_json") or ""

    ok, message, meta = import_session_bundle(raw_json, flask_session, mode=mode)
    if request.is_json or request.headers.get("Accept", "").startswith("application/json"):
        status_code = 200 if ok else 400
        return jsonify({"success": ok, "message": message, "meta": meta}), status_code

    flash(message, "success" if ok else "danger")
    return redirect(url_for("auth.session_backup_view"))


@auth_bp.route("/verify-email-change/<token>", methods=["GET"])
def verify_email_change_token(token):
    """
    Validates email change token, updates email atomically, and ends other active sessions (#405, #995).
    """
    from utils.email_change_service import EmailChangeService

    current_session_id = flask_session.get("auth_session_id")
    result = EmailChangeService.verify_email_change(
        token, current_session_id=current_session_id
    )
    if result.get("success"):
        _record_email_change_security_event(
            result.get("user_id"),
            f"Verified email change from {result.get('old_email')} to {result.get('new_email')}; ended other sessions.",
            status="Success",
        )

    return render_template("verify_email_change.html", result=result)


@auth_bp.route("/cancel-email-change/<token>", methods=["GET"])
def cancel_email_change_by_token(token):
    """
    Secures account via the cancel link sent to the old address:
    cancels/reverts email change and signs out all active sessions (#995).
    """
    from utils.email_change_service import EmailChangeService

    result = EmailChangeService.cancel_and_secure_by_token(token)
    if result.get("success"):
        _record_email_change_security_event(
            result.get("user_id"),
            "Email change cancelled via old-address security alert; all sessions revoked.",
            status="Warning",
        )
        flask_session.clear()

    return render_template("verify_email_change.html", result=result)


@auth_bp.route("/api/user/email-change/request", methods=["POST"])
def api_request_email_change():
    """API endpoint to request an email change with password check and notifications (#405, #995)."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    payload = request.get_json(silent=True) or request.form.to_dict()
    new_email = (payload.get("new_email") or "").strip()
    confirm_password = payload.get("confirm_password") or ""

    from db.users import get_user_by_id
    from utils.email_change_service import EmailChangeService

    user = get_user_by_id(user_id)
    if user and user.get("password_hash"):
        if not confirm_password or not check_password_hash(user["password_hash"], confirm_password):
            return jsonify({"success": False, "error": "Incorrect or missing current password"}), 403

    if new_email and not is_email_domain_allowed(new_email):
        return jsonify({"success": False, "error": get_email_domain_error_message()}), 400

    details = EmailChangeService.request_email_change_with_details(user_id, new_email)
    if not details["success"]:
        return jsonify({"success": False, "error": details["message"]}), 400

    _dispatch_email_change_notifications(user, details)

    return jsonify({
        "success": True,
        "message": details["message"],
        "verification_token": details["verification_token"],
    }), 200


@auth_bp.route("/api/user/email-change/verify", methods=["POST"])
def api_verify_email_change():
    """API endpoint to confirm email change token and revoke other active sessions (#405, #995)."""
    payload = request.get_json(silent=True) or request.form.to_dict()
    token = payload.get("token")

    from utils.email_change_service import EmailChangeService

    current_session_id = flask_session.get("auth_session_id")
    result = EmailChangeService.verify_email_change(
        token, current_session_id=current_session_id
    )
    if result.get("success"):
        _record_email_change_security_event(
            result.get("user_id"),
            f"Verified email change from {result.get('old_email')} to {result.get('new_email')}; ended other sessions.",
            status="Success",
        )
    status_code = 200 if result["success"] else 400

    return jsonify(result), status_code


@auth_bp.route("/api/account/merge/preview", methods=["POST"])
def api_preview_account_merge():
    """Previews transferable records between two candidate accounts (#630)."""
    from utils.account_merge_service import preview_account_merge
    data = request.get_json(silent=True) or {}
    p_id = data.get("primary_user_id", "")
    s_id = data.get("secondary_user_id", "")
    preview = preview_account_merge(p_id, s_id)
    return jsonify({"status": "success", "preview": preview}), 200


@auth_bp.route("/api/account/merge/execute", methods=["POST"])
def api_execute_account_merge():
    """Executes verified account merge (#630)."""
    from utils.account_merge_service import execute_account_merge
    data = request.get_json(silent=True) or {}
    p_id = data.get("primary_user_id", "")
    s_id = data.get("secondary_user_id", "")
    token_verified = bool(data.get("verified_token", False))
    res = execute_account_merge(p_id, s_id, verified_token=token_verified)
    if not res.get("success"):
        return jsonify({"status": "error", "message": res.get("error")}), 400
    return jsonify({"status": "success", "result": res}), 200


@auth_bp.route("/api/settings/simple-english", methods=["GET", "POST", "PUT", "PATCH"])
@auth_bp.route("/api/preferences/simple-english", methods=["GET", "POST", "PUT", "PATCH"])
def api_simple_english_setting():
    """
    Get or update the student's Simple English AI feedback toggle (#1955).
    Persists to SQLite for signed-in accounts (or explicit student_id) and syncs
    to the Flask session store.
    """
    from utils.simple_english_settings import (
        get_simple_english_preference,
        set_simple_english_preference,
    )

    session_user_id = flask_session.get("user_id") or flask_session.get("student_id")

    if request.method == "GET":
        target_id = session_user_id or request.args.get("student_id")
        enabled = get_simple_english_preference(
            student_id=target_id,
            session_store=flask_session,
        )
        return jsonify({
            "success": True,
            "simple_english": enabled,
            "authenticated": bool(session_user_id),
        }), 200

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    if "simple_english" in payload:
        raw_enabled = payload.get("simple_english")
    elif "enabled" in payload:
        raw_enabled = payload.get("enabled")
    else:
        return jsonify({
            "success": False,
            "error": "Request must include 'simple_english' (boolean).",
        }), 400

    target_id = session_user_id or payload.get("student_id")
    saved = set_simple_english_preference(
        raw_enabled,
        student_id=target_id,
        session_store=flask_session,
    )
    return jsonify({
        "success": True,
        "simple_english": saved["simple_english"],
        "persisted_to_db": saved["persisted_to_db"],
        "authenticated": bool(session_user_id),
    }), 200


@auth_bp.route("/api/settings/table-density", methods=["GET", "POST", "PUT", "PATCH"])
@auth_bp.route("/api/preferences/table-density", methods=["GET", "POST", "PUT", "PATCH"])
def api_table_density_setting():
    """
    Get or update the student's table row density preference (#2446).
    Supports 'comfortable' (default) and 'compact'. Persists to SQLite per
    student account and syncs with the active Flask session.
    """
    from utils.ui_density_service import (
        VALID_TABLE_DENSITIES,
        get_table_density_preference,
        set_table_density_preference,
    )

    session_user_id = flask_session.get("user_id") or flask_session.get("student_id")
    db_path = current_app.config.get("DATABASE_PATH")

    if request.method == "GET":
        target_id = session_user_id or request.args.get("student_id")
        density = get_table_density_preference(
            student_id=target_id,
            session_store=flask_session,
            db_path=db_path,
        )
        return jsonify({
            "success": True,
            "table_density": density,
            "options": list(VALID_TABLE_DENSITIES),
            "authenticated": bool(session_user_id),
        }), 200

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    if "table_density" in payload:
        raw_density = payload.get("table_density")
    elif "density" in payload:
        raw_density = payload.get("density")
    else:
        return jsonify({
            "success": False,
            "error": "Request must include 'table_density' ('comfortable' or 'compact').",
        }), 400

    target_id = session_user_id or payload.get("student_id")
    try:
        saved = set_table_density_preference(
            raw_density,
            student_id=target_id,
            session_store=flask_session,
            db_path=db_path,
        )
    except ValueError as exc:
        return jsonify({
            "success": False,
            "error": str(exc),
        }), 400

    return jsonify({
        "success": True,
        "table_density": saved["table_density"],
        "persisted_to_db": saved["persisted_to_db"],
        "authenticated": bool(session_user_id),
    }), 200


@auth_bp.route("/api/settings/practice-history", methods=["GET", "POST", "PUT", "PATCH"])
@auth_bp.route("/api/preferences/practice-history", methods=["GET", "POST", "PUT", "PATCH"])
def api_practice_question_history_settings():
    """
    Get or update the student's non-repeating practice question exclusion window (N sessions)
    and return exposure history counts (#2943).
    """
    from utils.practice_question_history_service import (
        get_student_practice_question_history_summary,
        set_student_practice_exclude_window,
    )

    session_user_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not session_user_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    db_path = current_app.config.get("DATABASE_PATH")
    sid = str(session_user_id)

    if request.method == "GET":
        summary = get_student_practice_question_history_summary(sid, db_path=db_path)
        return jsonify({"success": True, **summary}), 200

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    if "exclude_recent_sessions" not in payload:
        return jsonify({
            "success": False,
            "error": "Field 'exclude_recent_sessions' is required.",
        }), 400

    try:
        updated_n = set_student_practice_exclude_window(
            sid,
            payload.get("exclude_recent_sessions"),
            db_path=db_path,
        )
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400

    summary = get_student_practice_question_history_summary(sid, db_path=db_path)
    return jsonify({
        "success": True,
        "exclude_recent_sessions": updated_n,
        "summary": summary,
    }), 200


@auth_bp.route("/api/settings/practice-history/reset", methods=["POST", "DELETE"])
@auth_bp.route("/api/preferences/practice-history/reset", methods=["POST", "DELETE"])
def api_reset_practice_question_history():
    """Clears the signed-in student's stored practice question exposure history (#2943)."""
    from utils.practice_question_history_service import (
        reset_student_practice_question_history,
    )

    session_user_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not session_user_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}
    scope = (payload.get("scope") or request.args.get("scope") or "").strip() or None
    db_path = current_app.config.get("DATABASE_PATH")

    result = reset_student_practice_question_history(
        student_id=str(session_user_id),
        practice_scope=scope,
        db_path=db_path,
    )
    return jsonify(result), 200


@auth_bp.route("/settings/practice-history/reset", methods=["POST"])
def settings_reset_practice_question_history_form():
    """Form-based settings reset handler (works with or without JS) (#2943)."""
    from utils.practice_question_history_service import (
        reset_student_practice_question_history,
    )

    session_user_id = flask_session.get("user_id") or flask_session.get("student_id")
    next_url = (request.form.get("next") or "").strip()
    if next_url not in ("/profile", "/notification-settings"):
        next_url = "/profile"

    if not session_user_id:
        flash("Please sign in to reset your practice history.", "warning")
        return redirect(next_url)

    db_path = current_app.config.get("DATABASE_PATH")
    result = reset_student_practice_question_history(
        student_id=str(session_user_id),
        db_path=db_path,
    )
    flash(
        f"Practice question history reset ({result['cleared_count']} entries cleared).",
        "success",
    )
    return redirect(next_url)
