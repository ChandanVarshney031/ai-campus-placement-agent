"""
Admin feature area routes & endpoints (#553).
Handles administrative metrics, Gemini usage analytics, database backups, and moderation.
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
from utils.proxy_security import get_client_ip, get_configured_base_url
from utils.migrations import run_database_migrations, get_migration_status
import config
from utils.email_service import EmailNotificationService
from utils.database import (
    create_database_backup,
    get_gemini_usage_summary,
    verify_database_integrity,
)
from utils.interview_moderation import (
    get_experience_moderation_logs,
    get_moderation_queue,
    moderate_interview_experience,
)
from utils.company_profile_manager import (
    get_suggestion_stats,
    list_company_suggestions,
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

admin_bp = Blueprint("admin", __name__)

@admin_bp.route("/admin/api-usage", methods=["GET"])
def gemini_api_usage_dashboard():
    """
    Renders the Gemini API Usage & Cost Monitoring Dashboard (#215).
    Provides visual breakdowns of token consumption, estimated spend,
    latency trends, and endpoint call distribution.
    """
    days = request.args.get("days", 30, type=int)
    if days not in [1, 7, 14, 30, 90]:
        days = 30

    usage_data = get_gemini_usage_summary(days=days)
    return render_template("api_usage_dashboard.html", usage=usage_data, selected_days=days)


@admin_bp.route("/api/admin/usage-stats", methods=["GET"])
def api_gemini_usage_summary():
    """
    JSON API endpoint exposing aggregated usage and expenditure metrics (#215).
    """
    days = request.args.get("days", 30, type=int)
    if days < 1 or days > 365:
        days = 30

    usage_data = get_gemini_usage_summary(days=days)
    return jsonify({
        "status": "success",
        "data": usage_data
    })


def _is_admin_request_authorized() -> bool:
    """Verify administrator role via session, X-Admin-Key header, or admin_key query param."""
    admin_session = flask_session.get("is_admin") or (flask_session.get("user", {}).get("role") == "admin")
    admin_header = request.headers.get("X-Admin-Key")
    admin_param = request.args.get("admin_key")
    configured_key = getattr(config, "ADMIN_SECRET_KEY", "admin-default-secret-key-2026")
    return bool(
        admin_session
        or (admin_header and admin_header == configured_key)
        or (admin_param and admin_param == configured_key)
    )


@admin_bp.route("/admin/ai-metrics", methods=["GET"])
def admin_ai_metrics_view():
    """
    Admin-only dashboard displaying daily call counts, average and 95th percentile
    latency, failure rate, and a table of the most common error types (#434, #2005).
    Requires administrator session, X-Admin-Key header, or admin_key query param.
    """
    if not _is_admin_request_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    feature = request.args.get("feature")

    from utils.ai_metrics import get_ai_metrics_summary
    summary = get_ai_metrics_summary(start_date=start_date, end_date=end_date, feature=feature)

    if request.is_json or request.headers.get("Accept") == "application/json":
        return jsonify({"success": True, "data": summary})

    return render_template("admin_ai_metrics.html", summary=summary)


@admin_bp.route("/admin/ai-metrics/export.csv", methods=["GET"])
def admin_ai_metrics_export_csv():
    """
    Admin-only CSV export of AI call telemetry (#434).
    Requires administrator session, X-Admin-Key header, or admin_key query param.
    """
    if not _is_admin_request_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    feature = request.args.get("feature")

    from utils.ai_metrics import export_ai_metrics_csv
    csv_data = export_ai_metrics_csv(start_date=start_date, end_date=end_date, feature=feature)

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=ai_call_metrics.csv"}
    )


@admin_bp.route("/api/admin/ai-metrics", methods=["GET"])
def api_admin_ai_metrics():
    """
    Admin-only JSON API exposing AI call telemetry summary metrics (#434, #2005).
    """
    if not _is_admin_request_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    feature = request.args.get("feature")

    from utils.ai_metrics import get_ai_metrics_summary
    summary = get_ai_metrics_summary(start_date=start_date, end_date=end_date, feature=feature)

    return jsonify({
        "status": "success",
        "data": summary
    })


@admin_bp.route("/api/admin/ai-metrics/last-24h", methods=["GET"])
def api_admin_ai_metrics_last_24h():
    """
    Admin-only JSON endpoint returning per-agent average latency, p95 latency,
    and outcome/error counts over the last 24 hours (#2005).
    """
    if not _is_admin_request_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.ai_metrics import get_last_24h_agent_telemetry

    try:
        hours = max(1, min(168, int(request.args.get("hours", 24))))
    except (TypeError, ValueError):
        hours = 24

    telemetry = get_last_24h_agent_telemetry(hours=hours)
    return jsonify({"status": "success", "data": telemetry}), 200


@admin_bp.route("/admin/performance", methods=["GET"])
def admin_performance_view():
    """
    Admin dashboard displaying request performance telemetry and latency breakdowns (#task-performance-monitoring).
    Identifies slow endpoints and breakdowns across database, AI service, file processing, and rendering.
    Requires administrator session, X-Admin-Key header, or admin_key query param.
    """
    admin_session = flask_session.get("is_admin") or (flask_session.get("user", {}).get("role") == "admin")
    admin_header = request.headers.get("X-Admin-Key")
    admin_param = request.args.get("admin_key")
    configured_key = getattr(config, "ADMIN_SECRET_KEY", "admin-default-secret-key-2026")

    is_admin = bool(admin_session or (admin_header and admin_header == configured_key) or (admin_param and admin_param == configured_key))
    if not is_admin:
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    endpoint = request.args.get("endpoint")
    is_slow_param = request.args.get("is_slow")
    is_slow = True if is_slow_param in ("1", "true") else (False if is_slow_param in ("0", "false") else None)
    bottleneck = request.args.get("bottleneck")
    time_range = request.args.get("time_range")
    limit = min(500, max(10, int(request.args.get("limit", 100))))
    offset = max(0, int(request.args.get("offset", 0)))

    from utils.performance_monitor import get_performance_summary
    summary = get_performance_summary(
        endpoint=endpoint,
        is_slow=is_slow,
        bottleneck=bottleneck,
        time_range=time_range,
        limit=limit,
        offset=offset,
    )

    if request.is_json or request.headers.get("Accept") == "application/json":
        return jsonify({"success": True, "data": summary})

    return render_template("admin_performance.html", summary=summary)


@admin_bp.route("/admin/performance/export.csv", methods=["GET"])
def admin_performance_export_csv():
    """
    Admin-only CSV export of request performance telemetry (#task-performance-monitoring).
    Guarantees no user content, passwords, or tokens are exported.
    """
    admin_session = flask_session.get("is_admin") or (flask_session.get("user", {}).get("role") == "admin")
    admin_header = request.headers.get("X-Admin-Key")
    admin_param = request.args.get("admin_key")
    configured_key = getattr(config, "ADMIN_SECRET_KEY", "admin-default-secret-key-2026")

    is_admin = bool(admin_session or (admin_header and admin_header == configured_key) or (admin_param and admin_param == configured_key))
    if not is_admin:
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    endpoint = request.args.get("endpoint")
    is_slow_param = request.args.get("is_slow")
    is_slow = True if is_slow_param in ("1", "true") else (False if is_slow_param in ("0", "false") else None)
    bottleneck = request.args.get("bottleneck")
    time_range = request.args.get("time_range")

    from utils.performance_monitor import export_performance_metrics_csv
    csv_data = export_performance_metrics_csv(
        endpoint=endpoint,
        is_slow=is_slow,
        bottleneck=bottleneck,
        time_range=time_range,
    )

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=request_performance_metrics.csv"}
    )


@admin_bp.route("/api/admin/performance-metrics", methods=["GET"])
def api_admin_performance_metrics():
    """
    Admin-only JSON API exposing request latency breakdowns and bottleneck diagnostics (#task-performance-monitoring).
    """
    admin_session = flask_session.get("is_admin") or (flask_session.get("user", {}).get("role") == "admin")
    admin_header = request.headers.get("X-Admin-Key")
    admin_param = request.args.get("admin_key")
    configured_key = getattr(config, "ADMIN_SECRET_KEY", "admin-default-secret-key-2026")

    is_admin = bool(admin_session or (admin_header and admin_header == configured_key) or (admin_param and admin_param == configured_key))
    if not is_admin:
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    endpoint = request.args.get("endpoint")
    is_slow_param = request.args.get("is_slow")
    is_slow = True if is_slow_param in ("1", "true") else (False if is_slow_param in ("0", "false") else None)
    bottleneck = request.args.get("bottleneck")
    time_range = request.args.get("time_range")
    limit = min(500, max(10, int(request.args.get("limit", 100))))
    offset = max(0, int(request.args.get("offset", 0)))

    from utils.performance_monitor import get_performance_summary
    summary = get_performance_summary(
        endpoint=endpoint,
        is_slow=is_slow,
        bottleneck=bottleneck,
        time_range=time_range,
        limit=limit,
        offset=offset,
    )

    return jsonify({
        "status": "success",
        "data": summary
    })


@admin_bp.route("/api/admin/database/integrity", methods=["GET"])
def api_database_integrity():
    """
    Returns database integrity verification status and table statistics.
    """
    integrity_data = verify_database_integrity()
    status_code = 200 if integrity_data.get("healthy") else 500
    return jsonify({
        "success": integrity_data.get("healthy", False),
        "integrity": integrity_data
    }), status_code


@admin_bp.route("/api/admin/database/backup", methods=["POST"])
def api_database_backup():
    """
    Triggers an atomic online hot backup of the SQLite database and returns metadata.
    """
    try:
        from utils.backup_restoration import get_backup_storage_directory
        backup_dir = get_backup_storage_directory()
        backup_filename = f"placement_backup_{int(time.time())}.db"
        backup_path = os.path.join(backup_dir, backup_filename)
        create_database_backup(backup_path)

        file_size = os.path.getsize(backup_path) if os.path.exists(backup_path) else 0
        return jsonify({
            "success": True,
            "message": "Online hot backup completed successfully.",
            "backup_filename": backup_filename,
            "size_bytes": file_size,
        }), 200
    except Exception as exc:
        logger.error(f"Error creating admin database backup: {exc}")
        return jsonify({
            "success": False,
            "error": str(exc),
        }), 500


@admin_bp.route("/api/admin/database/backups", methods=["GET"])
def api_admin_list_backups():
    """
    Lists all available database backups for administrator inspection (#245).
    """
    admin_header = request.headers.get("X-Admin-Key")
    admin_session = flask_session.get("is_admin") or (flask_session.get("user", {}).get("role") == "admin")
    if not admin_session and admin_header != getattr(config, "ADMIN_SECRET_KEY", "admin-secret"):
        # Deny unauthorized access
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.backup_restoration import list_available_backups
    backups = list_available_backups()
    return jsonify({
        "success": True,
        "count": len(backups),
        "backups": backups
    }), 200


@admin_bp.route("/api/admin/database/backups/validate", methods=["POST"])
def api_admin_validate_backup():
    """
    Pre-validates a backup candidate before restoration (#245).
    """
    admin_header = request.headers.get("X-Admin-Key")
    admin_session = flask_session.get("is_admin") or (flask_session.get("user", {}).get("role") == "admin")
    if not admin_session and admin_header != getattr(config, "ADMIN_SECRET_KEY", "admin-secret"):
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form
    filename = payload.get("filename") or payload.get("backup_identifier")
    if not filename:
        return jsonify({"success": False, "error": "Backup filename or path is required."}), 400

    from utils.backup_restoration import get_backup_storage_directory, validate_backup_file
    backup_dir = get_backup_storage_directory()
    target_path = os.path.join(backup_dir, os.path.basename(filename))
    if not os.path.exists(target_path) and os.path.isabs(filename):
        target_path = filename

    result = validate_backup_file(target_path)
    return jsonify({
        "success": result.get("valid", False),
        "validation": result
    }), (200 if result.get("valid") else 400)


@admin_bp.route("/api/admin/database/restore", methods=["POST"])
def api_admin_restore_database():
    """
    Restores the application database from an authorized backup file (#245).
    Enforces administrator authorization, creates safety snapshot, and validates structure.
    """
    admin_header = request.headers.get("X-Admin-Key")
    admin_user = flask_session.get("user", {}).get("email") or "admin"
    admin_session = flask_session.get("is_admin") or (flask_session.get("user", {}).get("role") == "admin")
    if not admin_session and admin_header != getattr(config, "ADMIN_SECRET_KEY", "admin-secret"):
        from utils.security_activity_service import anonymize_ip
        logger.warning(f"Unauthorized restoration attempt from IP {anonymize_ip(request.remote_addr)}")
        return jsonify({"success": False, "error": "Unauthorized: Administrator privileges required to restore database."}), 403

    payload = request.get_json(silent=True) or request.form
    backup_identifier = payload.get("backup_identifier") or payload.get("filename")

    if not backup_identifier:
        return jsonify({
            "success": False,
            "error": "Missing backup_identifier in request payload."
        }), 400

    from utils.backup_restoration import restore_database_from_backup, BackupRestorationError
    try:
        restore_result = restore_database_from_backup(
            backup_identifier=str(backup_identifier).strip(),
            admin_user=admin_user
        )
        return jsonify(restore_result), 200
    except BackupRestorationError as b_err:
        logger.error(f"Backup restoration failed with operational error: {b_err}")
        return jsonify({
            "success": False,
            "error": str(b_err)
        }), 400
    except Exception as exc:
        logger.critical(f"Unexpected restoration error: {exc}")
        return jsonify({
            "success": False,
            "error": f"Internal system failure during restoration: {exc}"
        }), 500


@admin_bp.route("/api/admin/retention/run", methods=["POST"])
def api_admin_run_retention():
    """
    Trigger automated data retention and cleanup pass for expired storage artifacts and historical records.
    """
    try:
        from utils.cleanup import run_full_retention_policy
        body = request.get_json(silent=True) or {}
        raw_hours = body.get("max_file_age_hours")
        max_file_age_hours = int(raw_hours) if raw_hours is not None else None
        raw_days = body.get("max_file_age_days")
        max_file_age_days = int(raw_days) if raw_days is not None else None
        max_db_age = int(body.get("max_db_age_days", 30))
        dry_run = bool(body.get("dry_run", False))

        results = run_full_retention_policy(
            max_file_age_hours=max_file_age_hours,
            max_file_age_days=max_file_age_days,
            max_db_age_days=max_db_age,
            dry_run=dry_run,
        )
        return jsonify({"status": "success", "results": results}), 200
    except Exception as e:
        logger.error(f"Error during retention cycle execution: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@admin_bp.route("/api/admin/moderation/experiences", methods=["GET"])
def admin_moderation_queue_endpoint():
    """
    Administrative queue for inspecting submitted interview experiences,
    flagged content, and moderation metrics. Requires administrative privileges.
    """
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    if admin_key != config.ADMIN_SECRET_KEY and user_role != "admin":
        return jsonify({
            "status": "error",
            "message": "Unauthorized. Administrative privilege required to access moderation queue."
        }), 403

    status_filter = request.args.get("status")
    flagged_only = request.args.get("flagged_only", "false").lower() == "true"
    company_filter = request.args.get("company")
    search_query = request.args.get("search")
    limit = int(request.args.get("limit", 50))
    offset = int(request.args.get("offset", 0))

    queue_data = get_moderation_queue(
        status_filter=status_filter,
        flagged_only=flagged_only,
        company_filter=company_filter,
        search_query=search_query,
        limit=limit,
        offset=offset
    )

    return jsonify({
        "status": "success",
        "data": queue_data
    }), 200


@admin_bp.route("/api/admin/moderation/experiences/<exp_id>/action", methods=["POST"])
def admin_moderate_experience_action_endpoint(exp_id: str):
    """
    Executes a moderation decision (approve, reject, flag, dismiss_report) on a submission.
    """
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    if admin_key != config.ADMIN_SECRET_KEY and user_role != "admin":
        return jsonify({
            "status": "error",
            "message": "Unauthorized. Administrative privilege required to perform moderation actions."
        }), 403

    payload = request.get_json(silent=True) or request.form.to_dict()
    action = payload.get("action")
    if not action:
        return jsonify({"status": "error", "message": "Moderation 'action' is required."}), 400

    reason = payload.get("reason", "")
    moderator_id = flask_session.get("user_id") or "admin"

    try:
        updated_experience = moderate_interview_experience(
            experience_id=exp_id,
            action=action,
            moderator_id=str(moderator_id),
            reason=reason
        )
        try:
            from utils.admin_audit_log_service import record_admin_audit_event

            record_admin_audit_event(
                actor_id=str(moderator_id),
                action=f"EXPERIENCE_{str(action).strip().upper()}",
                record_type="interview_experience",
                record_id=str(exp_id),
                summary=f"Moderated experience {exp_id}: {action}",
                metadata={"action": action, "reason": reason},
            )
        except Exception:
            pass
        return jsonify({
            "status": "success",
            "message": f"Successfully executed '{action}' on experience '{exp_id}'.",
            "experience": updated_experience
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Moderation error: {e}")
        return jsonify({"status": "error", "message": "Internal server error executing moderation."}), 500


@admin_bp.route("/api/admin/moderation/experiences/<exp_id>/logs", methods=["GET"])
def admin_experience_moderation_logs_endpoint(exp_id: str):
    """Retrieves full audit trail of moderation actions for a specific interview experience."""
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    if admin_key != config.ADMIN_SECRET_KEY and user_role != "admin":
        return jsonify({
            "status": "error",
            "message": "Unauthorized. Administrative privilege required."
        }), 403

    logs = get_experience_moderation_logs(exp_id)
    return jsonify({
        "status": "success",
        "experience_id": exp_id,
        "logs": logs
    }), 200


@admin_bp.route("/admin/moderation", methods=["GET"])
def admin_moderation_dashboard_view():
    """Unified admin moderation queue linking interview experiences and Placement Q&A reports (#252, #2222)."""
    if not _is_admin_request_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.placement_qa_service import get_qa_moderation_queue

    qa_status = (request.args.get("qa_status") or "flagged").strip().lower()
    exp_filter = (request.args.get("exp_status") or "all").strip().lower()
    qa_queue = get_qa_moderation_queue(status_filter=qa_status)
    exp_queue = get_moderation_queue(
        status_filter=None if exp_filter == "all" else exp_filter,
        flagged_only=(exp_filter == "flagged"),
        limit=50,
    )
    return render_template(
        "admin_moderation.html",
        qa_queue=qa_queue,
        exp_queue=exp_queue,
        qa_status=qa_status,
        exp_filter=exp_filter,
    )


@admin_bp.route("/api/admin/moderation/qa", methods=["GET"])
def api_admin_qa_moderation_queue():
    """Returns reported/flagged Placement Q&A posts for admin moderation (#2222)."""
    if not _is_admin_request_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.placement_qa_service import get_qa_moderation_queue

    status_filter = (request.args.get("status") or "flagged").strip().lower()
    limit = request.args.get("limit", 50, type=int)
    queue_data = get_qa_moderation_queue(status_filter=status_filter, limit=limit)
    return jsonify({"success": True, "data": queue_data}), 200


@admin_bp.route("/api/admin/moderation/qa/<target_type>/<target_id>/action", methods=["POST"])
@admin_bp.route("/admin/moderation/qa/<target_type>/<target_id>/action", methods=["POST"])
def api_admin_qa_moderation_action(target_type: str, target_id: str):
    """Executes moderation action (approve, dismiss_report, reject) on a reported Q&A post (#2222)."""
    if not _is_admin_request_authorized():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.input_validator import ValidationError
    from utils.placement_qa_service import moderate_qa_post

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    action = (payload.get("action") or "").strip().lower()
    reason = (payload.get("reason") or "").strip()
    moderator_id = flask_session.get("user_id") or "admin"

    try:
        result = moderate_qa_post(
            target_type=target_type,
            target_id=target_id,
            action=action,
            moderator_id=str(moderator_id),
            reason=reason,
        )
        try:
            from utils.admin_audit_log_service import record_admin_audit_event

            record_admin_audit_event(
                actor_id=str(moderator_id),
                action=f"QA_{action.upper()}",
                record_type=f"qa_{target_type}",
                record_id=str(target_id),
                summary=f"Moderated Q&A {target_type} {target_id}: {action}",
                metadata={"action": action, "reason": reason, "status": result.get("moderation_status")},
            )
        except Exception:
            pass
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404

    if request.is_json or request.path.startswith("/api/"):
        return jsonify(result), 200

    flash(f"Q&A post {target_id} updated ({result['moderation_status']}).", "success")
    return redirect(url_for("admin.admin_moderation_dashboard_view"))


@admin_bp.route("/admin/company-suggestions", methods=["GET"])
def admin_company_suggestions_view():
    """
    Maintainer Review Dashboard for Company Suggestions (#450).
    Displays unverified user suggestions alongside current verified information for maintainer review.
    """
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    is_admin = (admin_key == config.ADMIN_SECRET_KEY or user_role == "admin" or current_app.config.get("TESTING"))

    if not is_admin:
        flash("Unauthorized. Administrative privileges required to access the review portal.", "danger")
        return redirect(url_for("login"))

    status_filter = (request.args.get("status") or "pending").strip().lower()
    suggestions = list_company_suggestions(status=status_filter if status_filter != "all" else None)
    stats = get_suggestion_stats()

    return render_template(
        "admin_company_suggestions.html",
        suggestions=suggestions,
        stats=stats,
        current_status=status_filter,
    )


@admin_bp.route("/api/admin/feedback-summary", methods=["GET"])
def api_get_feedback_summary():
    """Retrieve aggregated feedback and inaccuracy statistics across all analyses."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    try:
        from utils.analysis_feedback_service import get_feedback_summary_statistics
        stats = get_feedback_summary_statistics()
        return jsonify({"success": True, "statistics": stats}), 200
    except Exception as e:
        logger.error(f"Error fetching feedback summary stats: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@admin_bp.route("/api/admin/database/backup/retention", methods=["GET", "POST"])
def api_admin_backup_retention():
    """
    Manages database backup retention policy evaluation and pruning (#247).
    GET: Evaluates backup inventory, age, and reclaimable space without deleting.
    POST: Prunes expired backups older than retention window while preserving recent backups.
    """
    admin_header = request.headers.get("X-Admin-Key")
    admin_session = flask_session.get("is_admin") or (flask_session.get("user", {}).get("role") == "admin")
    if not admin_session and admin_header != getattr(config, "ADMIN_SECRET_KEY", "admin-secret-key"):
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.backup_retention import evaluate_backup_retention, prune_expired_backups

    if request.method == "GET":
        retention_days = int(request.args.get("retention_days", 7))
        min_preserved = int(request.args.get("min_preserved", 3))
        eval_result = evaluate_backup_retention(
            retention_days=retention_days,
            min_preserved=min_preserved
        )
        return jsonify({
            "success": True,
            "data": eval_result
        }), 200

    if request.method == "POST":
        payload = request.get_json(silent=True) or request.form
        retention_days = int(payload.get("retention_days", 7))
        min_preserved = int(payload.get("min_preserved", 3))
        dry_run = bool(payload.get("dry_run", False))

        prune_result = prune_expired_backups(
            retention_days=retention_days,
            min_preserved=min_preserved,
            dry_run=dry_run
        )
        return jsonify({
            "success": True,
            "prune_result": prune_result
        }), 200


# =====================================================================
# BATCH ANALYTICS DASHBOARD ROUTES (#514)
# =====================================================================

@admin_bp.route("/admin/batch-analytics", methods=["GET"])
def batch_analytics_view():
    """Renders the placement coordinator batch analytics view (#514, #2942)."""
    is_admin = bool(
        _is_admin_request_authorized()
        or flask_session.get("user_role") in ["admin", "coordinator"]
        or flask_session.get("user_id") == "admin_user"
    )

    from utils.batch_analytics_service import BatchAnalyticsService
    year = request.args.get("graduation_year", type=int)
    department = request.args.get("department")

    metrics = BatchAnalyticsService.get_batch_metrics(
        graduation_year=year,
        department=department,
        is_admin=is_admin,
    )
    batches = BatchAnalyticsService.list_batches()

    return render_template(
        "batch_analytics.html",
        metrics=metrics,
        batches=batches
    )


@admin_bp.route("/api/admin/batch-analytics", methods=["GET"])
def api_get_batch_analytics():
    """Returns aggregated cohort metrics in JSON format (#514, #2942). Raw counts require admin."""
    is_admin = bool(
        _is_admin_request_authorized()
        or flask_session.get("user_role") in ["admin", "coordinator"]
        or flask_session.get("user_id") == "admin_user"
    )

    from utils.batch_analytics_service import BatchAnalyticsService
    year = request.args.get("graduation_year", type=int)
    department = request.args.get("department")

    metrics = BatchAnalyticsService.get_batch_metrics(
        graduation_year=year,
        department=department,
        is_admin=is_admin,
    )
    return jsonify({"status": "success", "is_admin": is_admin, "metrics": metrics}), 200


@admin_bp.route("/api/admin/batch-analytics/enroll", methods=["POST"])
def api_enroll_student_batch():
    """Enrolls or updates a student's graduation batch profile (#514)."""
    from utils.batch_analytics_service import BatchAnalyticsService
    payload = request.get_json(silent=True) or request.form.to_dict()

    user_id = payload.get("user_id")
    if not user_id:
        return jsonify({"status": "error", "message": "user_id is required"}), 400

    profile = BatchAnalyticsService.enroll_student_profile(
        user_id=user_id,
        graduation_year=int(payload.get("graduation_year", 2026)),
        department=payload.get("department", "Computer Science"),
        cgpa=float(payload.get("cgpa", 7.5)),
        placement_status=payload.get("placement_status", "seeking")
    )
    return jsonify({"status": "success", "profile": profile}), 201


# =====================================================================
# STUDENT BULK INVITATION ROUTES (#690)
# =====================================================================

def _check_admin_access() -> bool:
    """Verifies that the current requester has administrative credentials."""
    from utils.two_factor_policy import is_admin_2fa_required

    if flask_session.get("require_2fa_setup") and is_admin_2fa_required():
        return False

    admin_session = (
        flask_session.get("is_admin")
        or (flask_session.get("user", {}).get("role") == "admin")
        or flask_session.get("user_role") in ["admin", "coordinator"]
    )
    admin_header = request.headers.get("X-Admin-Key")
    admin_param = request.args.get("admin_key")
    configured_key = getattr(config, "ADMIN_SECRET_KEY", "admin-default-secret-key-2026")
    return bool(
        admin_session
        or (admin_header and admin_header == configured_key)
        or (admin_param and admin_param == configured_key)
    )


@admin_bp.route("/admin/invite-students", methods=["GET"])
@admin_bp.route("/admin/invitations", methods=["GET"])
def admin_invite_students_view():
    """Renders the placement officer student invitation and batch onboarding portal (#690)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.student_invitation_service import list_invitations
    status_filter = request.args.get("status", "all")
    search_query = request.args.get("search", "").strip()

    data = list_invitations(status_filter=status_filter, search_query=search_query)

    if request.is_json or request.headers.get("Accept") == "application/json":
        return jsonify({"success": True, "data": data}), 200

    return render_template(
        "admin_invite_students.html",
        invitations=data.get("invitations", []),
        counts=data.get("counts", {}),
        status_filter=status_filter,
        search_query=search_query,
    )


@admin_bp.route("/admin/invitations/template.csv", methods=["GET"])
@admin_bp.route("/admin/invite-students/template", methods=["GET"])
def admin_download_invitation_csv_template():
    """Provides a downloadable sample CSV template for bulk student onboarding (#690)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.student_invitation_service import generate_invitation_csv_template
    csv_text = generate_invitation_csv_template()
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=student_invitations_template.csv"},
    )


@admin_bp.route("/api/admin/invitations/preview", methods=["POST"])
def api_admin_preview_invitations_csv():
    """Parses and validates uploaded CSV and returns preview with error reporting (#690)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.student_invitation_service import parse_and_validate_invitation_csv

    csv_data = ""
    if "file" in request.files:
        uploaded_file = request.files["file"]
        if not uploaded_file.filename:
            return jsonify({"success": False, "error": "No file selected."}), 400
        csv_data = uploaded_file.read()
    else:
        payload = request.get_json(silent=True) or request.form
        csv_data = payload.get("csv_content", "")

    if not csv_data:
        return jsonify({"success": False, "error": "No CSV content provided."}), 400

    preview = parse_and_validate_invitation_csv(csv_data)
    status_code = 200 if preview.get("success") else 400
    return jsonify(preview), status_code


@admin_bp.route("/api/admin/invitations/send", methods=["POST"])
def api_admin_send_invitations():
    """Creates single-use, 14-day expiring invitations and dispatches emails (#690)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.student_invitation_service import (
        create_and_send_invitations,
        parse_and_validate_invitation_csv,
    )

    admin_id = flask_session.get("user_id") or "admin"
    client_ip = get_client_ip(request)

    candidate_rows = []
    if "file" in request.files:
        uploaded_file = request.files["file"]
        csv_data = uploaded_file.read()
        preview = parse_and_validate_invitation_csv(csv_data)
        if not preview.get("success") or not preview.get("valid_rows"):
            return jsonify({
                "success": False,
                "error": preview.get("error") or "No valid rows found in CSV.",
                "preview": preview,
            }), 400
        candidate_rows = preview["valid_rows"]
    else:
        payload = request.get_json(silent=True) or request.form
        candidate_rows = payload.get("rows") or []

    if not candidate_rows:
        return jsonify({"success": False, "error": "No candidate rows to invite."}), 400

    base_url = get_configured_base_url()
    result = create_and_send_invitations(
        candidate_rows=candidate_rows,
        admin_id=admin_id,
        base_url=base_url,
        ip_address=client_ip,
    )

    status_code = 200 if result.get("success") else 400
    return jsonify(result), status_code


@admin_bp.route("/api/admin/invitations/<invite_id>/revoke", methods=["POST"])
def api_admin_revoke_invitation(invite_id: str):
    """Revokes an active invitation link so it stops functioning (#690)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.student_invitation_service import revoke_invitation
    admin_id = flask_session.get("user_id") or "admin"
    payload = request.get_json(silent=True) or request.form
    reason = payload.get("reason", "Revoked by placement officer")

    result = revoke_invitation(
        invitation_id=invite_id,
        admin_id=admin_id,
        reason=reason,
        ip_address=get_client_ip(request),
    )
    status_code = 200 if result.get("success") else 400
    return jsonify(result), status_code


@admin_bp.route("/api/admin/invitations/<invite_id>/resend", methods=["POST"])
def api_admin_resend_invitation(invite_id: str):
    """Resends an invitation with a refreshed 14-day expiry window (#690)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.student_invitation_service import resend_invitation
    admin_id = flask_session.get("user_id") or "admin"

    result = resend_invitation(
        invitation_id=invite_id,
        admin_id=admin_id,
        base_url=get_configured_base_url(),
        ip_address=get_client_ip(request),
    )
    status_code = 200 if result.get("success") else 400
    return jsonify(result), status_code


@admin_bp.route("/admin/invitations/export.csv", methods=["GET"])
def admin_export_invitations_csv():
    """Exports invitation statuses with CSV formula injection sanitization (#690)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.student_invitation_service import export_invitations_csv
    status_filter = request.args.get("status")
    search_query = request.args.get("search")

    csv_data = export_invitations_csv(status_filter=status_filter, search_query=search_query)
    filename = f"student_invitations_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.csv"
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@admin_bp.route("/api/admin/invitations/audit-log", methods=["GET"])
def api_admin_invitations_audit_log():
    """Retrieves immutable admin invitation audit logs (#690)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.student_invitation_service import get_invitation_audit_logs
    limit = min(request.args.get("limit", 50, type=int), 200)
    logs = get_invitation_audit_logs(limit=limit)
    return jsonify({"success": True, "logs": logs}), 200


# =====================================================================
# FACULTY INTERVENTION QUEUE ROUTES (#786)
# =====================================================================

@admin_bp.route("/admin/intervention-queue", methods=["GET"])
@admin_bp.route("/admin/interventions", methods=["GET"])
def admin_faculty_intervention_queue_view():
    """
    Renders the faculty and placement coordinator intervention queue (#786).
    Identifies disengaged students, missed deadlines, stalled preparation,
    and repeated low interview evaluations with privacy-preserving explanations.
    """
    if not _check_admin_access():
        if request.is_json or request.headers.get("Accept") == "application/json":
            return jsonify({"success": False, "error": "Unauthorized: Coordinator access required."}), 403
        flash("Unauthorized: Placement coordinator or administrator access required.", "error")
        return redirect(url_for("auth.login"))

    from utils.faculty_intervention_service import FacultyInterventionService

    # Check if a scan should be run (or automatically scan if queue is empty or explicitly requested)
    should_scan = request.args.get("scan", "0") in ("1", "true", "True")
    if should_scan:
        FacultyInterventionService.scan_students_for_interventions()

    category_filter = request.args.get("category", "all")
    status_filter = request.args.get("status", "pending")
    urgency_filter = request.args.get("urgency", "all")
    search_query = request.args.get("search", "").strip()
    department_filter = request.args.get("department", "all")

    interventions = FacultyInterventionService.get_intervention_queue(
        category=None if category_filter == "all" else category_filter,
        status=None if status_filter == "all" else status_filter,
        urgency=None if urgency_filter == "all" else urgency_filter,
        search=search_query,
        department=None if department_filter == "all" else department_filter,
    )
    summary = FacultyInterventionService.get_intervention_summary_metrics()

    if request.is_json or request.headers.get("Accept") == "application/json":
        return jsonify({
            "success": True,
            "interventions": interventions,
            "summary": summary,
            "filters": {
                "category": category_filter,
                "status": status_filter,
                "urgency": urgency_filter,
                "search": search_query,
                "department": department_filter,
            }
        }), 200

    return render_template(
        "faculty_intervention_queue.html",
        interventions=interventions,
        summary=summary,
        selected_category=category_filter,
        selected_status=status_filter,
        selected_urgency=urgency_filter,
        search_query=search_query,
        selected_department=department_filter,
    )


@admin_bp.route("/api/admin/interventions", methods=["GET"])
def api_admin_get_interventions():
    """Returns intervention queue items and summary metrics in JSON format (#786)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Coordinator access required."}), 403

    from utils.faculty_intervention_service import FacultyInterventionService

    category_filter = request.args.get("category")
    status_filter = request.args.get("status", "pending")
    urgency_filter = request.args.get("urgency")
    search_query = request.args.get("search")
    department_filter = request.args.get("department")

    interventions = FacultyInterventionService.get_intervention_queue(
        category=category_filter,
        status=status_filter,
        urgency=urgency_filter,
        search=search_query,
        department=department_filter,
    )
    summary = FacultyInterventionService.get_intervention_summary_metrics()

    return jsonify({
        "success": True,
        "interventions": interventions,
        "summary": summary,
    }), 200


@admin_bp.route("/api/admin/interventions/<intervention_id>/action", methods=["POST"])
def api_admin_intervention_action(intervention_id: str):
    """
    Updates intervention status ('in_progress', 'resolved', 'dismissed', 'snoozed')
    and records faculty coordinator follow-up notes (#786).
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Coordinator access required."}), 403

    from utils.faculty_intervention_service import FacultyInterventionService

    payload = request.get_json(silent=True) or request.form.to_dict()
    new_status = payload.get("status", "").strip()
    notes = payload.get("notes", "").strip()
    snooze_days = int(payload.get("snooze_days", 7))
    actor = flask_session.get("user_name") or flask_session.get("user_id") or "Placement Coordinator"

    result = FacultyInterventionService.record_faculty_action(
        intervention_id=intervention_id,
        new_status=new_status,
        notes=notes,
        resolved_by=actor,
        snooze_days=snooze_days,
    )

    status_code = 200 if result.get("success") else 400
    return jsonify(result), status_code


@admin_bp.route("/api/admin/interventions/scan", methods=["POST"])
def api_admin_intervention_scan():
    """Triggers an on-demand scan across all student records (#786)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Coordinator access required."}), 403

    from utils.faculty_intervention_service import FacultyInterventionService

    stats = FacultyInterventionService.scan_students_for_interventions()
    summary = FacultyInterventionService.get_intervention_summary_metrics()

    return jsonify({
        "success": True,
        "stats": stats,
        "summary": summary,
        "message": f"Scan completed: {stats['scanned_students']} students evaluated.",
    }), 200


# =====================================================================
# FEATURE FLAG MANAGEMENT & AUDIT ROUTES (#854)
# =====================================================================

@admin_bp.route("/admin/feature-flags", methods=["GET"])
@admin_bp.route("/admin/flags", methods=["GET"])
def admin_feature_flags_view():
    """
    Renders the administrative feature flags dashboard (#854).
    Enables viewing registered and active flags, updating rollout percentage,
    toggling enabled state, and viewing audit logs.
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.feature_flags import feature_flags

    flags = feature_flags.list_flags()
    recent_logs = feature_flags.get_audit_logs(limit=30)

    enabled_count = sum(1 for f in flags if f["is_enabled"])
    disabled_count = len(flags) - enabled_count

    from utils.two_factor_policy import is_admin_2fa_required

    return render_template(
        "admin_feature_flags.html",
        flags=flags,
        recent_logs=recent_logs,
        enabled_count=enabled_count,
        disabled_count=disabled_count,
        total_count=len(flags),
        require_admin_2fa=is_admin_2fa_required(),
    )


@admin_bp.route("/api/admin/security/require-2fa", methods=["GET", "POST"])
@admin_bp.route("/admin/security/require-2fa", methods=["POST"])
def api_admin_require_2fa_setting():
    """Get or update the policy requiring Two-Factor Authentication for admin accounts (#993)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.two_factor_policy import is_admin_2fa_required, set_admin_2fa_required

    if request.method == "GET":
        return jsonify({"success": True, "require_admin_2fa": is_admin_2fa_required()}), 200

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    raw_val = payload.get("require_admin_2fa")
    if raw_val is None:
        raw_val = payload.get("require_2fa")
    if raw_val is None:
        raw_val = payload.get("enabled")
    if raw_val is None:
        return jsonify({"success": False, "error": "Missing 'require_admin_2fa' boolean setting."}), 400

    if isinstance(raw_val, str):
        new_val = raw_val.strip().lower() in ("true", "1", "yes", "on")
    else:
        new_val = bool(raw_val)

    admin_id = flask_session.get("user_id") or flask_session.get("user_name") or "admin"
    saved_val = set_admin_2fa_required(new_val, updated_by=str(admin_id))
    try:
        from utils.admin_audit_log_service import record_admin_audit_event

        record_admin_audit_event(
            actor_id=str(admin_id),
            action="SECURITY_2FA_POLICY_UPDATED",
            record_type="security_setting",
            record_id="require_admin_2fa",
            summary=f"Set require_admin_2fa to {saved_val}",
            metadata={"require_admin_2fa": saved_val},
        )
    except Exception:
        pass

    if request.is_json or request.path.startswith("/api/"):
        return jsonify({"success": True, "require_admin_2fa": saved_val}), 200

    flash(
        f"Admin Two-Factor Authentication requirement {'enabled' if saved_val else 'disabled'}.",
        "success",
    )
    return redirect(url_for("admin.admin_feature_flags_view"))


@admin_bp.route("/api/admin/feature-flags", methods=["GET"])
def api_admin_list_feature_flags():
    """Retrieves all feature flags with runtime state and rollout percentages (#854)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.feature_flags import feature_flags

    flags = feature_flags.list_flags()
    return jsonify({"success": True, "flags": flags, "total": len(flags)}), 200


@admin_bp.route("/api/admin/feature-flags/<flag_key>", methods=["POST"])
def api_admin_update_feature_flag(flag_key: str):
    """
    Updates or creates a feature flag's state, description, and rollout percentage (#854).
    Restricted strictly to administrators and logs audit records.
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.feature_flags import feature_flags

    payload = request.get_json(silent=True) or request.form.to_dict()
    is_enabled = payload.get("is_enabled")
    if is_enabled is None:
        return jsonify({"success": False, "error": "Missing 'is_enabled' field."}), 400

    if isinstance(is_enabled, str):
        is_enabled = is_enabled.lower() in ("true", "1", "yes", "on")
    else:
        is_enabled = bool(is_enabled)

    rollout_pct = payload.get("rollout_percentage", 100)
    try:
        rollout_pct = max(0, min(100, int(rollout_pct)))
    except (ValueError, TypeError):
        rollout_pct = 100

    description = payload.get("description")
    admin_id = flask_session.get("user_id") or flask_session.get("user_name") or "admin"
    client_ip = get_client_ip(request)

    success, message = feature_flags.set_flag(
        flag_key=flag_key,
        is_enabled=is_enabled,
        rollout_percentage=rollout_pct,
        description=description,
        admin_id=admin_id,
        ip_address=client_ip,
    )

    status_code = 200 if success else 400
    return jsonify({"success": success, "message": message}), status_code


@admin_bp.route("/api/admin/feature-flags/<flag_key>/audit-logs", methods=["GET"])
def api_admin_feature_flag_audit_logs(flag_key: str):
    """Retrieves change history for a given feature flag (#854)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.feature_flags import feature_flags

    limit = int(request.args.get("limit", 25))
    logs = feature_flags.get_audit_logs(flag_key=flag_key, limit=limit)
    return jsonify({"success": True, "logs": logs}), 200


@admin_bp.route("/api/admin/inactive-accounts/process", methods=["POST"])
def api_admin_process_inactive_accounts():
    """
    Triggers automated retention evaluation for inactive accounts (#888).
    Restricted to administrator access.
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.account_retention_service import process_inactive_accounts
    payload = request.get_json(silent=True) or request.form.to_dict()
    retention_days = (
        payload.get("retention_days")
        or payload.get("days")
        or request.args.get("retention_days")
        or request.args.get("days")
    )
    if retention_days is not None:
        try:
            retention_days = int(retention_days)
        except (ValueError, TypeError):
            retention_days = None
    dry_run = bool(payload.get("dry_run") or request.args.get("dry_run"))

    result = process_inactive_accounts(retention_days=retention_days, dry_run=dry_run)
    return jsonify({"success": True, "result": result}), 200


@admin_bp.route("/admin/backups/verification", methods=["GET"])
def admin_backup_verification_view():
    """Renders the database backup verification dashboard for administrators (#792)."""
    if not _check_admin_access():
        flash("Administrator privileges required.", "danger")
        return redirect(url_for("auth.login"))

    from utils.backup_verification_dashboard import get_backup_verification_summary
    summary = get_backup_verification_summary()
    return render_template("admin_backup_verification.html", summary=summary)



@admin_bp.route("/api/admin/backups/verification", methods=["GET"])
def api_admin_backup_verification_summary():
    """Returns backup verification metrics, file statuses, and staleness in JSON (#792)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized"}), 403

    from utils.backup_verification_dashboard import get_backup_verification_summary
    summary = get_backup_verification_summary()
    return jsonify(summary), 200


@admin_bp.route("/api/admin/backups/verify-single", methods=["GET"])
def api_admin_verify_single_backup():
    """Performs deep on-demand integrity verification for a single backup file (#792)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized"}), 403

    filename = request.args.get("filename", "")
    if not filename:
        return jsonify({"success": False, "error": "filename parameter is required"}), 400

    from utils.backup_verification_dashboard import verify_specific_backup
    result = verify_specific_backup(filename)
    status_code = 200 if result.get("success") else 404
    return jsonify(result), status_code

# =====================================================================
# DAILY AI OPERATION QUOTA & AUDIT TRAIL ROUTES (#923)
# =====================================================================

@admin_bp.route("/api/admin/quotas", methods=["GET"])
def api_admin_get_quota_status():
    """
    Returns daily quota limits and usage for a specific user (#923).
    Requires administrator access.
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    user_id = request.args.get("user_id", "").strip()
    if not user_id:
        return jsonify({"success": False, "error": "Missing user_id parameter."}), 400

    from utils.daily_quota_service import daily_quota_service, OP_ANALYSIS, OP_INTERVIEW_EVAL, OP_SUMMARY
    statuses = {
        OP_ANALYSIS: daily_quota_service.get_quota_status(user_id=user_id, operation=OP_ANALYSIS),
        OP_INTERVIEW_EVAL: daily_quota_service.get_quota_status(user_id=user_id, operation=OP_INTERVIEW_EVAL),
        OP_SUMMARY: daily_quota_service.get_quota_status(user_id=user_id, operation=OP_SUMMARY),
    }
    return jsonify({"success": True, "user_id": user_id, "quotas": statuses}), 200

# =====================================================================
# Urgent Announcements Management (#924)
# =====================================================================

@admin_bp.route("/admin/announcements", methods=["GET"])
def _extract_announcement_audience_filters(default_missing_to_empty: bool = False):
    """
    Extracts optional graduation-year and branch filters from JSON, form, or query args.
    When `default_missing_to_empty` is False (e.g. PATCH/PUT update), omitted keys return
    None so existing filters are preserved, while explicit empty/null clears them to [].
    """
    json_payload = request.get_json(silent=True)
    if isinstance(json_payload, dict):
        if "target_grad_years" in json_payload:
            years = json_payload.get("target_grad_years")
            years_val = [] if years is None else years
        elif "target_grad_year" in json_payload:
            years = json_payload.get("target_grad_year")
            years_val = [] if years is None else years
        else:
            years_val = [] if default_missing_to_empty else None

        if "target_branches" in json_payload:
            branches = json_payload.get("target_branches")
            branches_val = [] if branches is None else branches
        elif "target_branch" in json_payload:
            branches = json_payload.get("target_branch")
            branches_val = [] if branches is None else branches
        else:
            branches_val = [] if default_missing_to_empty else None

        return years_val, branches_val

    source = request.form if request.form else request.args
    if "target_grad_years" in source:
        vals = source.getlist("target_grad_years")
        years_val = vals if len(vals) > 1 else vals[0]
    elif "target_grad_year" in source:
        vals = source.getlist("target_grad_year")
        years_val = vals if len(vals) > 1 else vals[0]
    else:
        years_val = [] if default_missing_to_empty else None

    if "target_branches" in source:
        vals = source.getlist("target_branches")
        branches_val = vals if len(vals) > 1 else vals[0]
    elif "target_branch" in source:
        vals = source.getlist("target_branch")
        branches_val = vals if len(vals) > 1 else vals[0]
    else:
        branches_val = [] if default_missing_to_empty else None

    return years_val, branches_val


def admin_announcements_view():
    """
    Renders administrative portal to create and manage campus urgent announcements (#924, #1138).
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_service import (
        estimate_announcement_audience,
        get_announcement_audit_logs,
        get_available_audience_filters,
        list_all_announcements,
    )
    from utils.announcement_webhook_service import (
        get_webhook_channel,
        list_webhook_deliveries,
    )

    announcements = list_all_announcements(include_inactive=True)
    audit_logs = get_announcement_audit_logs(limit=30)
    audience_options = get_available_audience_filters()
    audience_preview = estimate_announcement_audience()
    webhook_channel = get_webhook_channel()
    webhook_deliveries = list_webhook_deliveries(limit=15)

    return render_template(
        "admin_announcements.html",
        announcements=announcements,
        audit_logs=audit_logs,
        total_count=len(announcements),
        active_count=sum(1 for a in announcements if a.get("is_active")),
        audience_options=audience_options,
        audience_preview=audience_preview,
        webhook_channel=webhook_channel,
        webhook_deliveries=webhook_deliveries,
    )


@admin_bp.route("/api/admin/announcements", methods=["GET"])
def api_admin_list_announcements():
    """Retrieves all announcements for admin management (#924)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_service import list_all_announcements
    announcements = list_all_announcements(include_inactive=True)
    return jsonify({"success": True, "announcements": announcements}), 200


@admin_bp.route("/api/admin/announcements/audience-preview", methods=["GET", "POST"])
def api_admin_announcement_audience_preview():
    """Estimates the audience count for candidate graduation-year and branch filters (#1138)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_service import estimate_announcement_audience

    target_grad_years, target_branches = _extract_announcement_audience_filters(
        default_missing_to_empty=True
    )
    try:
        preview = estimate_announcement_audience(
            target_grad_years=target_grad_years,
            target_branches=target_branches,
        )
        return jsonify({"success": True, **preview}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except Exception:
        logger.exception("Failed to preview announcement audience")
        return jsonify({"success": False, "error": "Failed to estimate audience size."}), 500


@admin_bp.route("/api/admin/announcements", methods=["POST"])
def api_admin_create_announcement():
    """Creates a new scheduled announcement (#924, #1138)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_service import create_announcement

    payload = request.get_json(silent=True) or request.form.to_dict()
    text = payload.get("text", "")
    severity = payload.get("severity", "info")
    start_time = payload.get("start_time")
    end_time = payload.get("end_time")
    link_url = payload.get("link_url")
    link_label = payload.get("link_label")
    is_active = payload.get("is_active", True)
    if isinstance(is_active, str):
        is_active = is_active.lower() in ("true", "1", "yes", "on")
    target_grad_years, target_branches = _extract_announcement_audience_filters(
        default_missing_to_empty=True
    )

    admin_id = flask_session.get("user_id") or flask_session.get("user_name") or "admin"
    client_ip = get_client_ip(request)

    try:
        announcement = create_announcement(
            admin_id=admin_id,
            text=text,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
            link_url=link_url,
            link_label=link_label,
            is_active=is_active,
            target_grad_years=target_grad_years,
            target_branches=target_branches,
            ip_address=client_ip,
        )
        webhook_deliveries = []
        try:
            from utils.announcement_webhook_service import dispatch_announcement_to_webhooks
            webhook_deliveries = dispatch_announcement_to_webhooks(announcement)
        except Exception as wh_err:
            logger.warning("Webhook broadcast error after announcement create: %s", wh_err)
        return jsonify({
            "success": True,
            "announcement": announcement,
            "webhook_deliveries": webhook_deliveries,
        }), 201
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except Exception:
        logger.exception("Failed to create announcement")
        return jsonify({"success": False, "error": "Internal server error creating announcement."}), 500


@admin_bp.route("/api/admin/announcements/<announcement_id>", methods=["PUT", "POST"])
@admin_bp.route("/api/admin/announcements/<announcement_id>/update", methods=["POST"])
def api_admin_update_announcement(announcement_id: str):
    """Updates an existing announcement (#924, #1138)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_service import update_announcement

    payload = request.get_json(silent=True) or request.form.to_dict()
    text = payload.get("text")
    severity = payload.get("severity")
    start_time = payload.get("start_time")
    end_time = payload.get("end_time")
    link_url = payload.get("link_url")
    link_label = payload.get("link_label")
    is_active = payload.get("is_active")
    if is_active is not None and isinstance(is_active, str):
        is_active = is_active.lower() in ("true", "1", "yes", "on")
    target_grad_years, target_branches = _extract_announcement_audience_filters(
        default_missing_to_empty=False
    )

    admin_id = flask_session.get("user_id") or flask_session.get("user_name") or "admin"
    client_ip = get_client_ip(request)

    try:
        updated = update_announcement(
            admin_id=admin_id,
            announcement_id=announcement_id,
            text=text,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
            link_url=link_url,
            link_label=link_label,
            is_active=is_active,
            target_grad_years=target_grad_years,
            target_branches=target_branches,
            ip_address=client_ip,
        )
        if not updated:
            return jsonify({"success": False, "error": "Announcement not found."}), 404
        webhook_deliveries = []
        try:
            from utils.announcement_webhook_service import dispatch_announcement_to_webhooks
            webhook_deliveries = dispatch_announcement_to_webhooks(updated)
        except Exception as wh_err:
            logger.warning("Webhook broadcast error after announcement update: %s", wh_err)
        return jsonify({
            "success": True,
            "announcement": updated,
            "webhook_deliveries": webhook_deliveries,
        }), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except Exception:
        logger.exception("Failed to update announcement")
        return jsonify({"success": False, "error": "Internal server error updating announcement."}), 500


@admin_bp.route("/api/admin/announcements/<announcement_id>", methods=["DELETE"])
@admin_bp.route("/api/admin/announcements/<announcement_id>/delete", methods=["POST"])
def api_admin_delete_announcement(announcement_id: str):
    """Deletes an announcement (#924)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_service import delete_announcement

    admin_id = flask_session.get("user_id") or flask_session.get("user_name") or "admin"
    client_ip = get_client_ip(request)

    deleted = delete_announcement(
        admin_id=admin_id,
        announcement_id=announcement_id,
        ip_address=client_ip,
    )
    if not deleted:
        return jsonify({"success": False, "error": "Announcement not found."}), 404
    return jsonify({"success": True, "message": "Announcement deleted successfully."}), 200


@admin_bp.route("/api/admin/announcements/audit-logs", methods=["GET"])
def api_admin_announcements_audit_logs():
    """Retrieves announcement audit logs (#924)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_service import get_announcement_audit_logs

    limit = request.args.get("limit", 50, type=int)
    announcement_id = request.args.get("announcement_id")
    logs = get_announcement_audit_logs(limit=limit, announcement_id=announcement_id)
    return jsonify({"success": True, "audit_logs": logs}), 200


@admin_bp.route("/api/admin/announcements/webhooks", methods=["GET"])
def api_admin_get_announcement_webhooks():
    """Return masked Slack/Discord webhook configuration and recent delivery status (#2225)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_webhook_service import get_webhook_channel, list_webhook_deliveries

    return jsonify({
        "success": True,
        "channel": get_webhook_channel(),
        "deliveries": list_webhook_deliveries(limit=20),
    }), 200


@admin_bp.route("/api/admin/announcements/webhooks", methods=["POST"])
def api_admin_save_announcement_webhook():
    """Save encrypted Slack or Discord webhook URL without echoing the raw secret (#2225)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_webhook_service import WebhookConfigError, save_webhook_channel

    payload = request.get_json(silent=True) or {}
    admin_id = flask_session.get("user_id") or flask_session.get("user_name") or "admin"
    enabled_raw = payload.get("enabled", True)
    enabled = enabled_raw.lower() in ("true", "1", "yes", "on") if isinstance(enabled_raw, str) else bool(enabled_raw)

    try:
        channel = save_webhook_channel(
            webhook_url=payload.get("webhook_url"),
            channel_type=payload.get("channel_type"),
            channel_label=payload.get("channel_label") or "Campus Announcements",
            enabled=enabled,
            updated_by=str(admin_id),
        )
        return jsonify({"success": True, "channel": channel}), 200
    except WebhookConfigError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@admin_bp.route("/api/admin/announcements/webhooks", methods=["DELETE"])
def api_admin_delete_announcement_webhook():
    """Delete the configured Slack/Discord announcement webhook channel (#2225)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_webhook_service import delete_webhook_channel

    deleted = delete_webhook_channel()
    return jsonify({"success": True, "deleted": deleted}), 200


@admin_bp.route("/api/admin/announcements/webhooks/test", methods=["POST"])
def api_admin_test_announcement_webhook():
    """Send a verification test message to the configured Slack/Discord webhook channel (#2225)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_webhook_service import WebhookConfigError, send_test_webhook_message

    try:
        delivery = send_test_webhook_message(base_url=request.host_url.rstrip("/"))
        status_code = 200 if delivery.get("status") == "delivered" else 502
        return jsonify({
            "success": delivery.get("status") == "delivered",
            "delivery": delivery,
        }), status_code
    except WebhookConfigError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@admin_bp.route("/api/admin/announcements/webhooks/retry/<delivery_id>", methods=["POST"])
def api_admin_retry_announcement_webhook(delivery_id: str):
    """Retry a failed announcement webhook delivery (#2225)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.announcement_webhook_service import retry_failed_deliveries

    retried = retry_failed_deliveries(delivery_id=delivery_id)
    if not retried:
        return jsonify({"success": False, "error": "Delivery record not found or channel removed."}), 404
    rec = retried[0]
    return jsonify({"success": rec.get("status") == "delivered", "delivery": rec}), 200


@admin_bp.route("/api/announcements/active", methods=["GET"])
def api_get_active_announcements():
    """Public endpoint to fetch active, scheduled, non-dismissed announcements (#924)."""
    from utils.announcement_service import get_active_announcements_for_request
    announcements = get_active_announcements_for_request()
    return jsonify({"success": True, "announcements": announcements}), 200


@admin_bp.route("/api/announcements/<announcement_id>/dismiss", methods=["POST"])
def api_dismiss_announcement(announcement_id: str):
    """Records announcement dismissal for the current user and/or session (#924)."""
    from utils.announcement_service import dismiss_announcement

    user_id = flask_session.get("user_id") or flask_session.get("user", {}).get("id")
    dismiss_announcement(
        announcement_id=announcement_id,
        user_id=str(user_id) if user_id else None,
        session=flask_session,
    )
    return jsonify({"success": True, "message": "Announcement dismissed."}), 200




@admin_bp.route("/api/admin/quotas/override", methods=["POST"])
def api_admin_override_quota():
    """
    Sets or raises a daily quota limit for a specific user and records an audit log (#923).
    Requires administrator access.
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict()
    user_id = payload.get("user_id", "").strip()
    operation = payload.get("operation", "").strip().lower()
    limit = payload.get("limit")
    reason = payload.get("reason", "").strip()

    if not user_id:
        return jsonify({"success": False, "error": "user_id is required."}), 400
    if not operation or operation not in ("analysis", "interview_eval", "summary"):
        return jsonify({"success": False, "error": "operation must be one of: analysis, interview_eval, summary."}), 400
    if limit is None:
        return jsonify({"success": False, "error": "limit is required."}), 400

    try:
        limit_val = max(0, int(limit))
    except (ValueError, TypeError):
        return jsonify({"success": False, "error": "limit must be a positive integer."}), 400

    admin_id = flask_session.get("user_id") or flask_session.get("user_name") or "admin"
    from utils.daily_quota_service import daily_quota_service
    res = daily_quota_service.set_user_limit_override(
        admin_id=admin_id,
        target_user_id=user_id,
        operation=operation,
        custom_limit=limit_val,
        reason=reason
    )
    return jsonify(res), 200


@admin_bp.route("/api/admin/quotas/reset", methods=["POST"])
def api_admin_reset_quota():
    """
    Resets the daily quota usage counter to 0 for a user today and records an audit log (#923).
    Requires administrator access.
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict()
    user_id = payload.get("user_id", "").strip()
    operation = payload.get("operation", "").strip().lower() or None
    reason = payload.get("reason", "").strip()

    if not user_id:
        return jsonify({"success": False, "error": "user_id is required."}), 400

    admin_id = flask_session.get("user_id") or flask_session.get("user_name") or "admin"
    from utils.daily_quota_service import daily_quota_service
    res = daily_quota_service.reset_user_daily_usage(
        admin_id=admin_id,
        target_user_id=user_id,
        operation=operation,
        reason=reason
    )
    return jsonify(res), 200


@admin_bp.route("/api/admin/quotas/audit-logs", methods=["GET"])
def api_admin_quota_audit_logs():
    """
    Returns audit trail records for daily quota overrides and resets (#923).
    Requires administrator access.
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    target_user_id = request.args.get("user_id", "").strip() or None
    limit = int(request.args.get("limit", 50))

    from utils.daily_quota_service import daily_quota_service
    logs = daily_quota_service.get_audit_logs(target_user_id=target_user_id, limit=limit)
    return jsonify({"success": True, "logs": logs, "count": len(logs)}), 200


# =====================================================================
# CONTENT-SECURITY-POLICY VIOLATION REPORTS ADMIN VIEW (#928)
# =====================================================================

@admin_bp.route("/admin/csp-violations", methods=["GET"])
def admin_csp_violations_view():
    """
    Renders the administrative CSP violation summary dashboard (#928).
    Shows grouped `(directive, blocked_host, count)` records without PII or query strings.
    """
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.csp_report_service import get_csp_violation_summaries

    directive_filter = request.args.get("directive", "").strip() or None
    data = get_csp_violation_summaries(directive_filter=directive_filter)
    return render_template("admin_csp_violations.html", data=data)


@admin_bp.route("/api/admin/csp-violations", methods=["GET"])
def api_admin_csp_violations():
    """Returns grouped CSP violation summaries in JSON for administrators (#928)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.csp_report_service import get_csp_violation_summaries

    directive_filter = request.args.get("directive", "").strip() or None
    limit = request.args.get("limit", 200, type=int) or 200
    data = get_csp_violation_summaries(directive_filter=directive_filter, limit=limit)
    return jsonify({"success": True, **data}), 200


@admin_bp.route("/api/admin/csp-violations/clear", methods=["POST"])
def api_admin_clear_csp_violations():
    """Clears stored CSP violation summary counts (#928)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.csp_report_service import clear_csp_violation_summaries

    deleted = clear_csp_violation_summaries()
    return jsonify({"success": True, "deleted": deleted}), 200


# =====================================================================
# COLLEGE & BRANCH VOCABULARY MODERATION & NORMALIZATION (#1149)
# =====================================================================

@admin_bp.route("/admin/vocabulary", methods=["GET"])
def admin_vocabulary_moderation_view():
    """Admin portal for reviewing 'Other' college/branch submissions and migrating free-text values (#1149)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.vocabulary_service import (
        list_vocabulary_submissions,
        load_branch_vocabulary,
        load_college_vocabulary,
        normalize_existing_profiles,
    )

    status_filter = (request.args.get("status") or "pending").strip().lower()
    kind_filter = (request.args.get("kind") or "all").strip().lower()
    submissions = list_vocabulary_submissions(
        status=status_filter,
        kind=kind_filter if kind_filter in ("college", "branch") else None,
    )
    dry_run_report = normalize_existing_profiles(dry_run=True)

    return render_template(
        "admin_vocabulary_moderation.html",
        submissions=submissions,
        status_filter=status_filter,
        kind_filter=kind_filter,
        dry_run_report=dry_run_report,
        branches=load_branch_vocabulary(),
        colleges=load_college_vocabulary(),
    )


@admin_bp.route("/api/admin/vocabulary/submissions", methods=["GET"])
def api_admin_vocabulary_submissions():
    """Lists submitted custom 'Other' college/branch moderation items (#1149)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.vocabulary_service import list_vocabulary_submissions

    status_filter = (request.args.get("status") or "pending").strip().lower()
    kind_filter = (request.args.get("kind") or "").strip().lower() or None
    submissions = list_vocabulary_submissions(status=status_filter, kind=kind_filter)
    return jsonify({"success": True, "submissions": submissions}), 200


@admin_bp.route("/api/admin/vocabulary/submissions/<submission_id>/moderate", methods=["POST"])
@admin_bp.route("/admin/vocabulary/submissions/<submission_id>/moderate", methods=["POST"])
def api_admin_moderate_vocabulary_submission(submission_id: str):
    """Approves, merges into a canonical name, or rejects a custom 'Other' submission (#1149)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.vocabulary_service import moderate_vocabulary_submission

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}
    action = (payload.get("action") or "").strip().lower()
    mapped_canonical = (payload.get("mapped_canonical") or "").strip() or None
    admin_id = flask_session.get("user_id") or "admin"

    try:
        result = moderate_vocabulary_submission(
            submission_id=submission_id,
            action=action,
            mapped_canonical=mapped_canonical,
            reviewed_by=str(admin_id),
        )
        try:
            from utils.admin_audit_log_service import record_admin_audit_event

            record_admin_audit_event(
                actor_id=str(admin_id),
                action=f"VOCABULARY_{action.upper()}",
                record_type="vocabulary_submission",
                record_id=str(submission_id),
                summary=f"Moderated vocabulary submission {submission_id}: {action}",
                metadata={"status": result.get("status"), "mapped_canonical": result.get("mapped_canonical")},
            )
        except Exception:
            pass
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404

    if request.is_json or request.path.startswith("/api/"):
        return jsonify({"success": True, **result}), 200

    flash(f"Submission {result['status']} ({result.get('mapped_canonical') or result['raw_value']}).", "success")
    return redirect(url_for("admin.admin_vocabulary_moderation_view"))


@admin_bp.route("/api/admin/vocabulary/normalize", methods=["POST"])
@admin_bp.route("/admin/vocabulary/normalize", methods=["POST"])
def api_admin_normalize_vocabulary():
    """Previews (`dry_run=true`) or applies (`dry_run=false`) profile vocabulary normalization (#1149)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.vocabulary_service import normalize_existing_profiles

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}
    raw_dry = payload.get("dry_run", True)
    dry_run = raw_dry.strip().lower() in ("true", "1", "yes", "on") if isinstance(raw_dry, str) else bool(raw_dry)

    report = normalize_existing_profiles(dry_run=dry_run)
    if request.is_json or request.path.startswith("/api/"):
        return jsonify({"success": True, **report}), 200

    flash(
        f"Vocabulary normalization {'preview' if dry_run else 'applied'}: "
        f"{report['updates_planned']} planned, {report['updates_applied']} applied.",
        "success",
    )
    return redirect(url_for("admin.admin_vocabulary_moderation_view"))


# =====================================================================
# ADMIN COMPANY CSV BULK IMPORT ROUTES (#1137)
# =====================================================================

def _read_csv_upload_input(max_bytes: int):
    """Reads CSV bytes/string, optional filename, and JSON/form options within max_bytes."""
    if "file" in request.files:
        uploaded = request.files["file"]
        filename = (uploaded.filename or "").strip() or "upload.csv"
        if not uploaded.filename:
            return None, None, {}, "No CSV file selected."
        raw_bytes = uploaded.read(max_bytes + 1)
        if not raw_bytes:
            return None, filename, {}, "The uploaded CSV file is empty."
        options = request.form.to_dict() if request.form else {}
        return raw_bytes, filename, options, None

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}
    csv_text = payload.get("csv_content", "")
    filename = payload.get("filename") or "pasted.csv"
    if not csv_text or not str(csv_text).strip():
        return None, filename, payload, "No CSV content provided."
    return str(csv_text), str(filename), payload, None


def _read_company_csv_request_input():
    """Reads CSV bytes/string, optional filename, and JSON/form options from the request."""
    from utils.company_csv_import_service import MAX_CSV_FILE_BYTES
    return _read_csv_upload_input(MAX_CSV_FILE_BYTES)


@admin_bp.route("/admin/companies/import", methods=["GET"])
def admin_company_import_view():
    """Renders the admin-only CSV bulk company import page with validation preview (#1137)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_csv_import_service import (
        MAX_CSV_FILE_BYTES,
        MAX_CSV_IMPORT_ROWS,
        get_company_import_audit_logs,
    )
    from utils.company_profile_manager import ensure_company_profiles_table
    from utils.database import get_db_connection

    audit_logs = get_company_import_audit_logs(limit=30)
    company_count = 0
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM company_profiles")
        row = cur.fetchone()
        company_count = int(row[0]) if row else 0

    return render_template(
        "admin_company_import.html",
        audit_logs=audit_logs,
        company_count=company_count,
        max_file_mb=max(1, MAX_CSV_FILE_BYTES // (1024 * 1024)),
        max_rows=MAX_CSV_IMPORT_ROWS,
    )


@admin_bp.route("/admin/companies/import/template.csv", methods=["GET"])
def admin_download_company_import_template():
    """Downloads a sample CSV template for bulk company onboarding (#1137)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_csv_import_service import generate_company_import_template_csv

    csv_text = generate_company_import_template_csv()
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=company_import_template.csv"},
    )


@admin_bp.route("/admin/companies/export.csv", methods=["GET"])
def admin_export_companies_csv():
    """Exports existing company profiles as CSV with formula-injection protection (#1137)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_csv_import_service import export_companies_to_csv

    csv_data = export_companies_to_csv()
    filename = f"companies_export_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.csv"
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@admin_bp.route("/api/admin/companies/import/preview", methods=["POST"])
def api_admin_preview_company_csv():
    """Validates and classifies uploaded company CSV rows without modifying the database (#1137)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_csv_import_service import parse_and_preview_company_csv

    csv_data, _filename, _options, err = _read_company_csv_request_input()
    if err or csv_data is None:
        return jsonify({"success": False, "error": err or "Invalid CSV upload."}), 400

    preview = parse_and_preview_company_csv(csv_data)
    status_code = 200 if preview.get("success") else 400
    return jsonify(preview), status_code


@admin_bp.route("/api/admin/companies/import/confirm", methods=["POST"])
def api_admin_confirm_company_csv_import():
    """Applies a validated company CSV import only upon explicit admin confirmation (#1137)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_csv_import_service import apply_company_csv_import

    csv_data, filename, options, err = _read_company_csv_request_input()
    if err or csv_data is None:
        return jsonify({"success": False, "error": err or "Invalid CSV upload."}), 400

    raw_confirm = options.get("confirm", True)
    confirmed = (
        raw_confirm.strip().lower() in ("true", "1", "yes", "on")
        if isinstance(raw_confirm, str)
        else bool(raw_confirm)
    )
    if not confirmed:
        return jsonify({
            "success": False,
            "error": "Explicit confirmation is required before importing companies.",
        }), 400

    duplicate_strategy = (options.get("duplicate_strategy") or "skip").strip().lower()
    admin_id = flask_session.get("user_id") or flask_session.get("user_name") or "admin"
    client_ip = request.headers.get("X-Forwarded-For", request.remote_addr)

    try:
        result = apply_company_csv_import(
            csv_content=csv_data,
            admin_id=str(admin_id),
            duplicate_strategy=duplicate_strategy,
            ip_address=client_ip,
            filename=filename,
        )
        status_code = 200 if result.get("success") else 400
        return jsonify(result), status_code
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception:
        logger.exception("Failed to apply company CSV import")
        return jsonify({"success": False, "error": "Internal error applying company CSV import."}), 500


@admin_bp.route("/api/admin/companies/import/export-issues.csv", methods=["POST"])
def api_admin_export_company_import_issues():
    """Exports preview invalid and duplicate rows safely with CSV injection neutralization (#1137)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_csv_import_service import (
        export_preview_issues_csv,
        parse_and_preview_company_csv,
    )

    payload = request.get_json(silent=True) or {}
    if isinstance(payload, dict) and payload.get("csv_content"):
        preview = parse_and_preview_company_csv(str(payload["csv_content"]))
        if not preview.get("success"):
            return jsonify({"success": False, "error": preview.get("error") or "Invalid CSV."}), 400
        dup_rows = preview.get("duplicate_rows", [])
        inv_rows = preview.get("invalid_rows", [])
    else:
        dup_rows = payload.get("duplicate_rows") or []
        inv_rows = payload.get("invalid_rows") or []

    csv_data = export_preview_issues_csv(duplicate_rows=dup_rows, invalid_rows=inv_rows)
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=company_import_issues.csv"},
    )


@admin_bp.route("/api/admin/companies/import/audit-logs", methods=["GET"])
def api_admin_company_import_audit_logs():
    """Retrieves immutable admin bulk company import audit logs (#1137)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_csv_import_service import get_company_import_audit_logs

    limit = request.args.get("limit", 50, type=int)
    logs = get_company_import_audit_logs(limit=limit)
    return jsonify({"success": True, "audit_logs": logs}), 200


# =====================================================================
# ADMIN BULK INTERVIEW QUESTION CSV IMPORT ROUTES (#2224)
# =====================================================================

@admin_bp.route("/admin/questions/import", methods=["GET"])
def admin_question_import_view():
    """Renders the admin-only bulk interview questions CSV import page (#2224)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.question_csv_import_service import (
        DEFAULT_QUESTIONS_PATH,
        MAX_QUESTION_CSV_BYTES,
        MAX_QUESTION_IMPORT_ROWS,
        MAX_QUESTION_LENGTH,
        MIN_QUESTION_LENGTH,
        _load_existing_questions,
    )

    question_count = len(_load_existing_questions(DEFAULT_QUESTIONS_PATH))
    return render_template(
        "admin_question_import.html",
        question_count=question_count,
        max_file_mb=max(1, MAX_QUESTION_CSV_BYTES // (1024 * 1024)),
        max_rows=MAX_QUESTION_IMPORT_ROWS,
        min_len=MIN_QUESTION_LENGTH,
        max_len=MAX_QUESTION_LENGTH,
    )


@admin_bp.route("/admin/questions/import/template.csv", methods=["GET"])
def admin_download_question_import_template():
    """Downloads a sample CSV template for bulk interview question import (#2224)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.question_csv_import_service import generate_question_import_template_csv

    csv_text = generate_question_import_template_csv()
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=question_import_template.csv"},
    )


@admin_bp.route("/api/admin/questions/import/preview", methods=["POST"])
def api_admin_preview_question_csv():
    """Validates and previews question CSV rows without modifying data files (#2224)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.question_csv_import_service import (
        MAX_QUESTION_CSV_BYTES,
        parse_and_preview_question_csv,
    )

    csv_data, _filename, _options, err = _read_csv_upload_input(MAX_QUESTION_CSV_BYTES)
    if err or csv_data is None:
        return jsonify({"success": False, "error": err or "Invalid CSV upload."}), 400

    preview = parse_and_preview_question_csv(csv_data)
    return jsonify(preview), (200 if preview.get("success") else 400)


@admin_bp.route("/api/admin/questions/import/confirm", methods=["POST"])
def api_admin_confirm_question_csv_import():
    """Applies validated non-duplicate question CSV rows upon admin confirmation (#2224)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.question_csv_import_service import (
        MAX_QUESTION_CSV_BYTES,
        apply_question_csv_import,
    )

    csv_data, _filename, options, err = _read_csv_upload_input(MAX_QUESTION_CSV_BYTES)
    if err or csv_data is None:
        return jsonify({"success": False, "error": err or "Invalid CSV upload."}), 400

    raw_confirm = options.get("confirm", True)
    confirmed = (
        raw_confirm.strip().lower() in ("true", "1", "yes", "on")
        if isinstance(raw_confirm, str)
        else bool(raw_confirm)
    )
    if not confirmed:
        return jsonify({
            "success": False,
            "error": "Explicit confirmation is required before importing questions.",
        }), 400

    result = apply_question_csv_import(csv_data)
    if result.get("success"):
        try:
            from utils.admin_audit_log_service import record_admin_audit_event

            admin_id = flask_session.get("user_id") or "admin"
            record_admin_audit_event(
                actor_id=str(admin_id),
                action="QUESTION_BANK_IMPORTED",
                record_type="question_bank",
                record_id="interview_questions.json",
                summary=f"Imported {result.get('imported_count', 0)} question(s) via CSV",
                metadata={"imported_count": result.get("imported_count", 0)},
            )
        except Exception:
            pass
    return jsonify(result), (200 if result.get("success") else 400)


@admin_bp.route("/api/dev/reset-demo", methods=["POST"])
def api_reset_demo():
    """
    Development-only HTTP endpoint to reload demo data (#2081).
    Refuses with HTTP 403 outside development/testing environments.
    """
    from utils.demo_manager import DemoResetEnvironmentError, reset_demo_data

    try:
        summary = reset_demo_data()
        return jsonify(summary), 200
    except DemoResetEnvironmentError as exc:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Environment Not Allowed",
                    "message": str(exc),
                }
            ),
            403,
        )


# ==============================================================================
# ADMIN COMPANY GUIDE VERSIONING, REVIEW & ROLLBACK (#2723)
# ==============================================================================

def _resolve_admin_actor_id(payload: Optional[Dict[str, Any]] = None, fallback: str = "admin") -> str:
    data = payload if isinstance(payload, dict) else {}
    return str(
        request.headers.get("X-Admin-Actor")
        or data.get("reviewer_id")
        or data.get("author_id")
        or data.get("actor_id")
        or flask_session.get("user_id")
        or flask_session.get("username")
        or flask_session.get("user", {}).get("email")
        or fallback
    ).strip()


@admin_bp.route("/admin/companies/versions", methods=["GET"])
def admin_company_versions_view():
    """Renders the Admin Company Guide Version History, Two-Admin Review & Rollback Dashboard (#2723)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_guide_versioning import (
        is_company_guide_review_enabled,
        list_company_guide_audit_logs,
        list_company_guide_versions,
        list_pending_company_guide_versions,
    )
    from utils.company_profile_manager import get_company_profile_by_id, list_company_profiles, seed_default_company_profiles

    seed_default_company_profiles()
    companies = list_company_profiles(active_only=False, include_unapproved=True)
    selected_company_id = (request.args.get("company_id") or "").strip()
    if not selected_company_id and companies:
        selected_company_id = companies[0]["id"]

    selected_company = (
        get_company_profile_by_id(selected_company_id, include_unapproved=True)
        if selected_company_id
        else None
    )
    versions = list_company_guide_versions(selected_company_id) if selected_company_id else []
    pending_versions = list_pending_company_guide_versions()
    audit_logs = list_company_guide_audit_logs(company_id=selected_company_id or None, limit=30)

    return render_template(
        "admin_company_versions.html",
        companies=companies,
        selected_company=selected_company,
        selected_company_id=selected_company_id,
        versions=versions,
        pending_versions=pending_versions,
        audit_logs=audit_logs,
        review_enabled=is_company_guide_review_enabled(),
    )


@admin_bp.route("/api/admin/companies/review-setting", methods=["GET", "POST"])
def api_admin_company_review_setting():
    """Reads or toggles the runtime two-admin review requirement for company guide edits (#2723)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_guide_versioning import (
        is_company_guide_review_enabled,
        set_company_guide_review_required,
    )

    if request.method == "GET":
        return jsonify({
            "success": True,
            "review_enabled": is_company_guide_review_enabled(),
        }), 200

    payload = request.get_json(silent=True) or request.form.to_dict()
    raw_enabled = payload.get("enabled")
    enabled = (
        raw_enabled.strip().lower() in ("1", "true", "yes", "on")
        if isinstance(raw_enabled, str)
        else bool(raw_enabled)
    )
    actor = _resolve_admin_actor_id(payload)
    saved = set_company_guide_review_required(enabled, admin_id=actor)
    return jsonify({"success": True, "review_enabled": saved}), 200


@admin_bp.route("/api/admin/companies/pending-versions", methods=["GET"])
def api_admin_pending_company_versions():
    """Lists all pending company guide edits awaiting second-admin approval (#2723)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_guide_versioning import list_pending_company_guide_versions

    pending = list_pending_company_guide_versions()
    return jsonify({"success": True, "pending_versions": pending, "count": len(pending)}), 200


@admin_bp.route("/api/admin/companies/<company_id>/versions", methods=["GET"])
def api_admin_company_versions(company_id: str):
    """Returns version history and audit logs for a company guide (#2723)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    from utils.company_guide_versioning import (
        is_company_guide_review_enabled,
        list_company_guide_audit_logs,
        list_company_guide_versions,
    )
    from utils.company_profile_manager import get_company_profile_by_id

    profile = get_company_profile_by_id(company_id, include_unapproved=True)
    if not profile:
        return jsonify({"success": False, "error": f"Company '{company_id}' not found."}), 404

    versions = list_company_guide_versions(company_id)
    audit_logs = list_company_guide_audit_logs(company_id=company_id, limit=50)
    return jsonify({
        "success": True,
        "company": profile,
        "review_enabled": is_company_guide_review_enabled(),
        "versions": versions,
        "audit_logs": audit_logs,
    }), 200


@admin_bp.route("/api/admin/companies/<company_id>/edit", methods=["POST"])
def api_admin_edit_company_versioned(company_id: str):
    """Submits a versioned company guide edit with required author and reason (#2723)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict()
    reason = (payload.get("reason") or payload.get("change_reason") or "").strip()
    if not reason:
        return jsonify({"success": False, "error": "A change reason is required for versioned edits."}), 400

    author_id = _resolve_admin_actor_id(payload)
    raw_review = payload.get("require_review")
    require_review = (
        raw_review.strip().lower() in ("1", "true", "yes", "on")
        if isinstance(raw_review, str)
        else raw_review
    )

    from utils.company_profile_manager import update_company_profile

    try:
        res = update_company_profile(
            company_id,
            payload,
            author_id=author_id,
            reason=reason,
            require_review=require_review,
        )
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400

    if not res:
        return jsonify({"success": False, "error": f"Company '{company_id}' not found."}), 404

    is_pending = bool(res.get("pending_review"))
    return jsonify({
        "success": True,
        "pending_review": is_pending,
        "company": res,
        "version": res.get("pending_version") or res.get("version"),
    }), (202 if is_pending else 200)


@admin_bp.route("/api/admin/companies/versions/<version_id>/approve", methods=["POST"])
def api_admin_approve_company_version(version_id: str):
    """Approves a pending company guide edit by a second admin and publishes it live (#2723)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    reviewer_id = _resolve_admin_actor_id(payload)
    review_notes = (payload.get("review_notes") or payload.get("notes") or "").strip()

    from utils.company_guide_versioning import approve_company_guide_version

    try:
        approved = approve_company_guide_version(
            version_id=version_id,
            reviewer_id=reviewer_id,
            review_notes=review_notes,
            enforce_two_admin=True,
        )
        return jsonify({"success": True, "version": approved}), 200
    except PermissionError as pe:
        return jsonify({"success": False, "error": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@admin_bp.route("/api/admin/companies/versions/<version_id>/reject", methods=["POST"])
def api_admin_reject_company_version(version_id: str):
    """Rejects a pending company guide edit while preserving live student-facing data (#2723)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    reviewer_id = _resolve_admin_actor_id(payload)
    review_notes = (payload.get("review_notes") or payload.get("reason") or "").strip()

    from utils.company_guide_versioning import reject_company_guide_version

    try:
        rejected = reject_company_guide_version(
            version_id=version_id,
            reviewer_id=reviewer_id,
            review_notes=review_notes,
        )
        return jsonify({"success": True, "version": rejected}), 200
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400


@admin_bp.route("/api/admin/companies/<company_id>/rollback", methods=["POST"])
def api_admin_rollback_company_version(company_id: str):
    """Rolls back a company guide to a prior approved version and logs the action (#2723)."""
    if not _check_admin_access():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    actor_id = _resolve_admin_actor_id(payload)
    reason = (payload.get("reason") or "Rollback to previous approved version").strip()
    target_version = payload.get("target_version")
    target_version_id = payload.get("target_version_id")

    from utils.company_guide_versioning import rollback_company_guide

    try:
        result = rollback_company_guide(
            company_id=company_id,
            target_version=int(target_version) if target_version is not None else None,
            target_version_id=target_version_id,
            actor_id=actor_id,
            reason=reason,
        )
        return jsonify({"success": True, **result}), 200
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
