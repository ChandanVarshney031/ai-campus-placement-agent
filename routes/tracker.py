"""
Tracker feature area routes & endpoints (#553).
Handles job application pipelines, calendar integration, reminders, and checklists.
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
    abort,
)
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import RequestEntityTooLarge, HTTPException
from utils.rate_limiter import rate_limit
from utils.feature_flags import require_feature_flag
from utils.migrations import run_database_migrations, get_migration_status
import config
from utils.email_service import EmailNotificationService
from utils.database import (
    MAX_BULK_BATCH_SIZE,
    merge_imported_application_into_existing,
    update_imported_application,
    merge_job_applications,
    bulk_add_application_tag,
    bulk_delete_applications,
    bulk_export_applications_csv,
    bulk_update_application_status,
    cancel_calendar_event,
    delete_calendar_event,
    delete_job_application,
    delete_skill_self_assessment,
    export_job_applications_csv,
    export_job_applications_json,
    export_job_applications_markdown,
    get_application_funnel_analytics,
    get_application_stage_counts,
    get_calendar_events,
    get_company_checklist,
    get_default_technical_skills_catalog,
    get_job_application_by_id,
    get_job_applications,
    get_job_applications_export_summary,
    get_recent_preparation_activities,
    get_streak_calendar,
    get_student_skill_self_assessments,
    get_student_streak,
    get_student_versions,
    get_user_leaderboard_opt_in,
    get_user_placement_history,
    record_preparation_activity,
    reset_company_checklist,
    save_calendar_event,
    save_company_checklist,
    save_job_application,
    save_skill_self_assessment,
    set_user_leaderboard_opt_in,
    update_calendar_event,
    update_job_application,
    update_job_application_status,
)
from utils.application_stage_undo import (
    create_stage_undo_token,
    consume_stage_undo_token,
)
from utils.deadline_reminders import (
    acknowledge_deadline_reminder,
    get_email_notification_preferences,
    get_student_deadline_preferences,
    list_student_reminders,
    scan_and_generate_student_reminders,
    send_upcoming_deadline_reminders,
    update_student_deadline_preferences,
)
from utils.company_profile_manager import enrich_company_hiring_guide
from .common import (
    APPLICATION_IMPORT_FIELDS,
    APPLICATION_STAGES,
    _APPLICATION_IMPORT_PREVIEWS,
    _find_application_import_duplicate,
    _application_import_student_id,
    _build_application_import_preview,
    _summarize_application_import_preview,
    _ics_escape,
    _ics_fold_line,
    _read_application_import_csv,
    _resume_link_snapshot,
    _suggest_application_import_mapping,
    email_service,
    get_available_companies,
    get_db_connection,
)
from utils.application_csv_import_service import parse_csv_content as _parse_application_csv_content
from utils.application_duplicate_service import evaluate_application_duplicate_gate
from utils.password_security import evaluate_password_strength
from utils.pagination import Pagination
from utils.cohort_analytics import CohortAnalyticsService
from utils.resume_pii_service import pii_service, REDACTION_TOKENS
from utils.readiness_timeline_service import (
    get_placement_activity_timeline,
    get_readiness_effort_summary,
    log_placement_activity,
    ALL_CATEGORIES,
    CATEGORY_META,
)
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
from agents.follow_up_note_agent import (
    FOLLOW_UP_TONES,
    FollowUpNoteAgent,
    NOTE_TYPES,
    validate_follow_up_inputs,
)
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

tracker_bp = Blueprint("tracker", __name__)


def _current_streak_student_id():
    return (
        flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )


@tracker_bp.route("/streak", methods=["GET"])
def streak_tracker_view():
    from utils.user_timezone_service import COMMON_TIMEZONES, get_user_timezone_metadata

    student_id = _current_streak_student_id()
    browser_tz = (flask_session.get("user_timezone") or "").strip() or None
    tz_info = get_user_timezone_metadata(student_id, browser_timezone=browser_tz)
    year = request.args.get("year", type=int)
    month = request.args.get("month", type=int)
    streak = get_student_streak(student_id, timezone_name=tz_info["timezone_id"])
    calendar = get_streak_calendar(student_id, year=year, month=month, timezone_name=tz_info["timezone_id"])
    recent_activities = get_recent_preparation_activities(student_id, limit=15)
    milestones = [
        {"days": 3, "name": "3-Day Spark", "icon": "fa-bolt", "unlocked": streak["longest_streak"] >= 3},
        {"days": 7, "name": "7-Day Flame", "icon": "fa-fire", "unlocked": streak["longest_streak"] >= 7},
        {"days": 14, "name": "14-Day Torch", "icon": "fa-fire-flame-curved", "unlocked": streak["longest_streak"] >= 14},
        {"days": 30, "name": "30-Day Firestorm", "icon": "fa-crown", "unlocked": streak["longest_streak"] >= 30},
    ]
    informative_message = (
        "You haven't started your preparation streak yet! Complete a meaningful activity "
        "— like analyzing your resume, practicing DSA problems, completing a company checklist item, "
        "or taking a mock interview — to ignite your streak today."
    ) if not streak.get("has_started") else None

    return render_template(
        "streak.html",
        streak=streak,
        calendar=calendar,
        recent_activities=recent_activities,
        student_id=student_id,
        informative_message=informative_message,
        milestones=milestones,
        timezone_info=tz_info,
        available_timezones=COMMON_TIMEZONES,
    )


@tracker_bp.route("/api/streak", methods=["GET"])
def api_get_student_streak():
    student_id = _current_streak_student_id()
    browser_tz = (flask_session.get("user_timezone") or "").strip() or None
    streak = get_student_streak(student_id, browser_timezone=browser_tz)
    return jsonify({
        "success": True,
        "streak": streak,
        "message": "Streak retrieved successfully",
    }), 200


@tracker_bp.route("/api/streak/calendar", methods=["GET"])
def api_get_streak_calendar():
    student_id = _current_streak_student_id()
    browser_tz = (flask_session.get("user_timezone") or "").strip() or None
    calendar = get_streak_calendar(
        student_id,
        year=request.args.get("year", type=int),
        month=request.args.get("month", type=int),
        browser_timezone=browser_tz,
    )
    return jsonify({"success": True, "calendar": calendar}), 200


@tracker_bp.route("/api/preparation/streak", methods=["POST"])
def api_calculate_preparation_streak():
    """Calculates a preparation streak with the configured grace period."""
    from utils.streak_grace_service import calculate_streak_with_grace
    from utils.user_timezone_service import get_user_timezone

    data = request.get_json(silent=True) or {}
    student_id = _current_streak_student_id()
    tz_name = (
        data.get("timezone_name")
        or get_user_timezone(student_id, browser_timezone=flask_session.get("user_timezone"))
    )
    streak = calculate_streak_with_grace(
        data.get("activity_dates", []),
        data.get("current_date"),
        grace_days_allowed=int(data.get("grace_days", 1)),
        timezone_name=tz_name,
    )
    return jsonify({"status": "success", "streak": streak}), 200


@tracker_bp.route("/leaderboard", methods=["GET"])
@require_feature_flag("peer_leaderboard")
def leaderboard():
    """
    Renders the anonymized campus placement leaderboard showcasing
    cohort statistics, top 3 podium, and department/batch standings with pagination (#152).
    """
    branch = request.args.get("branch", "all").strip()
    year = request.args.get("year", "all").strip()
    search = request.args.get("search", "").strip()
    current_analysis_id = request.args.get("analysis_id", "").strip() or None
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 10, type=int)

    is_admin = bool(
        flask_session.get("is_admin")
        or (flask_session.get("user", {}) or {}).get("role") == "admin"
        or flask_session.get("user_role") == "admin"
    )
    cohort_service = CohortAnalyticsService()
    view_data = cohort_service.get_leaderboard_view(
        department=branch if branch != "all" else None,
        grad_year=int(year) if year.isdigit() else None,
        search=search,
        current_analysis_id=current_analysis_id,
        is_admin=is_admin,
    )

    all_leaderboard_rows = view_data.get("leaderboard", [])
    pagination = Pagination(
        items=all_leaderboard_rows,
        page=page,
        per_page=per_page,
        endpoint_args=request.args.to_dict(),
        base_url="/leaderboard"
    )

    candidate_percentile = None
    if current_analysis_id:
        try:
            candidate_percentile = cohort_service.calculate_percentile_rank(current_analysis_id)
        except Exception:
            candidate_percentile = None

    user_id = flask_session.get("user_id")
    user_opt_in = get_user_leaderboard_opt_in(user_id) if user_id else True

    return render_template(
        "leaderboard.html",
        stats=view_data.get("stats", {}),
        podium=view_data.get("podium", []),
        leaderboard=pagination.items,
        pagination=pagination,
        total_ranked=view_data.get("total_ranked", 0),
        filters=view_data.get("filters", {}),
        current_analysis_id=current_analysis_id,
        candidate_percentile=candidate_percentile,
        user_opt_in=user_opt_in
    )


@tracker_bp.route("/api/user/leaderboard-privacy", methods=["GET", "POST"])
def user_leaderboard_privacy():
    """
    Retrieves or updates the candidate's leaderboard participation preference (#360).
    Requires authenticated session; bound strictly to flask_session['user_id'].
    POST requests require CSRF protection.
    """
    user_id = flask_session.get("user_id")
    if not user_id:
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "success": False,
                "error": "Authentication required to manage leaderboard privacy settings."
            }), 401
        flash("Please log in to manage your leaderboard privacy settings.", "warning")
        return redirect(url_for("login"))

    if request.method == "POST":
        opt_in_val = True
        if request.is_json:
            payload = request.get_json(silent=True) or {}
            raw = payload.get("opt_in")
            if raw is not None:
                opt_in_val = bool(raw)
        else:
            raw = request.form.get("opt_in")
            if raw is not None:
                opt_in_val = str(raw).strip().lower() in ("1", "true", "on", "yes")
            else:
                opt_in_val = False

        set_user_leaderboard_opt_in(user_id, opt_in_val)
        status_msg = (
            "You are now included in the campus placement leaderboard."
            if opt_in_val
            else "You have opted out of the campus placement leaderboard. Your scores are now private."
        )

        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "success": True,
                "opt_in": opt_in_val,
                "message": status_msg
            }), 200

        flash(status_msg, "success" if opt_in_val else "info")
        target_analysis_id = request.form.get("analysis_id", "").strip()
        redirect_url = url_for("leaderboard", analysis_id=target_analysis_id) if target_analysis_id else url_for("leaderboard")
        return redirect(redirect_url)

    # GET request
    opt_in = get_user_leaderboard_opt_in(user_id)
    return jsonify({
        "success": True,
        "user_id": user_id,
        "opt_in": opt_in
    }), 200


@tracker_bp.route("/api/leaderboard", methods=["GET"])
def api_leaderboard():
    """
    Returns JSON payload of anonymized cohort benchmarks and ranking metrics with pagination (#152).
    """
    branch = request.args.get("branch", "all").strip()
    year = request.args.get("year", "all").strip()
    search = request.args.get("search", "").strip()
    current_analysis_id = request.args.get("analysis_id", "").strip() or None
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 10, type=int)

    is_admin = bool(
        flask_session.get("is_admin")
        or (flask_session.get("user", {}) or {}).get("role") == "admin"
        or flask_session.get("user_role") == "admin"
    )
    cohort_service = CohortAnalyticsService()
    view_data = cohort_service.get_leaderboard_view(
        department=branch if branch != "all" else None,
        grad_year=int(year) if year.isdigit() else None,
        search=search,
        current_analysis_id=current_analysis_id,
        is_admin=is_admin,
    )

    all_leaderboard_rows = view_data.get("leaderboard", [])
    pagination = Pagination(
        items=all_leaderboard_rows,
        page=page,
        per_page=per_page,
        endpoint_args=request.args.to_dict(),
        base_url="/api/leaderboard"
    )

    return jsonify({
        "success": True,
        "stats": view_data.get("stats", {}),
        "podium": view_data.get("podium", []),
        "leaderboard": pagination.items,
        "pagination": pagination.to_dict(),
        "total_ranked": view_data.get("total_ranked", 0),
        "filters": view_data.get("filters", {}),
    }), 200


def _get_skill_quiz_student_id() -> str:
    """Resolve current student identifier for skill assessment and quiz routes."""
    user_dict = flask_session.get("user")
    if isinstance(user_dict, dict) and user_dict.get("id"):
        return str(user_dict["id"])
    return str(
        flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )


@tracker_bp.route("/skills-assessment", methods=["GET", "POST"])
def skills_assessment_view():
    """
    Renders and manages candidate technical skills self-assessment module.
    Allows students to log and review competencies across languages, frameworks, and CS fundamentals.
    """
    student_id = _get_skill_quiz_student_id()
    catalog = get_default_technical_skills_catalog()

    if request.method == "POST":
        skill_name = request.form.get("skill_name", "").strip()
        category = request.form.get("category", "General").strip()
        proficiency_level = request.form.get("proficiency_level", "Intermediate").strip()
        years_experience = request.form.get("years_experience", "0").strip()
        notes = request.form.get("notes", "").strip()

        if not skill_name:
            flash("Skill name is required.", "danger")
        else:
            try:
                exp_val = float(years_experience) if years_experience else 0.0
            except ValueError:
                exp_val = 0.0

            save_skill_self_assessment(
                student_id=student_id,
                skill_name=skill_name,
                category=category,
                proficiency_level=proficiency_level,
                years_experience=exp_val,
                notes=notes
            )
            flash(f"Self-assessment for '{skill_name}' recorded successfully!", "success")
        return redirect("/skills-assessment")

    # GET request - gather assessments and compute metrics
    assessments = get_student_skill_self_assessments(student_id)
    level_weights = {"Beginner": 25, "Intermediate": 50, "Advanced": 80, "Expert": 100}
    category_summary = {}
    total_score = 0

    for item in assessments:
        cat = item.get("category", "General")
        level = item.get("proficiency_level", "Intermediate")
        pts = level_weights.get(level, 50)
        total_score += pts
        if cat not in category_summary:
            category_summary[cat] = {"count": 0, "total_pts": 0}
        category_summary[cat]["count"] += 1
        category_summary[cat]["total_pts"] += pts

    avg_score = round(total_score / len(assessments)) if assessments else 0

    from utils.skill_quiz_service import (
        build_verified_skill_lookup,
        get_verified_badge_for_skill,
        get_verified_skills_for_student,
    )

    verified_skills = get_verified_skills_for_student(student_id)
    verified_lookup = build_verified_skill_lookup(student_id)
    for item in assessments:
        item["verified_info"] = get_verified_badge_for_skill(
            item.get("skill_name", ""), verified_lookup
        )

    return render_template(
        "skills_assessment.html",
        catalog=catalog,
        assessments=assessments,
        category_summary=category_summary,
        avg_score=avg_score,
        total_skills=len(assessments),
        verified_count=len(verified_skills),
        verified_skills=verified_skills,
        student_id=student_id
    )


@tracker_bp.route("/api/skills-assessment", methods=["GET", "POST", "DELETE"])
def api_skills_assessment():
    """
    REST API endpoint for managing student technical skill self-assessments.
    """
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )

    if request.method == "GET":
        items = get_student_skill_self_assessments(student_id)
        return jsonify({
            "status": "success",
            "student_id": student_id,
            "total": len(items),
            "skills": items
        }), 200

    if request.method == "POST":
        payload = request.get_json(silent=True) or request.form
        skill_name = payload.get("skill_name", "").strip()
        category = payload.get("category", "General").strip()
        proficiency_level = payload.get("proficiency_level", "Intermediate").strip()
        years_experience = payload.get("years_experience", 0.0)
        notes = payload.get("notes", "").strip()

        if not skill_name:
            return jsonify({"status": "error", "message": "skill_name is required"}), 400

        try:
            exp_val = float(years_experience)
        except (ValueError, TypeError):
            exp_val = 0.0

        saved = save_skill_self_assessment(
            student_id=student_id,
            skill_name=skill_name,
            category=category,
            proficiency_level=proficiency_level,
            years_experience=exp_val,
            notes=notes
        )
        return jsonify({
            "status": "success",
            "message": f"Skill '{skill_name}' assessment saved",
            "skill": saved
        }), 201

    if request.method == "DELETE":
        payload = request.get_json(silent=True) or request.args
        skill_name = (payload.get("skill_name") or "").strip()
        if not skill_name:
            return jsonify({"status": "error", "message": "skill_name is required for deletion"}), 400
        deleted = delete_skill_self_assessment(student_id, skill_name)
        return jsonify({
            "status": "success" if deleted else "not_found",
            "message": f"Deleted skill '{skill_name}'" if deleted else "Skill entry not found"
        }), 200 if deleted else 404


@tracker_bp.route("/skills-verification", methods=["GET"])
def skills_verification_view():
    """
    Renders the Skill Verification Quizzes hub where students take 10-question
    multiple-choice assessments to earn an expiring 'Verified' skill marker (#989).
    """
    from utils.skill_quiz_service import (
        get_quiz_catalog,
        get_verified_skills_for_student,
    )

    student_id = _get_skill_quiz_student_id()
    quiz_catalog = get_quiz_catalog(student_id=student_id)
    verified_skills = get_verified_skills_for_student(student_id)
    selected_skill = (request.args.get("skill") or "").strip()

    return render_template(
        "skill_verification_quiz.html",
        quiz_catalog=quiz_catalog,
        verified_skills=verified_skills,
        selected_skill=selected_skill,
        student_id=student_id,
    )


@tracker_bp.route("/api/skills-quiz/catalog", methods=["GET"])
def api_skills_quiz_catalog():
    """Return available skill verification quizzes and cooldown/verification status."""
    from utils.skill_quiz_service import get_quiz_catalog

    student_id = _get_skill_quiz_student_id()
    return jsonify({
        "status": "success",
        "skills": get_quiz_catalog(student_id=student_id),
    }), 200


@tracker_bp.route("/api/skills-quiz/<skill_key>/start", methods=["POST"])
def api_skills_quiz_start(skill_key: str):
    """Start a randomized 10-question verification quiz while enforcing 7-day cooldown."""
    from utils.skill_quiz_service import RetakeLimitError, start_quiz

    student_id = _get_skill_quiz_student_id()
    try:
        quiz_payload = start_quiz(student_id=student_id, skill_identifier=skill_key)
    except RetakeLimitError as exc:
        return jsonify({
            "status": "error",
            "code": "retake_limit",
            "message": str(exc),
            "next_attempt_at": exc.next_attempt_at,
            "remaining_seconds": exc.remaining_seconds,
        }), 429
    except ValueError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 404

    from utils.feature_usage_service import record_feature_usage
    record_feature_usage("skills_quiz_started")
    return jsonify({"status": "success", "quiz": quiz_payload}), 200


@tracker_bp.route("/api/skills-quiz/<attempt_id>/submit", methods=["POST"])
def api_skills_quiz_submit(attempt_id: str):
    """Submit answers for an in-progress verification quiz and award verified badge on pass."""
    from utils.skill_quiz_service import RetakeLimitError, submit_quiz

    student_id = _get_skill_quiz_student_id()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"status": "error", "message": "JSON request body is required."}), 400

    answers = payload.get("answers", payload)
    try:
        result = submit_quiz(
            student_id=student_id,
            attempt_id=attempt_id,
            answers=answers,
        )
    except PermissionError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 403
    except RetakeLimitError as exc:
        return jsonify({
            "status": "error",
            "code": "retake_limit",
            "message": str(exc),
            "next_attempt_at": exc.next_attempt_at,
            "remaining_seconds": exc.remaining_seconds,
        }), 429
    except ValueError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400

    return jsonify({"status": "success", "result": result}), 200


@tracker_bp.route("/api/skills-quiz/status", methods=["GET"])
def api_skills_quiz_status():
    """Return active (non-expired) verified skills for the current student."""
    from utils.skill_quiz_service import get_verified_skills_for_student

    student_id = _get_skill_quiz_student_id()
    return jsonify({
        "status": "success",
        "verified_skills": get_verified_skills_for_student(student_id),
    }), 200


@tracker_bp.route("/tracker", methods=["GET"])
@tracker_bp.route("/applications", methods=["GET", "POST"])
@tracker_bp.route("/api/applications", methods=["GET", "POST"])
def job_applications_tracker():
    """
    Candidate Job Application Tracker view and management handler (#143, #193).
    Enforces per-student data segregation and provides advanced multi-parameter search & filtering.
    """
    json_body = request.get_json(silent=True) if request.is_json else {}
    if not isinstance(json_body, dict):
        json_body = {}
    student_id = _application_import_student_id()
    status_filter = request.args.get("status", "All")
    search_query = request.args.get("search", "").strip()
    location_filter = request.args.get("location", "All").strip()
    job_type_filter = request.args.get("job_type", "All").strip()
    exp_filter = request.args.get("experience_level", "All").strip()
    sort_by = (request.args.get("sort_by") or request.args.get("sort") or "recent").strip()
    sort_dir = (request.args.get("sort_dir") or "asc").strip().lower()
    start_date = (request.args.get("start_date") or "").strip()
    end_date = (request.args.get("end_date") or "").strip()

    if start_date:
        try:
            datetime.strptime(start_date, "%Y-%m-%d")
        except ValueError:
            return jsonify({"success": False, "error": "Invalid start_date format. Use YYYY-MM-DD."}), 400
    if end_date:
        try:
            datetime.strptime(end_date, "%Y-%m-%d")
        except ValueError:
            return jsonify({"success": False, "error": "Invalid end_date format. Use YYYY-MM-DD."}), 400
    if start_date and end_date and start_date > end_date:
        return jsonify({"success": False, "error": "Start date must be on or before end date."}), 400

    is_api_request = (
        request.path == "/api/applications"
        or request.is_json
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
    )

    duplicate_warning = None
    pending_application = None
    response_status = 200

    if request.method == "POST":
        session_student_id = (
            flask_session.get("user_id") or flask_session.get("student_id") or ""
        ).strip()
        if not session_student_id:
            if is_api_request:
                return jsonify({"success": False, "error": "Authentication required."}), 401
            flash("Please log in to track job applications.", "warning")
            return redirect(url_for("login", next=request.path))
        student_id = session_student_id

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = request.form

        supplied_student_id = (
            str(payload.get("student_id") or request.args.get("student_id") or "").strip()
        )
        if supplied_student_id and supplied_student_id != student_id:
            error_message = "You cannot create applications for another student account."
            if is_api_request:
                return jsonify({"success": False, "error": error_message, "message": error_message}), 403
            flash(error_message, "error")
            return redirect(url_for("job_applications_tracker"))

        company = (payload.get("company_name") or payload.get("company") or "").strip()
        role = (payload.get("role_title") or payload.get("role") or "").strip()
        raw_status = (payload.get("status") or "Applied").strip()
        status = "Selected" if raw_status == "Offered" else raw_status
        if status not in APPLICATION_STAGES:
            status = "Applied"

        app_date = (payload.get("application_date") or "").strip()
        job_url = (payload.get("job_url") or payload.get("url") or "").strip()
        job_description = (payload.get("job_description") or "").strip()
        resume_analysis_id = (payload.get("resume_analysis_id") or "").strip()
        notes = (payload.get("notes") or "").strip()
        location = (payload.get("location") or "Remote").strip()
        job_type = (payload.get("job_type") or "Full-Time").strip()
        exp_level = (payload.get("experience_level") or "Entry-Level").strip()
        deadline_date = (payload.get("deadline_date") or "").strip() or None
        confirmation_token = (
            payload.get("duplicate_confirmation_token")
            or payload.get("confirmation_token")
            or ""
        ).strip()

        if not company or not role:
            if is_api_request:
                return jsonify({
                    "success": False,
                    "error": "Company name and job role are required."
                }), 400
            flash("Company name and job role are required.", "error")
            return redirect(url_for("job_applications_tracker", student_id=student_id))

        resume_snapshot = _resume_link_snapshot(student_id, resume_analysis_id)
        if resume_analysis_id and not resume_snapshot:
            error_message = "The selected resume version is not available for this account."
            if is_api_request:
                return jsonify({"success": False, "error": error_message}), 400
            flash(error_message, "error")
            return redirect(url_for("job_applications_tracker", student_id=student_id))
        if resume_snapshot:
            job_description = resume_snapshot["job_description"]

        # Changes queued offline name their owner and carry an id so a replay cannot duplicate (#933).
        queued_for = payload.get("queued_for")
        if queued_for and queued_for != student_id:
            return jsonify({
                "success": False,
                "error": "This change was queued under a different account."
            }), 409
        client_request_id = str(payload.get("client_request_id") or "")
        if re.fullmatch(r"[A-Za-z0-9-]{8,64}", client_request_id):
            digest = hashlib.sha256(f"{student_id}:{client_request_id}".encode()).hexdigest()
            app_id = f"app-{digest[:24]}"
            saved = get_job_application_by_id(app_id, student_id)
            if saved and is_api_request:
                return jsonify({
                    "success": True,
                    "duplicate": True,
                    "app_id": app_id,
                    "application": saved
                }), 200
        else:
            app_id = f"app-{uuid.uuid4().hex[:12]}"

        # Detect possible duplicate applications with server-validated confirmation.
        secret_key = str(current_app.config.get("SECRET_KEY") or current_app.secret_key or "")
        if not secret_key:
            error_message = "Application duplicate verification is temporarily unavailable."
            if is_api_request:
                return jsonify({"success": False, "error": error_message}), 500
            flash(error_message, "error")
            return redirect(url_for("job_applications_tracker"))

        gate = evaluate_application_duplicate_gate(
            student_id=student_id,
            company_name=company,
            role_title=role,
            application_date=app_date or None,
            confirmation_token=confirmation_token or None,
            secret_key=secret_key,
        )

        if gate["action"] == "reject":
            if is_api_request:
                return jsonify({
                    "success": False,
                    "error": gate["message"],
                    "message": gate["message"],
                    "code": gate.get("error_code"),
                }), gate["status_code"]
            flash(gate["message"], "error")
            return redirect(url_for("job_applications_tracker"))

        if gate["action"] == "warn":
            if is_api_request:
                return jsonify(gate["payload"]), gate["status_code"]
            duplicate_warning = gate["payload"]
            pending_application = {
                "company_name": company,
                "role_title": role,
                "status": status,
                "application_date": app_date,
                "job_url": job_url,
                "job_description": job_description,
                "resume_analysis_id": resume_analysis_id,
                "notes": notes,
                "location": location,
                "job_type": job_type,
                "experience_level": exp_level,
                "deadline_date": deadline_date or "",
            }
            response_status = gate["status_code"]
        else:
            app_date_to_save = gate.get("canonical_date") or app_date or None
            save_job_application(
                app_id=app_id,
                student_id=student_id,
                company_name=company,
                role_title=role,
                status=status,
                application_date=app_date_to_save,
                job_url=job_url,
                job_description=job_description,
                notes=notes,
                location=location,
                job_type=job_type,
                experience_level=exp_level,
                resume_analysis_id=resume_snapshot["id"] if resume_snapshot else None,
                resume_filename=resume_snapshot["filename"] if resume_snapshot else None,
                resume_version=resume_snapshot["version"] if resume_snapshot else None,
                job_description_snapshot=job_description or None,
                deadline_date=deadline_date,
            )
            from utils.feature_usage_service import record_feature_usage
            record_feature_usage("tracker_added")

            # Notify candidate via email if preference enabled (#186)
            try:
                prefs = get_email_notification_preferences(student_id)
                if prefs.get("email_enabled") and prefs.get("notify_application_created"):
                    user_email = prefs.get("email") or payload.get("email") or f"{student_id}@student.campus.edu"
                    email_service.send_application_created_email(
                        recipient_email=user_email,
                        student_name=student_id,
                        company_name=company,
                        role_title=role,
                        applied_date=app_date_to_save or "Today",
                        locale=prefs.get("output_language", DEFAULT_OUTPUT_LOCALE),
                        user_id=student_id,
                    )
            except Exception as mail_err:
                logger.warning(f"Error sending application creation email: {mail_err}")

            if is_api_request:
                created_app = get_job_application_by_id(app_id, student_id)
                return jsonify({
                    "success": True,
                    "message": f"Application for '{role}' at '{company}' added successfully.",
                    "app_id": app_id,
                    "application": created_app
                }), 201

            flash("Application record saved successfully!", "success")
            return redirect(url_for("job_applications_tracker", student_id=student_id))

    applications = get_job_applications(
        student_id=student_id,
        status_filter=status_filter,
        search_query=search_query,
        location_filter=location_filter,
        job_type_filter=job_type_filter,
        experience_level_filter=exp_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
        start_date=start_date or None,
        end_date=end_date or None,
    )

    all_user_apps = get_job_applications(student_id=student_id)
    stage_counts = get_application_stage_counts(student_id)
    funnel_analytics = get_application_funnel_analytics(student_id)

    try:
        from utils.schedule_conflict_service import clamp_gap_minutes, get_student_schedule_conflicts
        gap_minutes = clamp_gap_minutes(
            request.args.get("gap_minutes") or flask_session.get("conflict_gap_minutes") or 60
        )
        schedule_conflicts = get_student_schedule_conflicts(student_id, min_gap_minutes=gap_minutes)
    except Exception:
        schedule_conflicts = {"min_gap_minutes": 60, "conflict_count": 0, "conflicts": []}

    if is_api_request:
        return jsonify({
            "success": True,
            "student_id": student_id,
            "count": len(applications),
            "total": len(all_user_apps),
            "stage_counts": stage_counts,
            "funnel_analytics": funnel_analytics,
            "stages": APPLICATION_STAGES,
            "applications": applications,
            "schedule_conflicts": schedule_conflicts,
        }), 200

    return render_template(
        "applications.html",
        applications=applications,
        all_count=len(all_user_apps),
        stage_counts=stage_counts,
        funnel_analytics=funnel_analytics,
        stages=APPLICATION_STAGES,
        student_id=student_id,
        current_status=status_filter,
        search_query=search_query,
        location_filter=location_filter,
        job_type_filter=job_type_filter,
        exp_filter=exp_filter,
        sort_by=sort_by,
        resume_versions=get_student_versions(student_id),
        schedule_conflicts=schedule_conflicts,
        duplicate_warning=duplicate_warning,
        pending_application=pending_application,
    ), response_status


@tracker_bp.route("/api/applications/<app_id>/status", methods=["POST"])
def api_update_application_status(app_id: str):
    """
    Updates the stage of an application (Applied, Assessment, Interview, Selected, Rejected).
    """
    payload = request.get_json(silent=True) or {}
    raw_status = payload.get("status") or request.form.get("status", "")
    new_status = "Selected" if raw_status == "Offered" else raw_status.strip()
    session_uid = flask_session.get("user_id") or flask_session.get("student_id")
    student_id = (
        session_uid
        or request.args.get("student_id")
        or payload.get("student_id")
        or request.form.get("student_id")
        or "default_student"
    ).strip()

    existing_app = get_job_application_by_id(app_id=app_id, student_id=student_id)
    if not existing_app:
        return jsonify({"success": False, "error": "Application not found."}), 404

    if not new_status:
        return jsonify({"success": False, "error": "New status is required."}), 400

    if new_status not in APPLICATION_STAGES:
        return jsonify({
            "success": False,
            "error": f"Invalid stage '{new_status}'. Allowed stages: {', '.join(APPLICATION_STAGES)}."
        }), 400

    previous_status = existing_app.get("status")

    updated = update_job_application_status(app_id=app_id, student_id=student_id, new_status=new_status)

    # Notify candidate of application status update via email (#186)
    if updated:
        try:
            prefs = get_email_notification_preferences(student_id)
            if prefs.get("email_enabled") and prefs.get("notify_status_change"):
                comp = existing_app.get("company_name", "Target Company") if existing_app else "Target Company"
                role = existing_app.get("role_title", "Candidate Role") if existing_app else "Role"
                user_email = prefs.get("email") or f"{student_id}@student.campus.edu"
                email_service.send_status_change_email(
                    recipient_email=user_email,
                    student_name=student_id,
                    company_name=comp,
                    role_title=role,
                    previous_status=previous_status or "Previous Stage",
                    new_status=new_status,
                    notes=payload.get("notes") or request.form.get("notes"),
                    locale=prefs.get("output_language", DEFAULT_OUTPUT_LOCALE),
                    user_id=student_id,
                )
        except Exception as mail_err:
            logger.warning(f"Failed to dispatch application status change email: {mail_err}")

    response_payload = {
        "success": updated,
        "status": new_status,
        "message": f"Application status updated to '{new_status}'."
    }
    if updated and previous_status and previous_status != new_status:
        undo_info = create_stage_undo_token(
            app_id=app_id,
            student_id=student_id,
            previous_status=previous_status,
            new_status=new_status,
        )
        response_payload["undo_token"] = undo_info["undo_token"]
        response_payload["previous_status"] = undo_info["previous_status"]
        response_payload["undo_expires_in_seconds"] = undo_info["expires_in_seconds"]

    return jsonify(response_payload), (200 if updated else 404)


@tracker_bp.route("/api/applications/<app_id>/status/undo", methods=["POST"])
def api_undo_application_status(app_id: str):
    """
    Restores the previous application stage using a short-lived, one-time undo token
    without modifying any other application details.
    """
    payload = request.get_json(silent=True) or {}
    undo_token = (payload.get("undo_token") or request.form.get("undo_token") or "").strip()
    session_uid = flask_session.get("user_id") or flask_session.get("student_id")
    student_id = (
        session_uid
        or request.args.get("student_id")
        or payload.get("student_id")
        or request.form.get("student_id")
        or "default_student"
    ).strip()

    if not get_job_application_by_id(app_id=app_id, student_id=student_id):
        return jsonify({"success": False, "error": "Application not found."}), 404

    entry, err = consume_stage_undo_token(
        undo_token=undo_token,
        app_id=app_id,
        student_id=student_id,
    )
    if err or not entry:
        return jsonify({"success": False, "error": err or "Invalid or expired undo token."}), 400

    restored_status = entry["previous_status"]
    updated = update_job_application_status(
        app_id=app_id,
        student_id=student_id,
        new_status=restored_status,
    )
    if not updated:
        return jsonify({"success": False, "error": "Application not found."}), 404

    return jsonify({
        "success": True,
        "status": restored_status,
        "restored_from": entry["new_status"],
        "message": f"Application stage restored to '{restored_status}'."
    }), 200


@tracker_bp.route("/api/shortcuts", methods=["GET"])
def api_get_keyboard_shortcuts():
    """Returns platform keyboard shortcut definitions and bindings (#634)."""
    from utils.keyboard_shortcuts_service import get_keyboard_shortcuts
    return jsonify({"status": "success", "shortcuts": get_keyboard_shortcuts()}), 200


@tracker_bp.route("/api/applications/<app_id>", methods=["DELETE"])
def api_delete_application(app_id: str):
    """
    Deletes an application record owned by student_id.
    """
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()
    deleted = delete_job_application(app_id=app_id, student_id=student_id)
    return jsonify({"success": deleted}), (200 if deleted else 404)


@tracker_bp.route("/applications/export", methods=["GET"])
@tracker_bp.route("/api/applications/export", methods=["GET"])
def export_job_applications():
    """
    Exports a candidate's job applications data as a downloadable CSV or JSON file (#196).
    Supports format selection via ?format=csv (default) or ?format=json.
    Respects active ?status= filter and candidate data segregation.
    """
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )
    status_filter = request.args.get("status", "All")
    export_format = request.args.get("format", "csv").strip().lower()

    if export_format == "json":
        data = export_job_applications_json(student_id=student_id, status_filter=status_filter)
        res = jsonify(data)
        safe_student = "".join(c for c in student_id if c.isalnum() or c in ("-", "_"))
        res.headers["Content-Disposition"] = f"attachment; filename=job_applications_{safe_student}.json"
        return res

    if export_format in ("md", "markdown"):
        md_content = export_job_applications_markdown(student_id=student_id, status_filter=status_filter)
        safe_student = "".join(c for c in student_id if c.isalnum() or c in ("-", "_"))
        return Response(
            md_content,
            mimetype="text/markdown",
            headers={
                "Content-Disposition": f"attachment; filename=job_applications_{safe_student}.md",
                "Content-Type": "text/markdown; charset=utf-8"
            }
        )

    # Default CSV
    csv_content = export_job_applications_csv(student_id=student_id, status_filter=status_filter)
    safe_student = "".join(c for c in student_id if c.isalnum() or c in ("-", "_"))
    response = Response(
        csv_content,
        mimetype="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=job_applications_{safe_student}.csv",
            "Content-Type": "text/csv; charset=utf-8"
        }
    )
    return response


@tracker_bp.route("/api/applications/export-summary", methods=["GET"])
def api_applications_export_summary():
    """
    Returns application export summary and readiness stats for candidate (#196).
    """
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )
    summary = get_job_applications_export_summary(student_id=student_id)
    return jsonify({
        "status": "success",
        "export_metadata": summary
    }), 200


@tracker_bp.route("/api/applications/bulk", methods=["POST"])
def api_bulk_application_operations():
    """
    Performs atomic batch operations on job applications owned by the signed-in user (#848).
    Supported actions: 'status', 'tag', 'delete', 'export'.
    Enforces batch limits and candidate data segregation.
    """
    json_data = request.get_json(silent=True) if request.is_json else {}
    if not isinstance(json_data, dict):
        json_data = {}

    student_id = (
        json_data.get("student_id")
        or request.form.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    action = (json_data.get("action") or request.form.get("action") or "").strip().lower()
    app_ids = json_data.get("application_ids") or request.form.getlist("application_ids")
    if not app_ids:
        raw_ids = (
            json_data.get("app_ids")
            or request.form.get("application_ids")
            or request.form.get("app_ids")
            or request.form.get("ids")
        )
        if isinstance(raw_ids, str):
            app_ids = [aid.strip() for aid in raw_ids.split(",") if aid.strip()]
        elif isinstance(raw_ids, list):
            app_ids = raw_ids

    if not isinstance(app_ids, list) or not app_ids:
        return jsonify({"success": False, "error": "No application IDs provided.", "affected_count": 0}), 400

    if len(app_ids) > MAX_BULK_BATCH_SIZE:
        return jsonify({
            "success": False,
            "error": f"Batch size exceeds maximum limit of {MAX_BULK_BATCH_SIZE} applications.",
            "affected_count": 0
        }), 400

    if action == "status":
        new_status = json_data.get("status") or request.form.get("status")
        if not new_status:
            return jsonify({"success": False, "error": "New status must be provided.", "affected_count": 0}), 400
        result = bulk_update_application_status(app_ids, student_id, new_status)
        return jsonify(result), (200 if result.get("success") else 400)

    elif action == "tag":
        tag = json_data.get("tag") or request.form.get("tag")
        if not tag:
            return jsonify({"success": False, "error": "Tag must be provided.", "affected_count": 0}), 400
        result = bulk_add_application_tag(app_ids, student_id, tag)
        return jsonify(result), (200 if result.get("success") else 400)

    elif action == "delete":
        result = bulk_delete_applications(app_ids, student_id)
        return jsonify(result), (200 if result.get("success") else 400)

    elif action == "export":
        try:
            csv_data = bulk_export_applications_csv(app_ids, student_id)
            safe_student = "".join(c for c in student_id if c.isalnum() or c in ("-", "_"))
            return Response(
                csv_data,
                mimetype="text/csv",
                headers={
                    "Content-Disposition": f"attachment; filename=applications_selected_{safe_student}.csv",
                    "Content-Type": "text/csv; charset=utf-8",
                },
            )
        except Exception as e:
            return jsonify({"success": False, "error": str(e), "affected_count": 0}), 400

    else:
        return jsonify({
            "success": False,
            "error": f"Invalid bulk action '{action}'. Supported actions: 'status', 'tag', 'delete', 'export'.",
            "affected_count": 0
        }), 400


@tracker_bp.route("/api/applications/bulk/export", methods=["GET", "POST"])
def api_bulk_export_applications():
    """
    Exports selected job applications to a formula-injection-safe CSV file (#848).
    """
    json_data = request.get_json(silent=True) if request.is_json else {}
    if not isinstance(json_data, dict):
        json_data = {}

    student_id = (
        request.args.get("student_id")
        or json_data.get("student_id")
        or request.form.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    app_ids = (
        json_data.get("application_ids")
        or request.form.getlist("application_ids")
        or request.args.getlist("application_ids")
    )
    if not app_ids:
        raw_ids = (
            request.args.get("ids")
            or request.args.get("application_ids")
            or json_data.get("app_ids")
            or request.form.get("application_ids")
            or request.form.get("ids")
        )
        if isinstance(raw_ids, str):
            app_ids = [aid.strip() for aid in raw_ids.split(",") if aid.strip()]
        elif isinstance(raw_ids, list):
            app_ids = raw_ids

    if not isinstance(app_ids, list) or not app_ids:
        return jsonify({"success": False, "error": "No application IDs provided."}), 400

    if len(app_ids) > MAX_BULK_BATCH_SIZE:
        return jsonify({
            "success": False,
            "error": f"Batch size exceeds maximum limit of {MAX_BULK_BATCH_SIZE} applications."
        }), 400

    try:
        csv_data = bulk_export_applications_csv(app_ids, student_id)
        safe_student = "".join(c for c in student_id if c.isalnum() or c in ("-", "_"))
        return Response(
            csv_data,
            mimetype="text/csv",
            headers={
                "Content-Disposition": f"attachment; filename=applications_selected_{safe_student}.csv",
                "Content-Type": "text/csv; charset=utf-8",
            },
        )
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@tracker_bp.route("/my-reports")
def user_placement_history_view():
    """
    Save and Retrieve Previous Placement Analysis History View (#149).
    Enforces per-student isolation and allows searching, filtering by company, and retrieving past reports.
    """
    student_id = request.args.get("student_id", "default_student").strip()
    company_filter = request.args.get("company", "").strip()
    sort_by = request.args.get("sort", "date_desc").strip()

    history_data = get_user_placement_history(
        student_id=student_id,
        company_filter=company_filter,
        sort_by=sort_by
    )

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "success": True,
            "data": history_data
        }), 200

    return render_template(
        "my_reports.html",
        data=history_data,
        student_id=student_id,
        company_filter=company_filter,
        sort_by=sort_by
    )


@tracker_bp.route("/api/user/analyses")
def api_user_placement_analyses():
    """
    API endpoint to retrieve placement analysis history for a specific candidate (#149).
    """
    student_id = request.args.get("student_id", "default_student").strip()
    company_filter = request.args.get("company", "").strip()
    sort_by = request.args.get("sort", "date_desc").strip()

    history_data = get_user_placement_history(
        student_id=student_id,
        company_filter=company_filter,
        sort_by=sort_by
    )
    return jsonify({
        "success": True,
        "data": history_data
    }), 200


@tracker_bp.route("/calendar", methods=["GET", "POST"])
def placement_calendar_view():
    """
    Placement Preparation Calendar View and Event Handler (#190).
    Manages student interview dates, preparation sessions, and application deadlines on a calendar.
    """
    import datetime
    student_id = request.args.get("student_id") or flask_session.get("user_id") or "default_student"
    month_filter = request.args.get("month") or datetime.date.today().strftime("%Y-%m")
    type_filter = request.args.get("type", "All").strip()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        event_type = request.form.get("event_type", "preparation").strip().lower()
        event_date = request.form.get("event_date", "").strip()
        event_time = request.form.get("event_time", "").strip()
        company_name = request.form.get("company_name", "").strip()
        description = request.form.get("description", "").strip()
        priority = request.form.get("priority", "Medium").strip()
        source_timezone = (request.form.get("timezone") or "UTC").strip()
        try:
            duration_minutes = int(request.form.get("duration_minutes") or 60)
        except (TypeError, ValueError):
            duration_minutes = 60

        if not title or not event_date:
            flash("Event title and scheduled date are required.", "error")
            return redirect(url_for("placement_calendar_view", month=month_filter))

        event_id = f"evt-{uuid.uuid4().hex[:12]}"
        save_calendar_event(
            event_id=event_id,
            student_id=student_id,
            title=title,
            event_type=event_type,
            event_date=event_date,
            event_time=event_time or None,
            company_name=company_name or None,
            description=description or None,
            priority=priority,
            completed=False,
            duration_minutes=duration_minutes,
            source_timezone=source_timezone,
        )
        flash("Placement preparation activity added to your calendar!", "success")
        return redirect(url_for("placement_calendar_view", month=event_date[:7]))

    events = get_calendar_events(student_id=student_id, month=month_filter, event_type=type_filter)
    all_events = get_calendar_events(student_id=student_id)

    # Calculate summary counts
    interviews_count = sum(1 for e in all_events if e.get("event_type") == "interview")
    tasks_count = sum(1 for e in all_events if e.get("event_type") == "preparation")
    deadlines_count = sum(1 for e in all_events if e.get("event_type") == "deadline")

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 10, type=int)
    pagination = Pagination(
        items=events,
        page=page,
        per_page=per_page,
        endpoint_args=request.args.to_dict(),
        base_url="/calendar"
    )

    try:
        from utils.schedule_conflict_service import clamp_gap_minutes, get_student_schedule_conflicts
        gap_minutes = clamp_gap_minutes(
            request.args.get("gap_minutes") or flask_session.get("conflict_gap_minutes") or 60
        )
        schedule_conflicts = get_student_schedule_conflicts(student_id, min_gap_minutes=gap_minutes)
    except Exception:
        schedule_conflicts = {"min_gap_minutes": 60, "conflict_count": 0, "conflicts": []}

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "success": True,
            "month": month_filter,
            "count": len(pagination.items),
            "total": len(events),
            "events": pagination.items,
            "pagination": pagination.to_dict(),
            "schedule_conflicts": schedule_conflicts,
        }), 200

    auth_uid = flask_session.get("user_id") or flask_session.get("student_id")
    feed_authenticated = bool(auth_uid)
    feed_status: Dict[str, Any] = {"has_token": False, "is_enabled": False}
    feed_url: Optional[str] = None
    webcal_url: Optional[str] = None
    if auth_uid:
        from utils.calendar_feed_service import get_calendar_feed_status

        feed_status = get_calendar_feed_status(str(auth_uid), auto_create=True)
        if feed_status.get("is_enabled") and feed_status.get("feed_token"):
            feed_url, webcal_url = _build_calendar_feed_urls(feed_status["feed_token"])

    return render_template(
        "calendar.html",
        events=pagination.items,
        all_events=all_events,
        pagination=pagination,
        student_id=student_id,
        current_month=month_filter,
        current_type=type_filter,
        interviews_count=interviews_count,
        tasks_count=tasks_count,
        deadlines_count=deadlines_count,
        today_date=datetime.date.today().isoformat(),
        feed_authenticated=feed_authenticated,
        feed_status=feed_status,
        feed_url=feed_url,
        webcal_url=webcal_url,
    )
    return jsonify({"success": True, **summary}), 200


@tracker_bp.route("/api/schedule/conflicts/acknowledge", methods=["POST"])
def api_acknowledge_schedule_conflict():
    """Persist acknowledgement for a schedule conflict pair so it stays hidden (#1221)."""
    from utils.schedule_conflict_service import acknowledge_schedule_conflict, clamp_gap_minutes, get_student_schedule_conflicts

    student_id = (
        flask_session.get("user_id")
        or _application_import_student_id()
        or "default_student"
    )
    payload = request.get_json(silent=True) or request.form or {}
    conflict_key = str(payload.get("conflict_key") or "").strip()
    if not conflict_key:
        return jsonify({"success": False, "error": "conflict_key is required."}), 400

    ack_result = acknowledge_schedule_conflict(
        student_id=str(student_id),
        conflict_key=conflict_key,
        event_a_key=str(payload.get("event_a_key") or ""),
        event_b_key=str(payload.get("event_b_key") or ""),
    )
    gap_minutes = clamp_gap_minutes(flask_session.get("conflict_gap_minutes") or 60)
    remaining = get_student_schedule_conflicts(str(student_id), min_gap_minutes=gap_minutes)
    return jsonify({**ack_result, "conflict_count": remaining["conflict_count"]}), 200


@tracker_bp.route("/calendar/export.ics", methods=["GET"])
def export_calendar_ics():
    """Exports selected or all owned preparation events as floating local-time ICS (#2945)."""
    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    requested_ids = {
        event_id.strip()
        for event_id in request.args.get("event_ids", "").split(",")
        if event_id.strip()
    }
    all_events = get_calendar_events(student_id=student_id, include_cancelled=True)
    if requested_ids:
        events = [event for event in all_events if event.get("id") in requested_ids]
    elif request.args.get("all") == "1":
        events = all_events
    else:
        events = []

    if not events:
        return Response(
            "Select at least one calendar event, or choose export all.",
            status=400,
            mimetype="text/plain"
        )

    from utils.calendar_feed_service import build_preparation_events_ics
    from utils.database import get_db_connection
    from utils.utc_datetime import utc_now

    now_utc_dt = utc_now()
    with get_db_connection() as conn:
        ics_content = build_preparation_events_ics(
            events=events,
            student_id=str(student_id),
            now_dt=now_utc_dt,
            conn=conn,
        )
    response = Response(ics_content, mimetype="text/calendar; charset=utf-8")
    response.headers["Content-Disposition"] = "attachment; filename=preparation_calendar.ics"
    return response


def _build_calendar_feed_urls(feed_token: str) -> Tuple[str, str]:
    """Builds HTTPS/HTTP feed URL and webcal:// subscription URL for the active request host."""
    base = request.url_root.rstrip("/")
    feed_url = f"{base}/calendar/feed/{feed_token}.ics"
    webcal_url = re.sub(r"^https?://", "webcal://", feed_url, flags=re.IGNORECASE)
    return feed_url, webcal_url


def _format_feed_settings_response(status: Dict[str, Any]) -> Dict[str, Any]:
    feed_url = None
    webcal_url = None
    if status.get("is_enabled") and status.get("feed_token"):
        feed_url, webcal_url = _build_calendar_feed_urls(status["feed_token"])
    return {
        "success": True,
        "has_token": bool(status.get("has_token")),
        "is_enabled": bool(status.get("is_enabled")),
        "feed_url": feed_url,
        "webcal_url": webcal_url,
        "created_at": status.get("created_at"),
        "rotated_at": status.get("rotated_at"),
        "disabled_at": status.get("disabled_at"),
        "last_accessed_at": status.get("last_accessed_at"),
    }


@tracker_bp.route("/calendar/feed/<token>.ics", methods=["GET"])
def calendar_subscription_feed(token: str):
    """
    Read-only iCalendar subscription feed authenticated by per-user secret token (#1136).
    Excludes sensitive private notes and returns conditional ETag & sensible cache headers.
    """
    from utils.calendar_feed_service import (
        FEED_CACHE_MAX_AGE_SECONDS,
        build_user_calendar_feed_ics,
        resolve_user_for_feed_token,
    )

    user_id = resolve_user_for_feed_token(token)
    if not user_id:
        resp = Response(
            "Calendar subscription feed not found or disabled.",
            status=404,
            mimetype="text/plain; charset=utf-8",
        )
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"
        return resp

    ics_content, etag = build_user_calendar_feed_ics(user_id=user_id)
    cache_header = f"private, max-age={FEED_CACHE_MAX_AGE_SECONDS}, must-revalidate"

    if_none_match = (request.headers.get("If-None-Match") or "").strip()
    if if_none_match and (if_none_match == "*" or etag in if_none_match):
        not_mod = Response("", status=304)
        not_mod.headers["ETag"] = etag
        not_mod.headers["Cache-Control"] = cache_header
        not_mod.headers["X-Robots-Tag"] = "noindex, nofollow"
        return not_mod

    response = Response(ics_content, status=200, mimetype="text/calendar; charset=utf-8")
    response.headers["Cache-Control"] = cache_header
    response.headers["ETag"] = etag
    response.headers["Content-Disposition"] = 'inline; filename="placement_schedule.ics"'
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@tracker_bp.route("/api/calendar/feed/status", methods=["GET"])
def api_calendar_feed_status():
    """Returns current user's personal calendar feed status and URLs (#1136)."""
    user_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    from utils.calendar_feed_service import get_calendar_feed_status

    status = get_calendar_feed_status(str(user_id), auto_create=False)
    return jsonify(_format_feed_settings_response(status)), 200


@tracker_bp.route("/api/calendar/feed/regenerate", methods=["POST"])
def api_regenerate_calendar_feed():
    """Generates a new calendar subscription token and immediately revokes the old URL (#1136)."""
    user_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    from utils.calendar_feed_service import regenerate_calendar_feed_token

    status = regenerate_calendar_feed_token(str(user_id))
    return jsonify(_format_feed_settings_response(status)), 200


@tracker_bp.route("/api/calendar/feed/disable", methods=["POST"])
def api_disable_calendar_feed():
    """Disables the current user's personal calendar subscription feed (#1136)."""
    user_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    from utils.calendar_feed_service import disable_calendar_feed

    status = disable_calendar_feed(str(user_id))
    return jsonify(_format_feed_settings_response(status)), 200


@tracker_bp.route("/api/calendar/feed/enable", methods=["POST"])
def api_enable_calendar_feed():
    """Re-enables (or provisions) the current user's personal calendar subscription feed (#1136)."""
    user_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    from utils.calendar_feed_service import enable_calendar_feed

    status = enable_calendar_feed(str(user_id))
    return jsonify(_format_feed_settings_response(status)), 200


@tracker_bp.route("/api/calendar/<event_id>/cancel", methods=["POST"])
def api_cancel_calendar_event(event_id: str):
    """Marks a preparation calendar event as cancelled so ICS exports emit STATUS:CANCELLED (#2945)."""
    student_id = request.args.get("student_id") or flask_session.get("user_id") or "default_student"
    cancelled = cancel_calendar_event(event_id=event_id, student_id=student_id)
    return jsonify({"success": cancelled, "status": "cancelled" if cancelled else None}), (200 if cancelled else 404)


@tracker_bp.route("/api/calendar/<event_id>", methods=["PUT", "POST", "DELETE"])
def api_manage_calendar_event(event_id: str):
    """
    API endpoint to update or delete a calendar preparation event (#190).
    """
    student_id = request.args.get("student_id") or flask_session.get("user_id") or "default_student"

    if request.method == "DELETE":
        if request.args.get("mode", "").strip().lower() == "cancel":
            cancelled = cancel_calendar_event(event_id=event_id, student_id=student_id)
            return jsonify({"success": cancelled, "status": "cancelled" if cancelled else None}), (200 if cancelled else 404)
        deleted = delete_calendar_event(event_id=event_id, student_id=student_id)
        return jsonify({"success": deleted}), (200 if deleted else 404)

    payload = request.get_json(silent=True) or {}
    title = payload.get("title") or request.form.get("title", "")
    event_type = payload.get("event_type") or request.form.get("event_type", "preparation")
    event_date = payload.get("event_date") or request.form.get("event_date", "")
    event_time = payload.get("event_time") or request.form.get("event_time", "")
    company_name = payload.get("company_name") or request.form.get("company_name", "")
    description = payload.get("description") or request.form.get("description", "")
    priority = payload.get("priority") or request.form.get("priority", "Medium")
    completed = bool(payload.get("completed", False))
    status = payload.get("status") or request.form.get("status")
    is_cancelled = payload.get("is_cancelled") if "is_cancelled" in payload else None

    if not title or not event_date:
        return jsonify({"success": False, "error": "Title and date are required."}), 400

    updated = update_calendar_event(
        event_id=event_id,
        student_id=student_id,
        title=title,
        event_type=event_type,
        event_date=event_date,
        event_time=event_time or None,
        company_name=company_name or None,
        description=description or None,
        priority=priority,
        completed=completed,
        status=status,
        is_cancelled=is_cancelled,
    )
    return jsonify({"success": updated}), (200 if updated else 404)


@tracker_bp.route("/company-checklist", methods=["GET", "POST"])
def company_checklist_view():
    """
    Company-Wise Placement Preparation Checklist View and Task Updater (#192).
    Provides structured readiness checklists across Aptitude, Coding, Technical, and HR.
    """
    student_id = request.args.get("student_id") or flask_session.get("user_id") or "default_student"
    target_company = request.args.get("company", "Google").strip()

    available_companies = get_available_companies()
    if not available_companies:
        available_companies = ["Google", "Amazon", "Microsoft", "Meta", "TCS", "Infosys", "Wipro", "Cognizant", "Adobe"]

    if target_company not in available_companies and target_company != "Google":
        available_companies.insert(0, target_company)

    checklist_info = get_company_checklist(student_id=student_id, company_name=target_company)

    company_guide = None
    try:
        companies_file = Path(config.BASE_DIR) / "data" / "companies.json"
        if companies_file.exists():
            from utils.dataset_cache_manager import load_cached_json

            comp_data = load_cached_json(companies_file)
            if target_company in comp_data:
                company_guide = enrich_company_hiring_guide(target_company, comp_data[target_company])
            else:
                company_guide = enrich_company_hiring_guide(target_company, {})
    except Exception as e:
        logger.warning(f"Error loading company guide for checklist: {e}")
        company_guide = enrich_company_hiring_guide(target_company, {})

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "success": True,
            "data": checklist_info,
            "company_guide": company_guide
        }), 200

    return render_template(
        "company_checklist.html",
        data=checklist_info,
        target_company=target_company,
        available_companies=available_companies,
        student_id=student_id,
        company_guide=company_guide
    )


@tracker_bp.route("/api/company-checklist/toggle-task", methods=["POST"])
def api_toggle_checklist_task():
    """
    Toggles a checklist task completed status and updates overall progress (#192).
    """
    payload = request.get_json(silent=True) or {}
    student_id = payload.get("student_id") or flask_session.get("user_id") or "default_student"
    company_name = payload.get("company_name", "Google").strip()
    category = payload.get("category", "").strip()
    task_id = payload.get("task_id", "").strip()
    completed = bool(payload.get("completed", False))

    current_data = get_company_checklist(student_id, company_name)
    checklist = current_data["checklist"]

    if category in checklist:
        for t in checklist[category]:
            if t["id"] == task_id:
                t["completed"] = completed
                break


    if completed:
        try:
            record_preparation_activity(
                student_id=student_id,
                activity_type="checklist_task",
                metadata={"company": company_name, "task_id": task_id, "category": category}
            )
        except Exception as e_streak:
            logger.warning(f"Could not record streak for checklist task: {e_streak}")

    save_company_checklist(student_id, company_name, checklist)
    updated_info = get_company_checklist(student_id, company_name)

    return jsonify({
        "success": True,
        "overall_percentage": updated_info["overall_percentage"],
        "completed_tasks": updated_info["completed_tasks"],
        "category_percentage": updated_info["category_stats"].get(category, {}).get("percentage", 0.0)
    }), 200


@tracker_bp.route("/api/company-checklist/reset", methods=["POST"])
def api_reset_checklist():
    """
    Resets the checklist tasks for a specific target company (#192).
    """
    payload = request.get_json(silent=True) or {}
    student_id = payload.get("student_id") or flask_session.get("user_id") or "default_student"
    company_name = payload.get("company_name", "Google").strip()

    reset_company_checklist(student_id, company_name)
    refreshed = get_company_checklist(student_id, company_name)
    return jsonify({
        "success": True,
        "message": f"Checklist for {company_name} reset successfully.",
        "data": refreshed
    }), 200


from utils.drive_day_checklist import (
    get_drive_day_checklist,
    save_drive_day_checklist,
    toggle_checklist_item,
    add_checklist_item,
    rename_checklist_item,
    delete_checklist_item,
    reset_drive_day_checklist,
    switch_drive_mode,
    calculate_checklist_progress,
    get_default_checklist,
    get_dashboard_drive_reminder,
)


def _verify_drive_day_application_ownership(
    student_id: str, application_id: Optional[str]
) -> Tuple[bool, Optional[Dict[str, Any]], Optional[Tuple[Dict[str, Any], int]]]:
    """
    Verifies that the target application_id exists and is owned by the student (#651).
    Returns: (is_valid, application_record, error_tuple)
    """
    clean_id = (application_id or "").strip()
    if not clean_id:
        return True, None, None

    # Check if application belongs to the student
    app_record = get_job_application_by_id(clean_id, student_id)
    if app_record:
        return True, app_record, None

    # Check if application exists for another student
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT student_id FROM job_applications WHERE id = ?", (clean_id,))
        row = cursor.fetchone()
        if row:
            if row["student_id"] != student_id:
                return False, None, ({"success": False, "error": "Access denied: application does not belong to you."}, 403)
            return True, None, None
        return False, None, ({"success": False, "error": "Application not found."}, 404)
    finally:
        conn.close()


@tracker_bp.route("/drive-day-checklist", methods=["GET"])
def drive_day_checklist_view():
    """
    Drive Day Practical Readiness Checklist View (#651).
    Displays categorized checklist across Documents, Technical Setup, Logistics, and Mindset
    for Offline and Online recruitment drives with tick-off progress and application binding.
    """
    student_id = request.args.get("student_id") or flask_session.get("user_id") or "default_student"
    application_id = (request.args.get("application_id") or "").strip()
    drive_mode = request.args.get("mode")

    attached_app = None
    if application_id:
        valid, app_rec, err = _verify_drive_day_application_ownership(student_id, application_id)
        if not valid:
            status_code = err[1] if err else 403
            if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest" or "application/json" in request.headers.get("Accept", ""):
                return jsonify(err[0]), status_code
            if status_code == 403:
                abort(403)
            flash("Target application record not found.", "warning")
            return redirect(url_for("tracker.drive_day_checklist_view"))
        attached_app = app_rec

    checklist_info = get_drive_day_checklist(
        student_id=student_id,
        application_id=application_id if attached_app else None,
        drive_mode=drive_mode,
    )
    user_apps = get_job_applications(student_id=student_id)

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest" or "application/json" in request.headers.get("Accept", ""):
        return jsonify({
            "success": True,
            "checklist": checklist_info,
            "attached_application": attached_app,
        }), 200

    return render_template(
        "drive_day_checklist.html",
        checklist=checklist_info,
        attached_application=attached_app,
        applications=user_apps,
        selected_application_id=application_id if attached_app else "",
        active_mode=checklist_info.get("drive_mode", "offline"),
        student_id=student_id,
    )


@tracker_bp.route("/api/drive-day-checklist/toggle", methods=["POST"])
def api_toggle_drive_day_checklist():
    """Toggles completion state of a drive day checklist item (#651)."""
    payload = request.get_json(silent=True) or {}
    student_id = payload.get("student_id") or flask_session.get("user_id") or "default_student"
    application_id = (payload.get("application_id") or "").strip()
    item_id = str(payload.get("item_id") or "").strip()
    completed = bool(payload.get("completed", False))

    if not item_id:
        return jsonify({"success": False, "error": "Item ID is required."}), 400

    valid, _, err = _verify_drive_day_application_ownership(student_id, application_id)
    if not valid:
        return jsonify(err[0]), err[1]

    try:
        updated = toggle_checklist_item(
            student_id=student_id,
            application_id=application_id or None,
            item_id=item_id,
            completed=completed,
        )
        return jsonify({"success": True, "data": updated}), 200
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 404
    except Exception as e:
        logger.error(f"Error toggling drive day checklist item: {e}")
        return jsonify({"success": False, "error": "Internal error toggling item."}), 500


@tracker_bp.route("/api/drive-day-checklist/item", methods=["POST"])
def api_add_drive_day_checklist_item():
    """Adds a new custom item to a checklist group (#651)."""
    payload = request.get_json(silent=True) or {}
    student_id = payload.get("student_id") or flask_session.get("user_id") or "default_student"
    application_id = (payload.get("application_id") or "").strip()
    category = (payload.get("category") or "documents").strip()
    text = (payload.get("text") or "").strip()

    if not text:
        return jsonify({"success": False, "error": "Item description is required."}), 400

    valid, _, err = _verify_drive_day_application_ownership(student_id, application_id)
    if not valid:
        return jsonify(err[0]), err[1]

    try:
        updated = add_checklist_item(
            student_id=student_id,
            application_id=application_id or None,
            category=category,
            text=text,
        )
        return jsonify({"success": True, "data": updated}), 201
    except Exception as e:
        logger.error(f"Error adding drive day checklist item: {e}")
        return jsonify({"success": False, "error": "Internal error adding item."}), 500


@tracker_bp.route("/api/drive-day-checklist/item", methods=["PUT"])
@tracker_bp.route("/api/drive-day-checklist/rename", methods=["POST"])
def api_rename_drive_day_checklist_item():
    """Renames an existing drive day checklist item (#651)."""
    payload = request.get_json(silent=True) or {}
    student_id = payload.get("student_id") or flask_session.get("user_id") or "default_student"
    application_id = (payload.get("application_id") or "").strip()
    item_id = str(payload.get("item_id") or "").strip()
    text = (payload.get("text") or "").strip()

    if not item_id or not text:
        return jsonify({"success": False, "error": "Item ID and new description are required."}), 400

    valid, _, err = _verify_drive_day_application_ownership(student_id, application_id)
    if not valid:
        return jsonify(err[0]), err[1]

    try:
        updated = rename_checklist_item(
            student_id=student_id,
            application_id=application_id or None,
            item_id=item_id,
            new_text=text,
        )
        return jsonify({"success": True, "data": updated}), 200
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 404
    except Exception as e:
        logger.error(f"Error renaming drive day checklist item: {e}")
        return jsonify({"success": False, "error": "Internal error renaming item."}), 500


@tracker_bp.route("/api/drive-day-checklist/item", methods=["DELETE"])
@tracker_bp.route("/api/drive-day-checklist/delete", methods=["POST"])
def api_delete_drive_day_checklist_item():
    """Deletes an item from the drive day checklist (#651)."""
    payload = request.get_json(silent=True) or {}
    student_id = payload.get("student_id") or flask_session.get("user_id") or "default_student"
    application_id = (payload.get("application_id") or "").strip()
    item_id = str(payload.get("item_id") or "").strip()

    if not item_id:
        return jsonify({"success": False, "error": "Item ID is required."}), 400

    valid, _, err = _verify_drive_day_application_ownership(student_id, application_id)
    if not valid:
        return jsonify(err[0]), err[1]

    try:
        updated = delete_checklist_item(
            student_id=student_id,
            application_id=application_id or None,
            item_id=item_id,
        )
        return jsonify({"success": True, "data": updated}), 200
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 404
    except Exception as e:
        logger.error(f"Error deleting drive day checklist item: {e}")
        return jsonify({"success": False, "error": "Internal error deleting item."}), 500


@tracker_bp.route("/api/drive-day-checklist/reset", methods=["POST"])
def api_reset_drive_day_checklist():
    """Resets the drive day checklist to default items for specified drive mode (#651)."""
    payload = request.get_json(silent=True) or {}
    student_id = payload.get("student_id") or flask_session.get("user_id") or "default_student"
    application_id = (payload.get("application_id") or "").strip()
    mode = (payload.get("mode") or "offline").strip().lower()

    valid, _, err = _verify_drive_day_application_ownership(student_id, application_id)
    if not valid:
        return jsonify(err[0]), err[1]

    try:
        updated = reset_drive_day_checklist(
            student_id=student_id,
            application_id=application_id or None,
            drive_mode=mode,
        )
        return jsonify({"success": True, "message": "Checklist reset to defaults.", "data": updated}), 200
    except Exception as e:
        logger.error(f"Error resetting drive day checklist: {e}")
        return jsonify({"success": False, "error": "Internal error resetting checklist."}), 500


@tracker_bp.route("/api/drive-day-checklist/mode", methods=["POST"])
def api_switch_drive_day_checklist_mode():
    """Switches drive mode (offline or online) for the checklist (#651)."""
    payload = request.get_json(silent=True) or {}
    student_id = payload.get("student_id") or flask_session.get("user_id") or "default_student"
    application_id = (payload.get("application_id") or "").strip()
    mode = (payload.get("mode") or "offline").strip().lower()
    reload_defaults = bool(payload.get("reload_defaults", False))

    valid, _, err = _verify_drive_day_application_ownership(student_id, application_id)
    if not valid:
        return jsonify(err[0]), err[1]

    try:
        updated = switch_drive_mode(
            student_id=student_id,
            application_id=application_id or None,
            new_drive_mode=mode,
            reload_defaults=reload_defaults,
        )
        return jsonify({"success": True, "data": updated}), 200
    except Exception as e:
        logger.error(f"Error switching drive day checklist mode: {e}")
        return jsonify({"success": False, "error": "Internal error switching mode."}), 500


@tracker_bp.route("/document-checklist", methods=["GET"])
def document_checklist_view():
    """Render the placement-day document checklist backed by data/document_checklist.json and session state."""
    from utils.document_checklist_service import get_document_checklist

    checklist = get_document_checklist(flask_session)
    return render_template(
        "document_checklist.html",
        checklist=checklist,
    )


@tracker_bp.route("/api/document-checklist/toggle", methods=["POST"])
def api_toggle_document_checklist_item():
    """Persist tick state for a document checklist item in the current session."""
    from utils.document_checklist_service import toggle_document_item

    payload = request.get_json(silent=True) or {}
    item_id = (payload.get("item_id") or "").strip()
    if not item_id:
        return jsonify({"success": False, "error": "Missing item_id."}), 400
    completed = bool(payload.get("completed", False))
    checklist = toggle_document_item(flask_session, item_id=item_id, completed=completed)
    return jsonify({"success": True, "checklist": checklist}), 200


@tracker_bp.route("/api/document-checklist/item", methods=["POST"])
def api_add_document_checklist_item():
    """Add a custom document item to the session checklist."""
    from utils.document_checklist_service import add_custom_document_item

    payload = request.get_json(silent=True) or {}
    text = (payload.get("text") or "").strip()
    category_key = (payload.get("category") or "custom").strip()
    if not text:
        return jsonify({"success": False, "error": "Document description is required."}), 400
    new_item, checklist = add_custom_document_item(
        flask_session,
        text=text,
        category_key=category_key,
    )
    return jsonify({"success": True, "item": new_item, "checklist": checklist}), 201


@tracker_bp.route("/api/document-checklist/item", methods=["DELETE"])
def api_remove_document_checklist_item():
    """Remove a custom document item from the session checklist."""
    from utils.document_checklist_service import remove_custom_document_item

    payload = request.get_json(silent=True) or {}
    item_id = (payload.get("item_id") or request.args.get("item_id") or "").strip()
    if not item_id:
        return jsonify({"success": False, "error": "Missing item_id."}), 400
    removed, checklist = remove_custom_document_item(flask_session, item_id=item_id)
    if not removed:
        return jsonify({"success": False, "error": "Custom item not found."}), 404
    return jsonify({"success": True, "checklist": checklist}), 200


@tracker_bp.route("/api/document-checklist/reset", methods=["POST"])
def api_reset_document_checklist():
    """Reset ticks and custom items in the current session."""
    from utils.document_checklist_service import reset_document_checklist

    checklist = reset_document_checklist(flask_session)
    return jsonify({"success": True, "checklist": checklist}), 200



@tracker_bp.route("/applications/import/preview", methods=["POST"])
def preview_application_import():
    student_id = _application_import_student_id()
    try:
        repreview_token = request.form.get("token", "").strip()
        existing_preview = _APPLICATION_IMPORT_PREVIEWS.get(repreview_token) if repreview_token else None
        if (
            not request.files.get("csv_file")
            and existing_preview
            and existing_preview.get("student_id") == student_id
            and time.time() - existing_preview.get("created_at", 0) <= 1800
        ):
            headers = existing_preview["headers"]
            rows = existing_preview["rows"]
            mapping = {
                field: request.form.get(f"mapping_{field}", "").strip()
                for field in APPLICATION_IMPORT_FIELDS
            }
            token = repreview_token
            existing_preview["created_at"] = time.time()
        else:
            headers, rows = _read_application_import_csv(request.files.get("csv_file"))
            mapping = _suggest_application_import_mapping(headers)
            now = time.time()
            for stale_token, stale_preview in list(_APPLICATION_IMPORT_PREVIEWS.items()):
                if now - stale_preview.get("created_at", now) > 1800:
                    _APPLICATION_IMPORT_PREVIEWS.pop(stale_token, None)
            token = uuid.uuid4().hex
            _APPLICATION_IMPORT_PREVIEWS[token] = {
                "student_id": student_id,
                "headers": headers,
                "rows": rows,
                "created_at": now,
            }

        preview_rows = _build_application_import_preview(student_id, headers, rows, mapping)
        summary = _summarize_application_import_preview(preview_rows)
        return render_template(
            "application_import.html",
            token=token,
            student_id=student_id,
            headers=headers,
            mapping=mapping,
            preview_rows=preview_rows,
            import_fields=APPLICATION_IMPORT_FIELDS,
            valid_rows=summary["valid_rows"],
            invalid_rows=summary["invalid_rows"],
            duplicate_rows=summary["duplicate_rows"],
            ready_to_import_rows=summary["ready_to_import_rows"],
            summary=summary,
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("job_applications_tracker", student_id=student_id))


@tracker_bp.route("/api/applications/import/preview", methods=["POST"])
def api_preview_application_import():
    """JSON preview endpoint supporting multipart CSV upload or raw CSV string."""
    student_id = _application_import_student_id()
    try:
        if request.files.get("csv_file"):
            headers, rows = _read_application_import_csv(request.files.get("csv_file"))
            mapping = _suggest_application_import_mapping(headers)
        else:
            payload = request.get_json(silent=True) or {}
            token_in = (payload.get("token") or "").strip()
            if token_in and token_in in _APPLICATION_IMPORT_PREVIEWS and not payload.get("csv_content"):
                cached = _APPLICATION_IMPORT_PREVIEWS[token_in]
                if cached.get("student_id") != student_id or time.time() - cached.get("created_at", 0) > 1800:
                    return jsonify({"success": False, "error": "Import preview token expired."}), 400
                headers = cached["headers"]
                rows = cached["rows"]
                mapping = payload.get("mapping") or _suggest_application_import_mapping(headers)
            else:
                headers, rows = _parse_application_csv_content(payload.get("csv_content", ""))
                mapping = payload.get("mapping") or _suggest_application_import_mapping(headers)

        now = time.time()
        for stale_token, stale_preview in list(_APPLICATION_IMPORT_PREVIEWS.items()):
            if now - stale_preview.get("created_at", now) > 1800:
                _APPLICATION_IMPORT_PREVIEWS.pop(stale_token, None)

        token = uuid.uuid4().hex
        _APPLICATION_IMPORT_PREVIEWS[token] = {
            "student_id": student_id,
            "headers": headers,
            "rows": rows,
            "created_at": now,
        }
        preview_rows = _build_application_import_preview(student_id, headers, rows, mapping)
        summary = _summarize_application_import_preview(preview_rows)
        return jsonify({
            "success": True,
            "token": token,
            "headers": headers,
            "mapping": mapping,
            "preview_rows": preview_rows,
            "summary": summary,
        }), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@tracker_bp.route("/api/applications/import/confirm", methods=["POST"])
def api_confirm_application_import():
    """Confirm CSV import from JSON payload, skipping duplicates by default."""
    student_id = _application_import_student_id()
    payload = request.get_json(silent=True) or {}
    token = (payload.get("token") or "").strip()
    preview = _APPLICATION_IMPORT_PREVIEWS.pop(token, None)
    if (
        not preview
        or preview.get("student_id") != student_id
        or time.time() - preview.get("created_at", 0) > 1800
    ):
        return jsonify({"success": False, "error": "Import preview expired. Upload CSV again."}), 400

    mapping = payload.get("mapping") or _suggest_application_import_mapping(preview["headers"])
    duplicate_actions = payload.get("duplicate_actions") or {}
    preview_rows = _build_application_import_preview(
        student_id,
        preview["headers"],
        preview["rows"],
        mapping,
    )

    imported = 0
    updated = 0
    merged = 0
    skipped = []
    skipped_duplicates = 0
    skipped_invalid = 0

    for row in preview_rows:
        row_number = row["row_number"]
        values = row["values"]
        if row["errors"]:
            skipped_invalid += 1
            skipped.append({"row_number": row_number, "errors": row["errors"]})
            continue
        if row["duplicate"]:
            action = str(duplicate_actions.get(str(row_number)) or duplicate_actions.get(row_number) or "skip")
            if row["duplicate_source"] == "csv":
                if action != "keep_both":
                    skipped_duplicates += 1
                    skipped.append({"row_number": row_number, "errors": ["Skipped duplicate CSV row."]})
                    continue
            elif row["duplicate_source"] == "existing":
                target_id = str(row["duplicate"].get("application_id") or "")
                try:
                    if action == "skip":
                        skipped_duplicates += 1
                        skipped.append({"row_number": row_number, "errors": ["Skipped duplicate existing application."]})
                        continue
                    if action == "update":
                        update_imported_application(target_id, student_id, values)
                        updated += 1
                        continue
                    if action == "merge":
                        merge_imported_application_into_existing(target_id, student_id, values)
                        merged += 1
                        continue
                    if action != "keep_both":
                        skipped_duplicates += 1
                        skipped.append({"row_number": row_number, "errors": ["Invalid duplicate action."]})
                        continue
                except (ValueError, RuntimeError) as exc:
                    skipped.append({"row_number": row_number, "errors": [str(exc)]})
                    continue

        save_job_application(
            app_id=f"app-{uuid.uuid4().hex[:12]}",
            student_id=student_id,
            company_name=values["company_name"],
            role_title=values["role_title"],
            status=values["status"] or "Applied",
            application_date=values["application_date"] or None,
            job_url=values["job_url"],
            job_description=values["job_description"],
            notes=values["notes"],
            location=values["location"] or "Remote",
            job_type=values["job_type"] or "Full-Time",
            experience_level=values["experience_level"] or "Entry-Level",
        )
        imported += 1

    return jsonify({
        "success": True,
        "imported": imported,
        "updated": updated,
        "merged": merged,
        "skipped_duplicates": skipped_duplicates,
        "skipped_invalid": skipped_invalid,
        "skipped": skipped,
    }), 200


@tracker_bp.route("/applications/import/confirm", methods=["POST"])

@tracker_bp.route("/applications/import/confirm", methods=["POST"])
def confirm_application_import():
    student_id = _application_import_student_id()
    token = request.form.get("token", "").strip()
    preview = _APPLICATION_IMPORT_PREVIEWS.pop(token, None)

    if (
        not preview
        or preview["student_id"] != student_id
        or time.time() - preview["created_at"] > 1800
    ):
        flash("This import preview has expired. Please upload the CSV again.", "danger")
        return redirect(url_for("job_applications_tracker", student_id=student_id))

    mapping = {
        field: request.form.get(f"mapping_{field}", "").strip()
        for field in APPLICATION_IMPORT_FIELDS
    }

    preview_rows = _build_application_import_preview(
        student_id,
        preview["headers"],
        preview["rows"],
        mapping,
    )

    imported = 0
    updated = 0
    merged = 0
    skipped = []

    for row in preview_rows:
        row_number = row["row_number"]
        values = row["values"]

        if row["errors"]:
            skipped.append({
                "row_number": row_number,
                "errors": row["errors"],
            })
            continue

        if row["duplicate"]:
            action = request.form.get(
                f"duplicate_action_{row_number}", "skip"
            )

            if row["duplicate_source"] == "csv":
                if action != "keep_both":
                    skipped.append({
                        "row_number": row_number,
                        "errors": ["Skipped duplicate CSV row."],
                    })
                    continue

            elif row["duplicate_source"] == "existing":
                target_id = request.form.get(
                    f"duplicate_application_id_{row_number}", ""
                ).strip()

                # Never trust the submitted target ID. It must match
                # the duplicate detected again by the server.
                detected_id = str(
                    row["duplicate"].get("application_id") or ""
                )

                if not target_id or target_id != detected_id:
                    skipped.append({
                        "row_number": row_number,
                        "errors": ["Duplicate target validation failed."],
                    })
                    continue

                try:
                    if action == "skip":
                        skipped.append({
                            "row_number": row_number,
                            "errors": ["Skipped by user."],
                        })
                        continue

                    elif action == "update":
                        update_imported_application(
                            target_id,
                            student_id,
                            values,
                        )
                        updated += 1
                        continue

                    elif action == "merge":
                        merge_imported_application_into_existing(
                            target_id,
                            student_id,
                            values,
                        )
                        merged += 1
                        continue

                    elif action != "keep_both":
                        skipped.append({
                            "row_number": row_number,
                            "errors": ["Invalid duplicate action."],
                        })
                        continue

                except (ValueError, RuntimeError) as exc:
                    skipped.append({
                        "row_number": row_number,
                        "errors": [str(exc)],
                    })
                    continue

        save_job_application(
            app_id=f"app-{uuid.uuid4().hex[:12]}",
            student_id=student_id,
            company_name=values["company_name"],
            role_title=values["role_title"],
            status=values["status"] or "Applied",
            application_date=values["application_date"] or None,
            job_url=values["job_url"],
            job_description=values["job_description"],
            notes=values["notes"],
            location=values["location"] or "Remote",
            job_type=values["job_type"] or "Full-Time",
            experience_level=values["experience_level"] or "Entry-Level",
        )
        imported += 1

    return render_template(
        "application_import_result.html",
        imported=imported,
        updated=updated,
        merged=merged,
        skipped=skipped,
        student_id=student_id,
    )



@tracker_bp.route("/api/applications/<app_id>", methods=["GET", "PUT", "POST"])
def api_application_detail_operations(app_id: str):
    """
    Retrieves, updates, or deletes a specific candidate application record.
    """
    json_data = request.get_json(silent=True) if request.is_json else {}
    if not isinstance(json_data, dict):
        json_data = {}
    student_id = (
        request.args.get("student_id")
        or json_data.get("student_id")
        or request.form.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    if request.method == "GET":
        app_record = get_job_application_by_id(app_id, student_id)
        if not app_record:
            return jsonify({"success": False, "error": "Application not found or unauthorized."}), 404
        return jsonify({"success": True, "application": app_record}), 200

    if request.method in ["PUT", "POST"]:
        payload = request.get_json(silent=True) or request.form
        existing = get_job_application_by_id(app_id, student_id)
        if not existing:
            return jsonify({"success": False, "error": "Application not found or unauthorized."}), 404

        company = (payload.get("company_name") or payload.get("company") or existing["company_name"]).strip()
        role = (payload.get("role_title") or payload.get("role") or existing["role_title"]).strip()
        raw_status = (payload.get("status") or existing["status"]).strip()
        status = "Selected" if raw_status == "Offered" else raw_status
        if status not in APPLICATION_STAGES:
            status = existing["status"]

        app_date = payload.get("application_date") or existing.get("application_date")
        job_url = payload.get("job_url") if payload.get("job_url") is not None else existing.get("job_url")
        resume_link_supplied = "resume_analysis_id" in payload
        resume_analysis_id = (payload.get("resume_analysis_id") or "").strip()
        resume_snapshot = None
        if resume_link_supplied and resume_analysis_id:
            resume_snapshot = _resume_link_snapshot(student_id, resume_analysis_id)
            if not resume_snapshot:
                return jsonify({
                    "success": False,
                    "error": "The selected resume version is not available for this account."
                }), 400
        job_description = payload.get("job_description")
        if job_description is None:
            job_description = existing.get("job_description_snapshot") or existing.get("job_description") or ""
        if resume_snapshot:
            job_description = resume_snapshot["job_description"]
        notes = payload.get("notes") if payload.get("notes") is not None else existing.get("notes")
        location = payload.get("location") or existing.get("location") or "Remote"
        job_type = payload.get("job_type") or existing.get("job_type") or "Full-Time"
        exp_level = payload.get("experience_level") or existing.get("experience_level") or "Entry-Level"
        deadline_date = payload.get("deadline_date") if "deadline_date" in payload else existing.get("deadline_date")
        if isinstance(deadline_date, str):
            deadline_date = deadline_date.strip() or None

        updated = update_job_application(
            app_id=app_id,
            student_id=student_id,
            company_name=company,
            role_title=role,
            status=status,
            application_date=app_date,
            job_url=job_url,
            job_description=job_description,
            notes=notes,
            location=location,
            job_type=job_type,
            experience_level=exp_level,
            resume_analysis_id=(
                resume_snapshot["id"] if resume_snapshot
                else (None if resume_link_supplied else existing.get("resume_analysis_id"))
            ),
            resume_filename=(
                resume_snapshot["filename"] if resume_snapshot
                else (None if resume_link_supplied else existing.get("resume_filename"))
            ),
            resume_version=(
                resume_snapshot["version"] if resume_snapshot
                else (None if resume_link_supplied else existing.get("resume_version"))
            ),
            job_description_snapshot=job_description or None,
            deadline_date=deadline_date
        )
        if updated:
            refreshed = get_job_application_by_id(app_id, student_id)
            return jsonify({
                "success": True,
                "message": "Application updated successfully.",
                "application": refreshed
            }), 200
        return jsonify({"success": False, "error": "Failed to update application."}), 500

    if request.method == "DELETE":
        deleted = delete_job_application(app_id=app_id, student_id=student_id)
        return jsonify({"success": deleted}), (200 if deleted else 404)


@tracker_bp.route("/api/applications/<app_id>/follow-up-note", methods=["GET", "POST"])
def api_application_follow_up_note(app_id: str):
    """
    Generates a tailored post-interview thank-you, follow-up, or offer acknowledgement note (#847).
    Uses the company name from the tracked application and the single detail provided by the student.
    Drafts are strictly under 150 words and are never sent automatically.
    """
    json_data = request.get_json(silent=True) if request.is_json else {}
    if not isinstance(json_data, dict):
        json_data = {}

    student_id = (
        request.args.get("student_id")
        or json_data.get("student_id")
        or request.form.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    app_record = get_job_application_by_id(app_id, student_id)
    if not app_record:
        return jsonify({"success": False, "error": "Application not found or unauthorized."}), 404

    note_type = (
        request.args.get("type")
        or request.args.get("note_type")
        or json_data.get("type")
        or json_data.get("note_type")
        or request.form.get("type")
        or request.form.get("note_type")
        or "thank_you"
    )

    detail = (
        request.args.get("detail")
        or request.args.get("interview_detail")
        or json_data.get("detail")
        or json_data.get("interview_detail")
        or request.form.get("detail")
        or request.form.get("interview_detail")
        or ""
    )

    company_name = app_record.get("company_name") or "Target Company"
    role_title = app_record.get("role_title") or ""
    interviewer_name = (
        request.args.get("interviewer_name")
        or json_data.get("interviewer_name")
        or json_data.get("interviewer")
        or request.form.get("interviewer_name")
        or ""
    ).strip()
    tone = (
        request.args.get("tone")
        or json_data.get("tone")
        or request.form.get("tone")
        or "formal"
    ).strip()

    agent = FollowUpNoteAgent()
    note_payload = agent.generate_note(
        company_name=company_name,
        note_type=note_type,
        interview_detail=detail,
        role_title=role_title,
        interviewer_name=interviewer_name,
        tone=tone,
    )
    note_payload["application_id"] = app_id
    note_payload["auto_send"] = False  # Strictly no auto-send
    note_payload["stored_in_db"] = False

    return jsonify(note_payload), 200


@tracker_bp.route("/api/applications/follow-up-note", methods=["POST"])
def api_generic_follow_up_note():
    """
    Direct follow-up note generator by application_id or company_name (#847).
    """
    json_data = request.get_json(silent=True) if request.is_json else {}
    if not isinstance(json_data, dict):
        json_data = {}

    student_id = (
        json_data.get("student_id")
        or request.form.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    app_id = (json_data.get("application_id") or json_data.get("app_id") or request.form.get("application_id") or "").strip()
    company_name = (json_data.get("company_name") or request.form.get("company_name") or "").strip()
    role_title = (json_data.get("role_title") or request.form.get("role_title") or "").strip()

    if app_id:
        app_record = get_job_application_by_id(app_id, student_id)
        if app_record:
            company_name = app_record.get("company_name") or company_name
            role_title = app_record.get("role_title") or role_title
        elif not company_name:
            return jsonify({"success": False, "error": "Application not found or unauthorized."}), 404

    if not company_name:
        return jsonify({"success": False, "error": "Company name or valid application ID is required."}), 400

    note_type = json_data.get("type") or json_data.get("note_type") or request.form.get("type") or "thank_you"
    detail = (
        json_data.get("topic_discussed")
        or json_data.get("topic")
        or json_data.get("detail")
        or json_data.get("interview_detail")
        or request.form.get("detail")
        or ""
    )
    interviewer_name = (
        json_data.get("interviewer_name")
        or json_data.get("interviewer")
        or request.form.get("interviewer_name")
        or ""
    ).strip()
    tone = (json_data.get("tone") or request.form.get("tone") or "formal").strip()

    agent = FollowUpNoteAgent()
    note_payload = agent.generate_note(
        company_name=company_name,
        note_type=note_type,
        interview_detail=detail,
        role_title=role_title,
        interviewer_name=interviewer_name,
        tone=tone,
    )
    if app_id:
        note_payload["application_id"] = app_id
    note_payload["auto_send"] = False
    note_payload["stored_in_db"] = False

    return jsonify(note_payload), 200


@tracker_bp.route("/api/interview/follow-up", methods=["POST"])
def api_interview_follow_up_generator():
    """
    Stateless post-interview follow-up generator (#1806).
    Requires company, role, interviewer name, and one topic discussed;
    generates a short draft in the requested tone without persisting inputs
    beyond the session.
    """
    payload = request.get_json(silent=True) if request.is_json else {}
    if not isinstance(payload, dict):
        payload = {}

    raw_company = payload.get("company_name") or payload.get("company") or request.form.get("company_name") or request.form.get("company")
    raw_role = payload.get("role_title") or payload.get("role") or request.form.get("role_title") or request.form.get("role")
    raw_interviewer = (
        payload.get("interviewer_name")
        or payload.get("interviewer")
        or request.form.get("interviewer_name")
        or request.form.get("interviewer")
    )
    raw_topic = (
        payload.get("topic_discussed")
        or payload.get("topic")
        or payload.get("detail")
        or request.form.get("topic_discussed")
        or request.form.get("topic")
    )
    tone = (payload.get("tone") or request.form.get("tone") or "formal").strip()
    note_type = (payload.get("type") or payload.get("note_type") or request.form.get("note_type") or "thank_you").strip()

    try:
        cleaned = validate_follow_up_inputs(
            company_name=raw_company,
            role_title=raw_role,
            interviewer_name=raw_interviewer,
            topic_discussed=raw_topic,
        )
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400

    agent = FollowUpNoteAgent()
    note_payload = agent.generate_note(
        company_name=cleaned["company_name"],
        role_title=cleaned["role_title"],
        interviewer_name=cleaned["interviewer_name"],
        interview_detail=cleaned["topic_discussed"],
        note_type=note_type,
        tone=tone,
    )
    note_payload["auto_send"] = False
    note_payload["stored_in_db"] = False
    return jsonify(note_payload), 200


@tracker_bp.route("/api/export/csv/<data_type>", methods=["GET"])
def api_export_csv(data_type):
    """
    Export student placement preparation data to CSV (#274).
    Supported types: applications, interviews, notes, coding.
    """
    from utils.csv_export_service import get_csv_export
    student_id = flask_session.get("user_id") or "default_student"
    try:
        csv_data, filename = get_csv_export(data_type, student_id)
        response = Response(csv_data, mimetype="text/csv")
        response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        logger.error(f"Error generating CSV export for {data_type}: {e}")
        return jsonify({"success": False, "error": "Internal error generating CSV export."}), 500


@tracker_bp.route("/api/reminders/deadlines", methods=["GET", "POST"])
def student_deadline_reminders_endpoint():
    """
    GET: Scans and retrieves all active upcoming job application and interview deadline reminders.
    POST: Triggers an on-demand scan and synchronization of reminders for the candidate.
    """
    student_id = flask_session.get("user_id") or "default_student"
    urgency_filter = request.args.get("urgency")
    include_acknowledged = request.args.get("include_acknowledged", "false").lower() == "true"

    if request.method == "POST":
        reminders = scan_and_generate_student_reminders(student_id)
        return jsonify({
            "status": "success",
            "message": f"Scanned and updated deadline reminders for student '{student_id}'.",
            "count": len(reminders),
            "reminders": reminders
        }), 200

    # GET: Scan and fetch
    scan_and_generate_student_reminders(student_id)
    reminders = list_student_reminders(
        student_id=student_id,
        include_acknowledged=include_acknowledged,
        urgency_filter=urgency_filter
    )
    return jsonify({
        "status": "success",
        "student_id": student_id,
        "count": len(reminders),
        "reminders": reminders
    }), 200


@tracker_bp.route("/api/reminders/deadlines/<reminder_id>/acknowledge", methods=["POST"])
def acknowledge_deadline_reminder_endpoint(reminder_id: str):
    """Marks an upcoming deadline reminder as acknowledged/dismissed."""
    student_id = flask_session.get("user_id") or "default_student"
    success = acknowledge_deadline_reminder(student_id=student_id, reminder_id=reminder_id)
    if not success:
        return jsonify({"status": "error", "message": "Reminder not found or already acknowledged."}), 404
    return jsonify({
        "status": "success",
        "message": "Deadline reminder acknowledged successfully."
    }), 200


@tracker_bp.route("/api/reminders/preferences", methods=["GET", "PUT", "PATCH"])
def student_reminder_preferences_endpoint():
    """
    GET: Retrieves student's deadline reminder preferences.
    PUT/PATCH: Updates alert lead days, email toggle, dashboard alert settings.
    """
    student_id = flask_session.get("user_id") or "default_student"

    if request.method == "GET":
        prefs = get_student_deadline_preferences(student_id)
        return jsonify({
            "status": "success",
            "preferences": prefs
        }), 200

    payload = request.get_json(silent=True) or request.form.to_dict()
    updated = update_student_deadline_preferences(
        student_id=student_id,
        alert_lead_days=int(payload["alert_lead_days"]) if "alert_lead_days" in payload else None,
        email_alerts_enabled=payload.get("email_alerts_enabled") in (True, "true", "1") if "email_alerts_enabled" in payload else None,
        dashboard_alerts_enabled=payload.get("dashboard_alerts_enabled") in (True, "true", "1") if "dashboard_alerts_enabled" in payload else None,
        urgency_threshold_hours=int(payload["urgency_threshold_hours"]) if "urgency_threshold_hours" in payload else None
    )
    return jsonify({
        "status": "success",
        "message": "Updated deadline reminder preferences.",
        "preferences": updated
    }), 200


@tracker_bp.route("/api/reminders/send-upcoming", methods=["POST"])
@tracker_bp.route("/api/reminders/send", methods=["POST"])
def api_send_upcoming_deadline_reminders():
    """
    API endpoint to trigger upcoming application & interview deadline reminders (#298).
    Can be invoked by external cron schedulers or administrative tasks.
    """
    payload = request.get_json(silent=True) or {}
    student_id = request.args.get("student_id") or payload.get("student_id")
    result = send_upcoming_deadline_reminders(student_id=student_id)
    return jsonify(result), 200


@tracker_bp.route("/api/offers", methods=["GET", "POST"])
def api_offers_list_create():
    """
    List and create private student job offers (#330).
    """
    from utils.offer_comparison_service import get_student_offers, create_job_offer
    student_id = flask_session.get("user_id") or "default_student"

    if request.method == "GET":
        offers = get_student_offers(student_id)
        return jsonify({"success": True, "offers": offers}), 200

    payload = request.get_json(silent=True) or request.form
    try:
        res = create_job_offer(
            student_id=student_id,
            company_name=payload.get("company_name", ""),
            role_title=payload.get("role_title", ""),
            base_salary=float(payload.get("base_salary", 0)),
            bonus=float(payload.get("bonus", 0)),
            equity_annual=float(payload.get("equity_annual", 0)),
            location=payload.get("location", "Remote"),
            work_mode=payload.get("work_mode", "Hybrid"),
            benefits_summary=payload.get("benefits_summary", ""),
            deadline_date=payload.get("deadline_date"),
            notes=payload.get("notes", "")
        )
        return jsonify(res), 201
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error creating job offer: {e}")
        return jsonify({"success": False, "error": "Internal error creating offer."}), 500


@tracker_bp.route("/api/offers/compare", methods=["POST"])
def api_offers_compare():
    """
    Compare selected private student job offers side-by-side (#330).
    """
    from utils.offer_comparison_service import compare_job_offers
    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form
    offer_ids = payload.get("offer_ids") or []
    if isinstance(offer_ids, str):
        offer_ids = [o.strip() for o in offer_ids.split(",") if o.strip()]

    try:
        comparison = compare_job_offers(student_id, offer_ids)
        return jsonify(comparison), 200
    except (KeyError, ValueError) as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error comparing job offers: {e}")
        return jsonify({"success": False, "error": "Internal error comparing offers."}), 500


@tracker_bp.route("/api/offers/compare-breakdown", methods=["POST"])
@csrf.exempt
def api_offers_compare_breakdown():
    """
    Compares 2 or 3 entered job offers with guaranteed vs. variable/one-time
    pay separation, weighted qualitative factors, and financial disclaimer.
    """
    from utils.offer_comparison_service import compare_offer_breakdowns

    payload = request.get_json(silent=True) or {}
    offers = payload.get("offers") or []
    factor_weights = payload.get("weights") or {}

    try:
        result = compare_offer_breakdowns(offers, factor_weights=factor_weights)
        return jsonify(result), 200
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error comparing offer breakdowns: {e}")
        return jsonify({"success": False, "error": "Unable to compare offers."}), 500


@tracker_bp.route("/offers/compare", methods=["GET"])
def offers_compare_page():
    """
    Render private job offers comparison view (#330).
    """
    from utils.offer_comparison_service import get_student_offers
    student_id = flask_session.get("user_id") or "default_student"
    offers = get_student_offers(student_id)
    return render_template("offer_comparison.html", student_id=student_id, offers=offers)


@tracker_bp.route("/api/calendar/timezone", methods=["GET", "PUT"])
def api_calendar_timezone():
    """Retrieve or update the configured timezone metadata for the logged-in student."""
    user_id = flask_session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    if request.method == "GET":
        try:
            from utils.calendar_timezone_service import get_student_timezone_info
            info = get_student_timezone_info(user_id)
            return jsonify({
                "success": True,
                "timezone": info
            }), 200
        except Exception as e:
            logger.error(f"Error fetching timezone settings: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    payload = request.get_json(silent=True) or {}
    tz_id = payload.get("timezone_id")
    auto_detect = bool(payload.get("auto_detect", False))

    if not tz_id or not isinstance(tz_id, str):
        return jsonify({"success": False, "error": "timezone_id must be a non-empty string"}), 400

    from utils.calendar_timezone_service import is_valid_timezone, set_student_timezone
    if not is_valid_timezone(tz_id):
        return jsonify({
            "success": False,
            "error": f"Invalid IANA timezone identifier: {tz_id}"
        }), 400

    try:
        updated_info = set_student_timezone(user_id, tz_id, auto_detect=auto_detect)
        return jsonify({
            "success": True,
            "message": f"Timezone successfully updated to {tz_id}",
            "timezone": updated_info
        }), 200
    except Exception as e:
        logger.error(f"Error updating timezone settings: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@tracker_bp.route("/api/calendar/convert-time", methods=["POST"])
def api_convert_calendar_time():
    """Utility endpoint to convert local wall-clock event time to UTC or vice versa."""
    payload = request.get_json(silent=True) or {}
    direction = payload.get("direction", "local_to_utc")

    from utils.calendar_timezone_service import convert_local_to_utc, convert_utc_to_local
    try:
        if direction == "local_to_utc":
            date_str = payload.get("date", "")
            time_str = payload.get("time", "00:00")
            tz_id = payload.get("timezone_id", "UTC")
            res = convert_local_to_utc(date_str, time_str, tz_id)
            return jsonify({"success": True, "result": res}), 200
        elif direction == "utc_to_local":
            utc_str = payload.get("utc_timestamp", "")
            tz_id = payload.get("timezone_id", "UTC")
            res = convert_utc_to_local(utc_str, tz_id)
            return jsonify({"success": True, "result": res}), 200
        else:
            return jsonify({"success": False, "error": "direction must be 'local_to_utc' or 'utc_to_local'"}), 400
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@tracker_bp.route("/ctc-calculator", methods=["GET"])
def ctc_calculator_view():
    """
    Renders the CTC to In-Hand Salary and Multi-Offer Comparison Calculator (#428).
    Loads configurable tax slabs, deductions, and assumptions from data/salary_calculator_assumptions.json.
    """
    from utils.ctc_calculator_service import load_calculator_assumptions
    assumptions = load_calculator_assumptions()
    return render_template("ctc_calculator.html", assumptions=assumptions)


@tracker_bp.route("/api/ctc-calculator/compare", methods=["POST"])
def api_ctc_calculator_compare():
    """
    Validates salary components and returns comparative in-hand take-home metrics (#428).
    Rejects negative amounts, invalid data types, and computes side-by-side breakdowns.
    """
    payload = request.get_json(silent=True) or {}
    offers_data = payload.get("offers")

    if not offers_data or not isinstance(offers_data, list):
        return jsonify({
            "success": False,
            "error": "Offers list is required. Please provide up to three offer payloads."
        }), 400

    from utils.ctc_calculator_service import compare_offers
    try:
        comparison_result = compare_offers(offers_data)
        return jsonify(comparison_result), 200
    except ValueError as val_err:
        return jsonify({
            "success": False,
            "error": str(val_err)
        }), 400
    except Exception as exc:
        logger.error(f"Unexpected error in /api/ctc-calculator/compare: {exc}")
        return jsonify({
            "success": False,
            "error": "Failed to calculate salary offer comparison. Please review your inputs."
        }), 500


# =====================================================================
# APPLICATION OFFER DECISION NOTES ROUTES (#515)
# =====================================================================

@tracker_bp.route("/tracker/offer-notes", methods=["GET"])
def offer_decision_notes_view():
    """Renders private offer decision notes comparison matrix (#515)."""
    from utils.offer_decision_notes_service import OfferDecisionNotesService
    student_id = flask_session.get("user_id") or "default_student"

    offers = OfferDecisionNotesService.list_offer_notes(student_id)
    return render_template("offer_decision_notes.html", offers=offers)


@tracker_bp.route("/api/offer-notes", methods=["GET"])
def api_list_offer_notes():
    """Lists all private offer decision records for the student (#515)."""
    from utils.offer_decision_notes_service import OfferDecisionNotesService
    student_id = flask_session.get("user_id") or "default_student"

    offers = OfferDecisionNotesService.list_offer_notes(student_id)
    return jsonify({"status": "success", "count": len(offers), "offers": offers}), 200


@tracker_bp.route("/api/offer-notes", methods=["POST"])
def api_create_offer_note():
    """Creates a new private offer decision note (#515)."""
    from utils.offer_decision_notes_service import OfferDecisionNotesService
    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form.to_dict()

    try:
        note = OfferDecisionNotesService.save_offer_notes(
            user_id=student_id,
            company_name=payload.get("company_name", ""),
            role_title=payload.get("role_title", ""),
            ctc_lpa=float(payload.get("ctc_lpa", 0.0)),
            work_location=payload.get("work_location", "Hybrid"),
            bond_terms=payload.get("bond_terms", "None"),
            bond_duration_months=int(payload.get("bond_duration_months", 0)),
            probation_period_months=int(payload.get("probation_period_months", 3)),
            travel_required_pct=int(payload.get("travel_required_pct", 0)),
            growth_potential_rating=int(payload.get("growth_potential_rating", 3)),
            work_life_balance_rating=int(payload.get("work_life_balance_rating", 3)),
            culture_and_team_notes=payload.get("culture_and_team_notes", ""),
            concerns_and_risks=payload.get("concerns_and_risks", ""),
            hr_contact_info=payload.get("hr_contact_info", ""),
            offer_deadline=payload.get("offer_deadline"),
            joining_date=payload.get("joining_date"),
            decision_status=payload.get("decision_status", "under_review"),
            decision_rationale=payload.get("decision_rationale", ""),
            application_id=payload.get("application_id"),
            note_id=payload.get("note_id")
        )
        return jsonify({"status": "success", "offer_note": note}), 201
    except ValueError as ve:
        return jsonify({"success": False, "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error in bulk application action: {e}")
        return jsonify({"success": False, "message": "Bulk action failed."}), 500


@tracker_bp.route("/api/offer-notes/<int:note_id>", methods=["DELETE"])
def api_delete_offer_note(note_id):
    """Deletes an offer decision note (#515)."""
    from utils.offer_decision_notes_service import OfferDecisionNotesService
    student_id = flask_session.get("user_id") or "default_student"

    deleted = OfferDecisionNotesService.delete_offer_note(student_id, note_id)
    if deleted:
        return jsonify({"status": "success", "message": "Offer decision note removed"}), 200
    return jsonify({"status": "not_found", "message": "Offer note not found"}), 404


# ==============================================================================
# Peer Goal Accountability Groups (#peer-groups)
# ==============================================================================

@tracker_bp.route("/peer-groups", methods=["GET"])
@tracker_bp.route("/peer-groups/<group_id>", methods=["GET"])
def peer_groups_view(group_id=None):
    """
    Renders the peer goal accountability groups dashboard.
    Enables students to create private study circles, invite peers,
    track shared milestones, and toggle progress privacy.
    """
    from utils.peer_accountability_service import (
        list_student_groups,
        get_group_details,
    )

    session_uid = flask_session.get("user_id") or flask_session.get("student_id")
    student_id = (
        session_uid
        or request.args.get("student_id")
        or "default_student"
    ).strip()

    groups = list_student_groups(student_id)

    target_group_id = group_id or request.args.get("group_id")
    active_group_data = None
    group_error = None

    if target_group_id:
        try:
            active_group_data = get_group_details(target_group_id, current_student_id=student_id)
        except PermissionError as pe:
            return jsonify({"success": False, "error": str(pe)}), 403
        except KeyError:
            return jsonify({"success": False, "error": "Accountability group not found."}), 404
        except Exception as e:
            group_error = f"Error loading group: {e}"
    elif groups:
        # Default to first group
        try:
            active_group_data = get_group_details(groups[0]["id"], current_student_id=student_id)
        except Exception:
            active_group_data = None

    is_api = (
        request.is_json
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )
    if is_api:
        return jsonify({
            "status": "success",
            "groups": groups,
            "active_group": active_group_data,
            "error": group_error,
        }), 200

    return render_template(
        "peer_groups.html",
        groups=groups,
        active_group=active_group_data,
        group_error=group_error,
        student_id=student_id,
    )


@tracker_bp.route("/api/peer-groups", methods=["GET", "POST"])
def api_peer_groups():
    """
    GET: Lists all peer groups for the authenticated student.
    POST: Creates a new private accountability circle with unique invite code.
    """
    from utils.peer_accountability_service import list_student_groups, create_peer_group

    if request.method == "GET":
        student_id = (
            request.args.get("student_id")
            or flask_session.get("user_id")
            or flask_session.get("student_id")
            or "default_student"
        ).strip()
        groups = list_student_groups(student_id)
        return jsonify({"status": "success", "groups": groups}), 200

    payload = request.get_json(silent=True) or request.form or {}
    student_id = (
        payload.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    name = (payload.get("name") or "").strip()
    if not name:
        return jsonify({"status": "error", "message": "Group name is required."}), 400

    description = payload.get("description", "")
    display_name = payload.get("display_name")

    try:
        new_group = create_peer_group(
            creator_student_id=student_id,
            name=name,
            description=description,
            display_name=display_name,
        )
        return jsonify({
            "status": "success",
            "message": "Peer accountability group created.",
            "group": new_group,
        }), 201
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error creating peer group: {e}")
        return jsonify({"status": "error", "message": "Failed to create group."}), 500


@tracker_bp.route("/api/peer-groups/join", methods=["POST"])
def api_join_peer_group():
    """
    Joins a private peer accountability group via invite code.
    """
    from utils.peer_accountability_service import join_peer_group

    payload = request.get_json(silent=True) or request.form or {}
    student_id = (
        payload.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    invite_code = (payload.get("invite_code") or "").strip()
    if not invite_code:
        return jsonify({"status": "error", "message": "Invite code is required."}), 400

    display_name = payload.get("display_name")
    share_progress = payload.get("share_progress", 1)
    if isinstance(share_progress, str):
        share_progress = 1 if share_progress.lower() in ("1", "true", "yes") else 0

    try:
        res = join_peer_group(
            student_id=student_id,
            invite_code=invite_code,
            display_name=display_name,
            share_progress=share_progress,
        )
        return jsonify({
            "status": "success",
            "message": "Enrolled in peer group successfully.",
            "membership": res,
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 404
    except Exception as e:
        logger.error(f"Error joining peer group: {e}")
        return jsonify({"status": "error", "message": "Failed to join group."}), 500


@tracker_bp.route("/api/peer-groups/<group_id>", methods=["GET"])
def api_get_peer_group(group_id):
    """
    Returns full details for a private peer accountability group,
    with privacy enforcement masking opted-out members and shielding sensitive application data.
    """
    from utils.peer_accountability_service import get_group_details

    student_id = (
        request.args.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    try:
        data = get_group_details(group_id=group_id, current_student_id=student_id)
        return jsonify({"status": "success", "data": data}), 200
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except KeyError as ke:
        return jsonify({"status": "error", "message": str(ke)}), 404
    except Exception as e:
        logger.error(f"Error fetching peer group: {e}")
        return jsonify({"status": "error", "message": "Failed to fetch group details."}), 500


@tracker_bp.route("/api/peer-groups/<group_id>/goals", methods=["POST"])
def api_create_peer_group_goal(group_id):
    """
    Creates a new shared goal/milestone in the peer accountability group.
    """
    from utils.peer_accountability_service import create_group_goal, get_group_details

    payload = request.get_json(silent=True) or request.form or {}
    session_uid = flask_session.get("user_id") or flask_session.get("student_id")
    student_id = (
        session_uid
        or payload.get("student_id")
        or "default_student"
    ).strip()

    try:
        get_group_details(group_id, current_student_id=student_id)
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except KeyError:
        return jsonify({"status": "error", "message": "Accountability group not found."}), 404

    title = (payload.get("title") or "").strip()
    if not title:
        return jsonify({"status": "error", "message": "Goal title is required."}), 400

    category = payload.get("category", "general")
    target_count = payload.get("target_count", 1)
    target_date = payload.get("target_date")
    description = payload.get("description")

    try:
        goal = create_group_goal(
            student_id=student_id,
            group_id=group_id,
            title=title,
            category=category,
            target_count=target_count,
            target_date=target_date,
            description=description,
        )
        return jsonify({
            "status": "success",
            "message": "Shared goal created.",
            "goal": goal,
        }), 201
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error creating peer goal: {e}")
        return jsonify({"status": "error", "message": "Failed to create goal."}), 500


@tracker_bp.route("/api/peer-groups/goals/<goal_id>/progress", methods=["POST"])
def api_update_peer_goal_progress(goal_id):
    """
    Updates completion progress or marks a group task as complete.
    """
    from utils.peer_accountability_service import update_goal_progress

    payload = request.get_json(silent=True) or request.form or {}
    student_id = (
        payload.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    completed_count = payload.get("completed_count")
    is_completed = payload.get("is_completed")
    if is_completed is not None and isinstance(is_completed, str):
        is_completed = is_completed.lower() in ("1", "true", "yes")

    try:
        prog = update_goal_progress(
            student_id=student_id,
            goal_id=goal_id,
            completed_count=completed_count,
            is_completed=is_completed,
        )
        return jsonify({
            "status": "success",
            "message": "Progress recorded.",
            "progress": prog,
        }), 200
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error updating goal progress: {e}")
        return jsonify({"status": "error", "message": "Failed to record progress."}), 500


@tracker_bp.route("/api/peer-groups/<group_id>/privacy", methods=["POST"])
def api_update_peer_group_privacy(group_id):
    """
    Allows a student member to opt in or opt out of public progress sharing with group peers.
    """
    from utils.peer_accountability_service import update_member_privacy

    payload = request.get_json(silent=True) or request.form or {}
    student_id = (
        payload.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    share_progress = payload.get("share_progress")
    if share_progress is not None:
        share_progress = 1 if str(share_progress).lower() in ("1", "true", "yes") else 0
    else:
        share_progress = 1

    display_name = payload.get("display_name")

    try:
        updated = update_member_privacy(
            student_id=student_id,
            group_id=group_id,
            share_progress=share_progress,
            display_name=display_name,
        )
        return jsonify({
            "status": "success",
            "message": "Privacy settings updated.",
            "settings": updated,
        }), 200
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except Exception as e:
        logger.error(f"Error updating peer privacy: {e}")
        return jsonify({"status": "error", "message": "Failed to update privacy settings."}), 500


@tracker_bp.route("/api/peer-groups/<group_id>/leave", methods=["POST"])
def api_leave_peer_group(group_id):
    """
    Leaves a peer accountability group and purges member progress.
    """
    from utils.peer_accountability_service import leave_peer_group

    payload = request.get_json(silent=True) or request.form or {}
    student_id = (
        payload.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    try:
        success = leave_peer_group(student_id=student_id, group_id=group_id)
        if success:
            return jsonify({"status": "success", "message": "Left accountability group."}), 200
        return jsonify({"status": "error", "message": "Member not found in group."}), 404
    except Exception as e:
        logger.error(f"Error leaving peer group: {e}")
        return jsonify({"status": "error", "message": "Failed to leave group."}), 500


# ==============================================================================
# Study Time Tracker & Timer Endpoints (#917)
# ==============================================================================

@tracker_bp.route("/api/study-timer/status", methods=["GET"])
def api_get_study_timer_status():
    """Returns currently active timer session and weekly study summary."""
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    from utils.study_time_tracker import StudyTimeTrackerService
    tracker = StudyTimeTrackerService()

    active = tracker.get_active_session(student_id)
    weekly = tracker.get_weekly_study_data(student_id)

    # Check available preparation goals for linking
    available_goals = []
    try:
        from utils.goal_planner_service import GoalPlannerService
        available_goals = GoalPlannerService().list_student_goals(student_id)
    except Exception as ge:
        logger.debug(f"Could not load student goals for timer linking: {ge}")

    return jsonify({
        "status": "success",
        "active_session": active,
        "weekly_data": weekly,
        "available_goals": available_goals,
    }), 200


@tracker_bp.route("/api/study-timer/start", methods=["POST"])
def api_start_study_timer():
    """Starts a live study timer for a specific preparation topic."""
    student_id = (
        flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    payload = request.get_json(silent=True) or request.form or {}
    topic = payload.get("topic", "").strip()
    goal_id = payload.get("goal_id")
    notes = payload.get("notes")

    if goal_id:
        try:
            goal_id = int(goal_id)
        except (ValueError, TypeError):
            goal_id = None

    if not topic:
        return jsonify({"status": "error", "message": "Preparation topic is required."}), 400

    from utils.study_time_tracker import StudyTimeTrackerService
    tracker = StudyTimeTrackerService()

    try:
        session_info = tracker.start_session(
            student_id=student_id,
            topic=topic,
            goal_id=goal_id,
            notes=notes
        )
        return jsonify({
            "status": "success",
            "message": f"Timer started for {topic.title()}.",
            "session": session_info
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error starting study timer: {e}")
        return jsonify({"status": "error", "message": f"Failed to start timer: {str(e)}"}), 500


@tracker_bp.route("/api/study-timer/stop", methods=["POST"])
def api_stop_study_timer():
    """Stops the active study timer session with capping enforcement."""
    student_id = (
        flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    payload = request.get_json(silent=True) or request.form or {}
    session_id = payload.get("session_id")

    from utils.study_time_tracker import StudyTimeTrackerService
    tracker = StudyTimeTrackerService()

    try:
        if session_id:
            stopped = tracker.stop_session(int(session_id), student_id=student_id)
        else:
            stopped = tracker.stop_active_session(student_id=student_id)

        if not stopped:
            return jsonify({"status": "error", "message": "No active study session found."}), 404

        return jsonify({
            "status": "success",
            "message": "Study session stopped and logged.",
            "session": stopped,
            "is_capped": bool(stopped.get("is_capped")),
            "capped_reason": stopped.get("capped_reason")
        }), 200
    except KeyError:
        return jsonify({"status": "error", "message": "Session not found."}), 404
    except Exception as e:
        logger.error(f"Error stopping study timer: {e}")
        return jsonify({"status": "error", "message": f"Failed to stop timer: {str(e)}"}), 500


@tracker_bp.route("/api/study-timer/log-manual", methods=["POST"])
def api_log_manual_study_time():
    """Manually logs study minutes for a topic."""
    student_id = (
        flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    payload = request.get_json(silent=True) or request.form or {}
    topic = payload.get("topic", "").strip()
    duration_minutes = payload.get("duration_minutes")
    session_date = payload.get("date")
    goal_id = payload.get("goal_id")
    notes = payload.get("notes")

    if not topic:
        return jsonify({"status": "error", "message": "Preparation topic is required."}), 400

    try:
        duration_minutes = float(duration_minutes)
    except (ValueError, TypeError):
        return jsonify({"status": "error", "message": "Valid duration in minutes is required."}), 400

    if goal_id:
        try:
            goal_id = int(goal_id)
        except (ValueError, TypeError):
            goal_id = None

    from utils.study_time_tracker import StudyTimeTrackerService
    tracker = StudyTimeTrackerService()

    try:
        created = tracker.log_manual_session(
            student_id=student_id,
            topic=topic,
            duration_minutes=duration_minutes,
            session_date=session_date,
            goal_id=goal_id,
            notes=notes
        )
        return jsonify({
            "status": "success",
            "message": f"Logged {duration_minutes:g} minutes of {topic.title()} study.",
            "session": created,
            "is_capped": bool(created.get("is_capped")),
            "capped_reason": created.get("capped_reason")
        }), 201
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error logging manual study time: {e}")
        return jsonify({"status": "error", "message": f"Failed to log study time: {str(e)}"}), 500


@tracker_bp.route("/api/study-timer/weekly", methods=["GET"])
def api_get_weekly_study_data():
    """Returns weekly study analytics and chart series."""
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    from utils.study_time_tracker import StudyTimeTrackerService
    tracker = StudyTimeTrackerService()
    data = tracker.get_weekly_study_data(student_id)

    return jsonify({"status": "success", "data": data}), 200


# ==============================================================================
# Application Round Reflections Journal (#986)
# ==============================================================================

def _resolve_reflection_owner() -> Tuple[Optional[str], Any]:
    """
    Resolves the authenticated owner strictly from the server session (#986).
    Never trusts client-supplied student_id to access another user's private entries.
    """
    user_obj = flask_session.get("user")
    session_uid = (
        flask_session.get("user_id")
        or (user_obj.get("id") if isinstance(user_obj, dict) else None)
        or flask_session.get("student_id")
    )

    json_body = request.get_json(silent=True) if request.is_json else None
    requested_sid = request.args.get("student_id") or (
        json_body.get("student_id") if isinstance(json_body, dict) else request.form.get("student_id")
    )

    if not session_uid:
        if current_app.config.get("TESTING") and not current_app.config.get("ENFORCE_LOGIN_IN_TESTS"):
            session_uid = "default_student"
        elif request.path.startswith("/api/") or request.is_json:
            return None, (jsonify({"success": False, "error": "Authentication required."}), 401)
        else:
            return None, redirect(url_for("login", next=request.path))

    if requested_sid and str(requested_sid).strip() != str(session_uid).strip():
        return None, (
            jsonify({"success": False, "error": "Only the owner can access their entries."}),
            403,
        )

    return str(session_uid).strip(), None


def _reflection_error_response(exc: Exception):
    if isinstance(exc, PermissionError):
        return jsonify({"success": False, "error": str(exc)}), 403
    if isinstance(exc, LookupError):
        return jsonify({"success": False, "error": str(exc)}), 404
    if isinstance(exc, ValueError):
        return jsonify({"success": False, "error": str(exc)}), 400
    logger.error("Unexpected application reflections error: %s", exc)
    return jsonify({"success": False, "error": "Failed to process reflection request."}), 500


@tracker_bp.route("/reflections", methods=["GET"])
@tracker_bp.route("/tracker/reflections", methods=["GET"])
def reflections_journal_page():
    """Renders the owner's private interview reflections & recurring revision topics page (#986)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.application_reflections_service import ApplicationReflectionsService

    dashboard = ApplicationReflectionsService.get_reflections_dashboard_data(owner_id)
    apps = get_job_applications(student_id=owner_id)
    resp = make_response(
        render_template(
            "reflections.html",
            dashboard=dashboard,
            applications=apps,
            student_id=owner_id,
        )
    )
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    return resp


@tracker_bp.route("/api/reflections", methods=["GET", "POST"])
def api_reflections_collection():
    """Lists owner-private reflections & recurring topic counts, or creates a round reflection (#986)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.application_reflections_service import ApplicationReflectionsService

    if request.method == "GET":
        dashboard = ApplicationReflectionsService.get_reflections_dashboard_data(owner_id)
        resp = jsonify({"success": True, **dashboard})
        resp.headers["Cache-Control"] = "no-store, private"
        return resp, 200

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    mark_complete_raw = payload.get("mark_complete", False)
    mark_complete = (
        mark_complete_raw.lower() in ("1", "true", "yes")
        if isinstance(mark_complete_raw, str)
        else bool(mark_complete_raw)
    )

    try:
        reflection = ApplicationReflectionsService.save_reflection(
            student_id=owner_id,
            application_id=(payload.get("application_id") or "").strip() or None,
            round_id=(payload.get("round_id") or "").strip() or None,
            round_name=payload.get("round_name"),
            went_well=payload.get("went_well", ""),
            what_was_hard=payload.get("what_was_hard", ""),
            topics_to_revise=payload.get("topics_to_revise"),
            confidence_rating=payload.get("confidence_rating", 3),
            mark_complete=mark_complete,
        )
        return jsonify({"success": True, "reflection": reflection}), 201
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/api/reflections/<reflection_id>", methods=["GET", "PUT", "PATCH", "DELETE"])
def api_reflection_detail(reflection_id: str):
    """Owner-only read, edit, or delete endpoint for a single reflection entry (#986)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.application_reflections_service import ApplicationReflectionsService

    try:
        if request.method == "GET":
            reflection = ApplicationReflectionsService.get_reflection(owner_id, reflection_id)
            resp = jsonify({"success": True, "reflection": reflection})
            resp.headers["Cache-Control"] = "no-store, private"
            return resp, 200

        if request.method == "DELETE":
            ApplicationReflectionsService.delete_reflection(owner_id, reflection_id)
            return jsonify({"success": True, "message": "Reflection deleted."}), 200

        payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
        if not isinstance(payload, dict):
            payload = {}

        existing = ApplicationReflectionsService.get_reflection(owner_id, reflection_id)
        updated = ApplicationReflectionsService.save_reflection(
            student_id=owner_id,
            reflection_id=reflection_id,
            round_name=payload.get("round_name", existing["round_name"]),
            went_well=payload.get("went_well", existing["went_well"]),
            what_was_hard=payload.get("what_was_hard", existing["what_was_hard"]),
            topics_to_revise=(
                payload["topics_to_revise"]
                if "topics_to_revise" in payload
                else existing["topics_to_revise"]
            ),
            confidence_rating=payload.get("confidence_rating", existing["confidence_rating"]),
        )
        return jsonify({"success": True, "reflection": updated}), 200
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/api/applications/<app_id>/rounds", methods=["GET", "POST"])
def api_application_rounds(app_id: str):
    """Lists or adds interview/assessment rounds on a tracked application (#986)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.application_reflections_service import ApplicationReflectionsService

    try:
        if request.method == "GET":
            rounds = ApplicationReflectionsService.list_rounds_with_reflections(owner_id, app_id)
            resp = jsonify({"success": True, "application_id": app_id, "rounds": rounds})
            resp.headers["Cache-Control"] = "no-store, private"
            return resp, 200

        payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
        if not isinstance(payload, dict):
            payload = {}
        completed_raw = payload.get("completed", False)
        completed = (
            completed_raw.lower() in ("1", "true", "yes")
            if isinstance(completed_raw, str)
            else bool(completed_raw)
        )
        rnd = ApplicationReflectionsService.create_round(
            student_id=owner_id,
            application_id=app_id,
            round_name=payload.get("round_name", ""),
            completed=completed,
        )
        return jsonify({"success": True, "round": rnd}), 201
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/api/applications/<app_id>/rounds/<round_id>/complete", methods=["POST"])
def api_complete_application_round(app_id: str, round_id: str):
    """Marks a round on a tracked application as complete so a reflection can be recorded (#986)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.application_reflections_service import ApplicationReflectionsService

    try:
        rnd = ApplicationReflectionsService.mark_round_complete(
            student_id=owner_id,
            application_id=app_id,
            round_id=round_id,
        )
        return jsonify({"success": True, "round": rnd, "can_reflect": True}), 200
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/api/applications/<app_id>/rounds/<round_id>/reflection", methods=["GET", "POST", "PUT"])
def api_round_reflection_upsert(app_id: str, round_id: str):
    """Reads, creates, or updates the private reflection for a completed round (#986)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.application_reflections_service import ApplicationReflectionsService

    try:
        if request.method == "GET":
            rounds = ApplicationReflectionsService.list_rounds_with_reflections(owner_id, app_id)
            match = next((r for r in rounds if r["id"] == round_id), None)
            if not match:
                return jsonify({"success": False, "error": "Interview round not found."}), 404
            resp = jsonify({"success": True, "round": match, "reflection": match.get("reflection")})
            resp.headers["Cache-Control"] = "no-store, private"
            return resp, 200

        payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
        if not isinstance(payload, dict):
            payload = {}
        mark_complete_raw = payload.get("mark_complete", False)
        mark_complete = (
            mark_complete_raw.lower() in ("1", "true", "yes")
            if isinstance(mark_complete_raw, str)
            else bool(mark_complete_raw)
        )
        reflection = ApplicationReflectionsService.save_reflection(
            student_id=owner_id,
            application_id=app_id,
            round_id=round_id,
            round_name=payload.get("round_name"),
            went_well=payload.get("went_well", ""),
            what_was_hard=payload.get("what_was_hard", ""),
            topics_to_revise=payload.get("topics_to_revise"),
            confidence_rating=payload.get("confidence_rating", 3),
            mark_complete=mark_complete,
        )
        status_code = 200 if request.method == "PUT" else 201
        return jsonify({"success": True, "reflection": reflection}), status_code
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/api/applications/<app_id>/reflections", methods=["GET"])
def api_application_reflections_list(app_id: str):
    """Lists all rounds and private reflections for an owned tracked application (#986)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.application_reflections_service import ApplicationReflectionsService

    try:
        rounds = ApplicationReflectionsService.list_rounds_with_reflections(owner_id, app_id)
        reflections = [r["reflection"] for r in rounds if r.get("reflection")]
        resp = jsonify({
            "success": True,
            "application_id": app_id,
            "rounds": rounds,
            "reflections": reflections,
        })
        resp.headers["Cache-Control"] = "no-store, private"
        return resp, 200
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/interview-journal", methods=["GET"])
@tracker_bp.route("/tracker/interview-journal", methods=["GET"])
def post_interview_journal_page():
    """Renders the owner's private post-interview & rejection reflection journal (#2325)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.post_interview_journal_service import (
        VALID_OUTCOMES,
        VALID_ROUND_TYPES,
        summarize_monthly_journal,
    )

    month = (request.args.get("month") or "").strip() or None
    include_ai = str(request.args.get("ai_summary") or "").strip().lower() in ("1", "true", "yes")
    try:
        summary = summarize_monthly_journal(
            owner_id,
            month=month,
            include_ai_summary=include_ai,
        )
    except Exception:
        summary = summarize_monthly_journal(owner_id)

    resp = make_response(
        render_template(
            "interview_journal.html",
            summary=summary,
            round_types=VALID_ROUND_TYPES,
            outcomes=VALID_OUTCOMES,
            student_id=owner_id,
        )
    )
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    return resp


@tracker_bp.route("/api/interview-journal", methods=["GET", "POST"])
def api_post_interview_journal_collection():
    """Lists private journal entries + monthly summary or saves a new entry (#2325)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.post_interview_journal_service import (
        JournalValidationError,
        list_journal_entries,
        save_journal_entry,
        summarize_monthly_journal,
    )

    if request.method == "GET":
        month = (request.args.get("month") or "").strip() or None
        round_type = (request.args.get("round_type") or "").strip() or None
        outcome = (request.args.get("outcome") or "").strip() or None
        include_ai = str(request.args.get("ai_summary") or "").strip().lower() in ("1", "true", "yes")
        try:
            entries = list_journal_entries(
                owner_id,
                month=month,
                round_type=round_type,
                outcome=outcome,
            )
            summary = summarize_monthly_journal(
                owner_id,
                month=month,
                include_ai_summary=include_ai,
            )
            resp = jsonify({"success": True, "entries": entries, "summary": summary})
            resp.headers["Cache-Control"] = "no-store, private"
            return resp, 200
        except JournalValidationError as jve:
            return jsonify({"success": False, "error": str(jve)}), 400

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    try:
        entry = save_journal_entry(
            student_id=owner_id,
            company_name=payload.get("company_name", ""),
            round_type=payload.get("round_type", ""),
            outcome=payload.get("outcome", "completed"),
            interview_date=payload.get("interview_date"),
            questions_remembered=payload.get("questions_remembered"),
            what_went_well=payload.get("what_went_well", ""),
            what_to_improve=payload.get("what_to_improve", ""),
            themes=payload.get("themes"),
        )
        return jsonify({"success": True, "entry": entry}), 201
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/api/interview-journal/<entry_id>", methods=["GET", "PUT", "PATCH", "DELETE"])
def api_post_interview_journal_detail(entry_id: str):
    """Owner-only read, update, or delete endpoint for a post-interview journal entry (#2325)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.post_interview_journal_service import (
        delete_journal_entry,
        get_journal_entry,
        save_journal_entry,
    )

    try:
        if request.method == "GET":
            entry = get_journal_entry(owner_id, entry_id)
            resp = jsonify({"success": True, "entry": entry})
            resp.headers["Cache-Control"] = "no-store, private"
            return resp, 200

        if request.method == "DELETE":
            delete_journal_entry(owner_id, entry_id)
            return jsonify({"success": True, "deleted": True, "id": entry_id}), 200

        existing = get_journal_entry(owner_id, entry_id)
        payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
        if not isinstance(payload, dict):
            payload = {}

        updated = save_journal_entry(
            student_id=owner_id,
            entry_id=entry_id,
            company_name=payload.get("company_name", existing["company_name"]),
            round_type=payload.get("round_type", existing["round_type"]),
            outcome=payload.get("outcome", existing["outcome"]),
            interview_date=payload.get("interview_date", existing["interview_date"]),
            questions_remembered=payload.get("questions_remembered", existing["questions_remembered"]),
            what_went_well=payload.get("what_went_well", existing["what_went_well"]),
            what_to_improve=payload.get("what_to_improve", existing["what_to_improve"]),
            themes=payload.get("themes", existing["themes"]),
        )
        return jsonify({"success": True, "entry": updated}), 200
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/api/interview-journal/monthly-summary", methods=["GET"])
def api_post_interview_journal_monthly_summary():
    """Returns monthly repeated-theme counts and optional AI summary for the owner (#2325)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.post_interview_journal_service import summarize_monthly_journal

    month = (request.args.get("month") or "").strip() or None
    include_ai = str(request.args.get("ai_summary") or "").strip().lower() in ("1", "true", "yes")
    try:
        summary = summarize_monthly_journal(
            owner_id,
            month=month,
            include_ai_summary=include_ai,
        )
        resp = jsonify({"success": True, "summary": summary})
        resp.headers["Cache-Control"] = "no-store, private"
        return resp, 200
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/api/interview-journal/export", methods=["GET"])
def api_export_post_interview_journal():
    """Exports owner-private journal entries & monthly summary as JSON or Markdown (#2325)."""
    owner_id, err_resp = _resolve_reflection_owner()
    if err_resp is not None:
        return err_resp

    from utils.post_interview_journal_service import (
        export_journal_markdown,
        export_journal_payload,
    )

    fmt = (request.args.get("format") or "json").strip().lower()
    month = (request.args.get("month") or "").strip() or None
    include_ai = str(request.args.get("ai_summary") or "").strip().lower() in ("1", "true", "yes")

    try:
        if fmt in ("md", "markdown"):
            md_text = export_journal_markdown(owner_id, month=month)
            resp = make_response(md_text)
            resp.headers["Content-Type"] = "text/markdown; charset=utf-8"
            resp.headers["Content-Disposition"] = 'attachment; filename="interview-reflection-journal.md"'
            resp.headers["Cache-Control"] = "no-store, private"
            return resp

        payload = export_journal_payload(owner_id, month=month, include_ai_summary=include_ai)
        resp = make_response(json.dumps(payload, indent=2, ensure_ascii=False))
        resp.headers["Content-Type"] = "application/json; charset=utf-8"
        resp.headers["Content-Disposition"] = 'attachment; filename="interview-reflection-journal.json"'
        resp.headers["Cache-Control"] = "no-store, private"
        return resp
    except Exception as exc:
        return _reflection_error_response(exc)


@tracker_bp.route("/outreach-messages", methods=["GET"])
def cold_outreach_messages_view():
    """Render LinkedIn & email cold outreach generator for alumni and recruiters (#1220)."""
    from utils.cold_outreach_service import (
        COLD_OUTREACH_TEMPLATES,
        inspect_profile_completeness_for_outreach,
        list_outreach_drafts,
    )

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or _application_import_student_id()
        or "default_student"
    )
    try:
        profile = get_student_profile(str(student_id))
    except Exception:
        profile = {}
    profile_status = inspect_profile_completeness_for_outreach(profile)

    try:
        saved_drafts = list_outreach_drafts(str(student_id))
    except Exception:
        saved_drafts = []

    return render_template(
        "outreach_messages.html",
        templates=COLD_OUTREACH_TEMPLATES,
        templates_json=json.dumps(COLD_OUTREACH_TEMPLATES),
        profile_status=profile_status,
        saved_drafts=saved_drafts,
        prefill_company=request.args.get("company", "").strip(),
        prefill_role=request.args.get("role", "").strip(),
    )


@tracker_bp.route("/api/outreach-messages/generate", methods=["POST"])
def api_generate_cold_outreach_message():
    """Generate a character-limited, politeness-checked alumni/recruiter outreach message (#1220)."""
    from utils.cold_outreach_service import generate_cold_outreach_message

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or _application_import_student_id()
        or "default_student"
    )
    payload = request.get_json(silent=True) or request.form or {}
    try:
        profile = get_student_profile(str(student_id))
    except Exception:
        profile = {}

    use_ai = bool(payload.get("use_ai", False))
    try:
        result = generate_cold_outreach_message(
            template_key=str(payload.get("template_key") or "connection_request"),
            target_company=str(payload.get("target_company") or payload.get("company") or ""),
            personal_detail=str(payload.get("personal_detail") or ""),
            target_role=str(payload.get("target_role") or payload.get("role") or ""),
            recipient_name=str(payload.get("recipient_name") or ""),
            profile=profile,
            use_ai=use_ai,
        )
        return jsonify({"success": True, **result}), 200
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@tracker_bp.route("/api/outreach-messages/drafts", methods=["GET", "POST"])
def api_outreach_message_drafts():
    """List or save explicit user outreach drafts — never sends messages (#1220)."""
    from utils.cold_outreach_service import list_outreach_drafts, save_outreach_draft

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or _application_import_student_id()
        or "default_student"
    )

    if request.method == "GET":
        drafts = list_outreach_drafts(str(student_id))
        return jsonify({"success": True, "drafts": drafts}), 200

    payload = request.get_json(silent=True) or request.form or {}
    try:
        saved = save_outreach_draft(
            str(student_id),
            template_key=str(payload.get("template_key") or ""),
            target_company=str(payload.get("target_company") or ""),
            personal_detail=str(payload.get("personal_detail") or ""),
            message_body=str(payload.get("message_body") or ""),
            subject=str(payload.get("subject") or ""),
            target_role=str(payload.get("target_role") or ""),
            recipient_name=str(payload.get("recipient_name") or ""),
            draft_id=payload.get("draft_id"),
        )
        return jsonify({"success": True, "draft": saved}), 201
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@tracker_bp.route("/api/outreach-messages/drafts/<draft_id>", methods=["DELETE"])
def api_delete_outreach_message_draft(draft_id: str):
    """Delete an explicit user-saved outreach draft (#1220)."""
    from utils.cold_outreach_service import delete_outreach_draft

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or _application_import_student_id()
        or "default_student"
    )
    deleted = delete_outreach_draft(str(student_id), draft_id)
    if not deleted:
        return jsonify({"success": False, "error": "Draft not found."}), 404
    return jsonify({"success": True, "deleted_id": draft_id}), 200


# ==============================================================================
# HACKATHONS & CONTESTS ACHIEVEMENT TRACKER (#2220)
# ==============================================================================

def _resolve_hackathon_owner():
    """Resolves the signed-in student owner for private hackathon/contest records (#2220)."""
    return _resolve_reflection_owner()


@tracker_bp.route("/hackathons", methods=["GET"])
def hackathons_tracker_view():
    """Renders the Hackathons & Contests Tracker page with bullet suggestions and filters (#2220)."""
    owner_id, err_resp = _resolve_hackathon_owner()
    if err_resp is not None:
        return err_resp

    from utils.hackathon_tracker_service import RESULT_OPTIONS, list_hackathon_entries
    from utils.input_validator import ValidationError

    year_filter = (request.args.get("year") or "").strip()
    result_filter = (request.args.get("result") or "").strip()
    resume_filter = (request.args.get("resume_status") or "").strip()

    try:
        listing = list_hackathon_entries(
            student_id=owner_id,
            year=year_filter or None,
            result=result_filter or None,
            resume_status=resume_filter or None,
        )
    except ValidationError:
        listing = list_hackathon_entries(student_id=owner_id)
        year_filter = ""
        result_filter = ""
        resume_filter = ""

    return render_template(
        "hackathons.html",
        entries=listing["entries"],
        summary=listing["summary"],
        result_options=RESULT_OPTIONS,
        year_filter=year_filter,
        result_filter=result_filter,
        resume_filter=resume_filter,
        student_id=owner_id,
    )


@tracker_bp.route("/api/hackathons", methods=["GET", "POST"])
def api_hackathons_collection():
    """Lists filtered hackathon entries (GET) or adds a new entry with resume bullets (POST) (#2220)."""
    owner_id, err_resp = _resolve_hackathon_owner()
    if err_resp is not None:
        return err_resp

    from utils.hackathon_tracker_service import add_hackathon_entry, list_hackathon_entries
    from utils.input_validator import ValidationError

    if request.method == "GET":
        try:
            listing = list_hackathon_entries(
                student_id=owner_id,
                year=request.args.get("year"),
                result=request.args.get("result"),
                resume_status=request.args.get("resume_status"),
            )
            return jsonify({"success": True, **listing}), 200
        except ValidationError as ve:
            return jsonify(ve.to_dict()), 400

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    try:
        entry = add_hackathon_entry(student_id=owner_id, payload=payload)
        return jsonify({"success": True, "entry": entry}), 201
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400


@tracker_bp.route("/api/guardian-share", methods=["POST"])
def api_create_guardian_share():
    """Creates a tokenized, revocable parent/guardian progress share link."""
    from utils.guardian_progress_service import create_guardian_share_link

    student_id = (
        flask_session.get("user_id")
        or flask_session.get("student_id")
        or (request.get_json(silent=True) or {}).get("student_id")
    )
    if not student_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    payload = request.get_json(silent=True) or {}
    link = create_guardian_share_link(
        student_id=str(student_id),
        guardian_label=payload.get("guardian_label", "Family"),
        weekly_summary_enabled=bool(payload.get("weekly_summary_enabled", False)),
    )
    return jsonify({
        "success": True,
        "share_url": url_for("tracker.guardian_progress_view", token=link["token"], _external=True),
        **link,
    }), 201


@tracker_bp.route("/api/guardian-share/<token>/revoke", methods=["POST"])
def api_revoke_guardian_share(token: str):
    """Revokes an active parent/guardian share link."""
    from utils.guardian_progress_service import revoke_guardian_share_link

    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not student_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    revoked = revoke_guardian_share_link(token=token, student_id=str(student_id))
    return jsonify({"success": revoked}), (200 if revoked else 404)


@tracker_bp.route("/guardian-progress/<token>", methods=["GET"])
def guardian_progress_view(token: str):
    """Read-only, whitelisted parent/guardian progress view."""
    from utils.guardian_progress_service import get_guardian_progress_by_token

    progress = get_guardian_progress_by_token(token)
    if not progress:
        return render_template("guardian_progress.html", progress=None), 404
    return render_template("guardian_progress.html", progress=progress), 200


@tracker_bp.route("/progress", methods=["GET"])
def xp_progress_view():
    """Renders the unified /progress XP, level, and badge progression page."""
    from utils.xp_progression_service import get_student_progression

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    progression = get_student_progression(str(student_id))
    return render_template("progress_xp.html", progression=progression)


@tracker_bp.route("/api/progress/xp", methods=["GET", "POST"])
def api_xp_progression():
    """GET derived XP/level progression or POST an append-only XP event."""
    from utils.xp_progression_service import get_student_progression, record_xp_event

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        domain = (payload.get("domain") or "DSA & Coding").strip()
        event_type = (payload.get("event_type") or "drill_completed").strip()
        xp_amount = int(payload.get("xp_amount") or 10)
        event = record_xp_event(
            student_id=str(student_id),
            domain=domain,
            event_type=event_type,
            xp_amount=xp_amount,
        )
        return jsonify({"success": True, "event": event, "progression": get_student_progression(str(student_id))}), 201

    return jsonify({"success": True, **get_student_progression(str(student_id))}), 200


@tracker_bp.route("/api/tracker/outreach/generate", methods=["POST"])
def api_generate_lifecycle_outreach():
    """Generates a cover letter or thank-you note prefilled with application context."""
    from utils.lifecycle_outreach_service import generate_lifecycle_outreach

    payload = request.get_json(silent=True) or {}
    draft = generate_lifecycle_outreach(
        company_name=payload.get("company_name") or "",
        role_title=payload.get("role_title") or "",
        doc_type=payload.get("doc_type") or "cover_letter",
        tone=payload.get("tone") or "professional",
        job_description=payload.get("job_description") or "",
    )
    return jsonify({"success": True, **draft}), 200


@tracker_bp.route("/api/tracker/outreach/mark-sent", methods=["POST"])
def api_mark_lifecycle_outreach_sent():
    """Records follow-up send-tracking for a cover letter or thank-you note."""
    from utils.lifecycle_outreach_service import mark_outreach_sent

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    payload = request.get_json(silent=True) or {}
    app_id = (payload.get("app_id") or "").strip()
    if not app_id:
        return jsonify({"success": False, "error": "app_id is required."}), 400
    rec = mark_outreach_sent(
        student_id=str(student_id),
        app_id=app_id,
        doc_type=payload.get("doc_type") or "thank_you",
        tone=payload.get("tone") or "professional",
    )
    return jsonify({"success": True, **rec}), 200
@tracker_bp.route("/bgv-readiness", methods=["GET"])
def bgv_readiness_page():
    """Render the Background-Verification (BGV) readiness pack page."""
    from utils.bgv_readiness_service import get_bgv_readiness_pack

    return render_template("bgv_readiness.html", pack=get_bgv_readiness_pack())


@tracker_bp.route("/api/bgv/readiness-pack", methods=["GET"])
def api_bgv_readiness_pack():
    """Return the BGV checklist, gap templates, tier timelines, and reminder schedule."""
    from utils.bgv_readiness_service import get_bgv_readiness_pack

    return jsonify({"success": True, "pack": get_bgv_readiness_pack()}), 200


@tracker_bp.route("/api/hackathons/<entry_id>", methods=["PUT", "PATCH", "DELETE"])
def api_hackathon_item(entry_id: str):
    """Updates (PUT/PATCH) or deletes (DELETE) an owner-scoped hackathon entry (#2220)."""
    owner_id, err_resp = _resolve_hackathon_owner()
    if err_resp is not None:
        return err_resp

    from utils.hackathon_tracker_service import delete_hackathon_entry, update_hackathon_entry
    from utils.input_validator import ValidationError

    if request.method == "DELETE":
        deleted = delete_hackathon_entry(student_id=owner_id, entry_id=entry_id)
        if not deleted:
            return jsonify({"success": False, "error": "Hackathon entry not found."}), 404
        return jsonify({"success": True, "deleted_id": entry_id}), 200

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    try:
        entry = update_hackathon_entry(student_id=owner_id, entry_id=entry_id, payload=payload)
        return jsonify({"success": True, "entry": entry}), 200
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


# ==============================================================================
# INTERVIEW INVITATION REPLY GENERATOR (#2217)
# ==============================================================================

@tracker_bp.route("/interview-reply", methods=["GET"])
def interview_reply_generator_view():
    """Render interview invitation reply generator for accept, reschedule, or decline (#2217)."""
    from utils.interview_reply_service import CONFIRMATION_CHECKLIST, REPLY_TYPE_META

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or _application_import_student_id()
        or "default_student"
    )
    prefill_name = str(
        flask_session.get("user_name")
        or flask_session.get("user", {}).get("name")
        or ""
    ).strip()
    if not prefill_name:
        try:
            profile = get_student_profile(str(student_id))
            prefill_name = str((profile or {}).get("full_name") or "").strip()
        except Exception:
            prefill_name = ""

    prefill_company = (request.args.get("company") or "").strip()
    prefill_role = (request.args.get("role") or "").strip()
    return render_template(
        "interview_reply.html",
        reply_types=REPLY_TYPE_META,
        checklist=CONFIRMATION_CHECKLIST,
        prefill_name=prefill_name,
        prefill_company=prefill_company,
        prefill_role=prefill_role,
    )


@tracker_bp.route("/api/interview-reply/generate", methods=["POST"])
def api_generate_interview_reply():
    """Generate an interview invitation reply (accept, reschedule, decline) with validation (#2217)."""
    from utils.input_validator import ValidationError
    from utils.interview_reply_service import generate_interview_reply

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    student_id = (
        flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or _application_import_student_id()
        or "default_student"
    )
    candidate_name = payload.get("candidate_name") or payload.get("student_name") or ""
    if not str(candidate_name).strip():
        try:
            profile = get_student_profile(str(student_id))
            candidate_name = (profile or {}).get("full_name") or flask_session.get("user_name") or ""
        except Exception:
            candidate_name = flask_session.get("user_name") or ""

    try:
        draft = generate_interview_reply(
            reply_type=payload.get("reply_type", "accept"),
            company=payload.get("company", ""),
            role=payload.get("role", ""),
            date=payload.get("date") or payload.get("invited_date") or "",
            alternative_time=payload.get("alternative_time") or payload.get("alt_time") or "",
            candidate_name=candidate_name,
            recruiter_name=payload.get("recruiter_name", ""),
            reason=payload.get("reason", ""),
            time_zone=payload.get("time_zone", ""),
        )
        return jsonify({"success": True, **draft}), 200
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400
        return jsonify({"success": True, "event": event, "progression": get_student_progression(str(student_id))}), 201

    return jsonify({"success": True, **get_student_progression(str(student_id))}), 200


@tracker_bp.route("/bgv-readiness", methods=["GET"])
def bgv_readiness_page():
    """Render the Background-Verification (BGV) readiness pack page."""
    from utils.bgv_readiness_service import get_bgv_readiness_pack

    return render_template("bgv_readiness.html", pack=get_bgv_readiness_pack())


@tracker_bp.route("/api/bgv/readiness-pack", methods=["GET"])
def api_bgv_readiness_pack():
    """Return the BGV checklist, gap templates, tier timelines, and reminder schedule."""
    from utils.bgv_readiness_service import get_bgv_readiness_pack

    return jsonify({"success": True, **get_student_progression(str(student_id))}), 200


@tracker_bp.route("/api/tracker/outreach/generate", methods=["POST"])
def api_generate_lifecycle_outreach():
    """Generates a cover letter or thank-you note prefilled with application context."""
    from utils.lifecycle_outreach_service import generate_lifecycle_outreach

    payload = request.get_json(silent=True) or {}
    draft = generate_lifecycle_outreach(
        company_name=payload.get("company_name") or "",
        role_title=payload.get("role_title") or "",
        doc_type=payload.get("doc_type") or "cover_letter",
        tone=payload.get("tone") or "professional",
        job_description=payload.get("job_description") or "",
    )
    return jsonify({"success": True, **draft}), 200


@tracker_bp.route("/api/tracker/outreach/mark-sent", methods=["POST"])
def api_mark_lifecycle_outreach_sent():
    """Records follow-up send-tracking for a cover letter or thank-you note."""
    from utils.lifecycle_outreach_service import mark_outreach_sent

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        domain = (payload.get("domain") or "DSA & Coding").strip()
        event_type = (payload.get("event_type") or "drill_completed").strip()
        xp_amount = int(payload.get("xp_amount") or 10)
        event = record_xp_event(
            student_id=str(student_id),
            domain=domain,
            event_type=event_type,
            xp_amount=xp_amount,
        )
        return jsonify({"success": True, "event": event, "progression": get_student_progression(str(student_id))}), 201

    return jsonify({"success": True, **get_student_progression(str(student_id))}), 200
    payload = request.get_json(silent=True) or {}
    app_id = (payload.get("app_id") or "").strip()
    if not app_id:
        return jsonify({"success": False, "error": "app_id is required."}), 400
    rec = mark_outreach_sent(
        student_id=str(student_id),
        app_id=app_id,
        doc_type=payload.get("doc_type") or "thank_you",
        tone=payload.get("tone") or "professional",
    )
    return jsonify({"success": True, **rec}), 200
    return jsonify({"success": True, "pack": get_bgv_readiness_pack()}), 200
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


@tracker_bp.route("/api/hackathons/<entry_id>/toggle-resume", methods=["POST"])
def api_hackathon_toggle_resume(entry_id: str):
    """Marks or toggles whether a hackathon entry has been added to the resume (#2220)."""
    owner_id, err_resp = _resolve_hackathon_owner()
    if err_resp is not None:
        return err_resp

    from utils.hackathon_tracker_service import toggle_hackathon_resume_status
    from utils.input_validator import ValidationError

    payload = request.get_json(silent=True) or {}
    added_val = payload.get("added_to_resume") if isinstance(payload, dict) and "added_to_resume" in payload else None

    try:
        entry = toggle_hackathon_resume_status(
            student_id=owner_id,
            entry_id=entry_id,
            added_to_resume=bool(added_val) if added_val is not None else None,
        )
        return jsonify({"success": True, "entry": entry}), 200
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400


@tracker_bp.route("/api/guardian-share", methods=["POST"])
def api_create_guardian_share():
    """Creates a tokenized, revocable parent/guardian progress share link."""
    from utils.guardian_progress_service import create_guardian_share_link

    student_id = (
        flask_session.get("user_id")
        or flask_session.get("student_id")
        or (request.get_json(silent=True) or {}).get("student_id")
    )
    if not student_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    payload = request.get_json(silent=True) or {}
    link = create_guardian_share_link(
        student_id=str(student_id),
        guardian_label=payload.get("guardian_label", "Family"),
        weekly_summary_enabled=bool(payload.get("weekly_summary_enabled", False)),
    )
    return jsonify({
        "success": True,
        "share_url": url_for("tracker.guardian_progress_view", token=link["token"], _external=True),
        **link,
    }), 201


@tracker_bp.route("/api/guardian-share/<token>/revoke", methods=["POST"])
def api_revoke_guardian_share(token: str):
    """Revokes an active parent/guardian share link."""
    from utils.guardian_progress_service import revoke_guardian_share_link

    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not student_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    revoked = revoke_guardian_share_link(token=token, student_id=str(student_id))
    return jsonify({"success": revoked}), (200 if revoked else 404)


@tracker_bp.route("/guardian-progress/<token>", methods=["GET"])
def guardian_progress_view(token: str):
    """Read-only, whitelisted parent/guardian progress view."""
    from utils.guardian_progress_service import get_guardian_progress_by_token

    progress = get_guardian_progress_by_token(token)
    if not progress:
        return render_template("guardian_progress.html", progress=None), 404
    return render_template("guardian_progress.html", progress=progress), 200


@tracker_bp.route("/progress", methods=["GET"])
def xp_progress_view():
    """Renders the unified /progress XP, level, and badge progression page."""
    from utils.xp_progression_service import get_student_progression

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    progression = get_student_progression(str(student_id))
    return render_template("progress_xp.html", progression=progression)


@tracker_bp.route("/api/progress/xp", methods=["GET", "POST"])
def api_xp_progression():
    """GET derived XP/level progression or POST an append-only XP event."""
    from utils.xp_progression_service import get_student_progression, record_xp_event

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        domain = (payload.get("domain") or "DSA & Coding").strip()
        event_type = (payload.get("event_type") or "drill_completed").strip()
        xp_amount = int(payload.get("xp_amount") or 10)
        event = record_xp_event(
            student_id=str(student_id),
            domain=domain,
            event_type=event_type,
            xp_amount=xp_amount,
        )
        return jsonify({"success": True, "event": event, "progression": get_student_progression(str(student_id))}), 201

    return jsonify({"success": True, **get_student_progression(str(student_id))}), 200


@tracker_bp.route("/api/tracker/outreach/generate", methods=["POST"])
def api_generate_lifecycle_outreach():
    """Generates a cover letter or thank-you note prefilled with application context."""
    from utils.lifecycle_outreach_service import generate_lifecycle_outreach

    payload = request.get_json(silent=True) or {}
    draft = generate_lifecycle_outreach(
        company_name=payload.get("company_name") or "",
        role_title=payload.get("role_title") or "",
        doc_type=payload.get("doc_type") or "cover_letter",
        tone=payload.get("tone") or "professional",
        job_description=payload.get("job_description") or "",
    )
    return jsonify({"success": True, **draft}), 200


@tracker_bp.route("/api/tracker/outreach/mark-sent", methods=["POST"])
def api_mark_lifecycle_outreach_sent():
    """Records follow-up send-tracking for a cover letter or thank-you note."""
    from utils.lifecycle_outreach_service import mark_outreach_sent

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    payload = request.get_json(silent=True) or {}
    app_id = (payload.get("app_id") or "").strip()
    if not app_id:
        return jsonify({"success": False, "error": "app_id is required."}), 400
    rec = mark_outreach_sent(
        student_id=str(student_id),
        app_id=app_id,
        doc_type=payload.get("doc_type") or "thank_you",
        tone=payload.get("tone") or "professional",
    )
    return jsonify({"success": True, **rec}), 200
@tracker_bp.route("/bgv-readiness", methods=["GET"])
def bgv_readiness_page():
    """Render the Background-Verification (BGV) readiness pack page."""
    from utils.bgv_readiness_service import get_bgv_readiness_pack

    return render_template("bgv_readiness.html", pack=get_bgv_readiness_pack())


@tracker_bp.route("/api/bgv/readiness-pack", methods=["GET"])
def api_bgv_readiness_pack():
    """Return the BGV checklist, gap templates, tier timelines, and reminder schedule."""
    from utils.bgv_readiness_service import get_bgv_readiness_pack

    return jsonify({"success": True, "pack": get_bgv_readiness_pack()}), 200
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


@tracker_bp.route("/api/guardian-share", methods=["POST"])
def api_create_guardian_share():
    """Creates a tokenized, revocable parent/guardian progress share link."""
    from utils.guardian_progress_service import create_guardian_share_link

    student_id = (
        flask_session.get("user_id")
        or flask_session.get("student_id")
        or (request.get_json(silent=True) or {}).get("student_id")
    )
    if not student_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    payload = request.get_json(silent=True) or {}
    link = create_guardian_share_link(
        student_id=str(student_id),
        guardian_label=payload.get("guardian_label", "Family"),
        weekly_summary_enabled=bool(payload.get("weekly_summary_enabled", False)),
    )
    return jsonify({
        "success": True,
        "share_url": url_for("tracker.guardian_progress_view", token=link["token"], _external=True),
        **link,
    }), 201


@tracker_bp.route("/api/guardian-share/<token>/revoke", methods=["POST"])
def api_revoke_guardian_share(token: str):
    """Revokes an active parent/guardian share link."""
    from utils.guardian_progress_service import revoke_guardian_share_link

    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not student_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    revoked = revoke_guardian_share_link(token=token, student_id=str(student_id))
    return jsonify({"success": revoked}), (200 if revoked else 404)


@tracker_bp.route("/guardian-progress/<token>", methods=["GET"])
def guardian_progress_view(token: str):
    """Read-only, whitelisted parent/guardian progress view."""
    from utils.guardian_progress_service import get_guardian_progress_by_token

    progress = get_guardian_progress_by_token(token)
    if not progress:
        return render_template("guardian_progress.html", progress=None), 404
    return render_template("guardian_progress.html", progress=progress), 200


@tracker_bp.route("/progress", methods=["GET"])
def xp_progress_view():
    """Renders the unified /progress XP, level, and badge progression page."""
    from utils.xp_progression_service import get_student_progression

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    progression = get_student_progression(str(student_id))
    return render_template("progress_xp.html", progression=progression)


@tracker_bp.route("/api/progress/xp", methods=["GET", "POST"])
def api_xp_progression():
    """GET derived XP/level progression or POST an append-only XP event."""
    from utils.xp_progression_service import get_student_progression, record_xp_event

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        domain = (payload.get("domain") or "DSA & Coding").strip()
        event_type = (payload.get("event_type") or "drill_completed").strip()
        xp_amount = int(payload.get("xp_amount") or 10)
        event = record_xp_event(
            student_id=str(student_id),
            domain=domain,
            event_type=event_type,
            xp_amount=xp_amount,
        )
        return jsonify({"success": True, "event": event, "progression": get_student_progression(str(student_id))}), 201

    return jsonify({"success": True, **get_student_progression(str(student_id))}), 200


@tracker_bp.route("/api/tracker/outreach/generate", methods=["POST"])
def api_generate_lifecycle_outreach():
    """Generates a cover letter or thank-you note prefilled with application context."""
    from utils.lifecycle_outreach_service import generate_lifecycle_outreach

    payload = request.get_json(silent=True) or {}
    draft = generate_lifecycle_outreach(
        company_name=payload.get("company_name") or "",
        role_title=payload.get("role_title") or "",
        doc_type=payload.get("doc_type") or "cover_letter",
        tone=payload.get("tone") or "professional",
        job_description=payload.get("job_description") or "",
    )
    return jsonify({"success": True, **draft}), 200


@tracker_bp.route("/api/tracker/outreach/mark-sent", methods=["POST"])
def api_mark_lifecycle_outreach_sent():
    """Records follow-up send-tracking for a cover letter or thank-you note."""
    from utils.lifecycle_outreach_service import mark_outreach_sent

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    payload = request.get_json(silent=True) or {}
    app_id = (payload.get("app_id") or "").strip()
    if not app_id:
        return jsonify({"success": False, "error": "app_id is required."}), 400
    rec = mark_outreach_sent(
        student_id=str(student_id),
        app_id=app_id,
        doc_type=payload.get("doc_type") or "thank_you",
        tone=payload.get("tone") or "professional",
    )
    return jsonify({"success": True, **rec}), 200
@tracker_bp.route("/bgv-readiness", methods=["GET"])
def bgv_readiness_page():
    """Render the Background-Verification (BGV) readiness pack page."""
    from utils.bgv_readiness_service import get_bgv_readiness_pack

    return render_template("bgv_readiness.html", pack=get_bgv_readiness_pack())


@tracker_bp.route("/api/bgv/readiness-pack", methods=["GET"])
def api_bgv_readiness_pack():
    """Return the BGV checklist, gap templates, tier timelines, and reminder schedule."""
    from utils.bgv_readiness_service import get_bgv_readiness_pack

    return jsonify({"success": True, "pack": get_bgv_readiness_pack()}), 200
