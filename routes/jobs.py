"""
Jobs feature area routes & endpoints (#553).
Handles job recommendations, company explorer, internship feeds, and profile analyzers.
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
from utils.feature_flags import require_feature_flag
from utils.migrations import run_database_migrations, get_migration_status
import config
from utils.email_service import EmailNotificationService
from utils.database import (
    clear_recently_viewed_jobs,
    get_recently_viewed_jobs,
    get_student_top_skill_gaps_for_company,
    record_viewed_job,
    remove_recently_viewed_job,
)
from utils.company_profile_manager import (
    approve_company_suggestion,
    archive_company_profile,
    create_company_profile,
    create_company_suggestion,
    enrich_company_hiring_guide,
    get_company_profile_by_id,
    get_company_suggestion_by_id,
    get_distinct_hiring_tiers,
    get_distinct_industries,
    get_distinct_tech_stacks,
    get_suggestion_stats,
    list_company_profiles,
    list_company_suggestions,
    load_company_assessment_lookup,
    reject_company_suggestion,
    seed_default_company_profiles,
    update_company_profile,
)
from utils.report_generator import generate_company_cheat_sheet_pdf
from .common import (
    _is_student_authorized,
    get_analysis,
    github_analyzer_agent,
    internship_agent,
    linkedin_agent,
)
from utils.interview_faq_service import get_frequently_asked_questions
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

jobs_bp = Blueprint("jobs", __name__)

@jobs_bp.route("/api/company/<company_name>")
def get_company_profile(company_name: str):
    """
    Returns company hiring details from data/companies.json for the preview explorer modal.
    Enriched with source metadata, verification status, freshness indicators,
    and frequently asked interview questions (#694, #2314).
    """
    from utils.response_optimizer import serve_with_conditional_cache

    companies_file = Path(config.BASE_DIR) / "data" / "companies.json"
    prep_file = Path(config.BASE_DIR) / "data" / "company_interview_prep.json"

    def _build_company_profile():
        try:
            faqs = get_frequently_asked_questions(company_name)
            if companies_file.exists():
                from utils.dataset_cache_manager import load_cached_json

                data = load_cached_json(companies_file)
                if company_name in data:
                    raw_details = data[company_name]
                    enriched_details = enrich_company_hiring_guide(company_name, raw_details)
                    enriched_details["frequently_asked_questions"] = faqs
                    return jsonify({
                        "success": True,
                        "company": company_name,
                        "details": enriched_details,
                        "frequently_asked_questions": faqs,
                    })
        except Exception as e:
            logger.error(f"Error fetching company details for {company_name}: {e}")
        return jsonify({"success": False, "error": f"Profile for '{company_name}' not found."}), 404

    return serve_with_conditional_cache(
        request,
        source_paths=[companies_file, prep_file],
        builder_fn=_build_company_profile,
        cache_key=f"api_company:{company_name}",
        is_user_specific=False,
    )


@jobs_bp.route("/api/company/<company_name>/eligibility", methods=["POST", "GET"])
def api_calculate_company_eligibility(company_name: str):
    """
    Calculates candidate eligibility against verified company rules (#603, #844).
    Private to student, supports optional CGPA, backlogs, branch, passing year.
    Defaults to logged in student profile if fields not passed.
    """
    payload = request.get_json(silent=True) or request.form.to_dict() or {}

    # Check session for default student profile if not fully passed
    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    from db.coding_practice import get_student_profile
    profile_rec = get_student_profile(student_id) or {}

    student_profile = {
        "cgpa": payload.get("cgpa") if payload.get("cgpa") is not None else profile_rec.get("cgpa"),
        "backlogs": payload.get("backlogs") if payload.get("backlogs") is not None else profile_rec.get("backlogs", 0),
        "passing_year": payload.get("passing_year") if payload.get("passing_year") is not None else profile_rec.get("grad_year"),
        "branch": payload.get("branch") if payload.get("branch") is not None else (profile_rec.get("department") or ""),
        "department": payload.get("branch") if payload.get("branch") is not None else (profile_rec.get("department") or "")
    }

    from utils.company_eligibility_service import calculate_company_eligibility
    try:
        eligibility_result = calculate_company_eligibility(
            company_name=company_name,
            student_profile=student_profile
        )
        return jsonify({
            "status": "success",
            "success": True,
            "eligibility": eligibility_result
        }), 200
    except Exception as exc:
        logger.error(f"Error calculating eligibility for {company_name}: {exc}")
        return jsonify({"status": "error", "success": False, "error": str(exc)}), 500


@jobs_bp.route("/eligibility-checker", methods=["GET", "POST"])
def eligibility_checker_view():
    """Render academic eligibility checker against data/company_eligibility_criteria.json."""
    from utils.academic_eligibility_checker import evaluate_student_eligibility

    student_academic = {
        "tenth_pct": request.values.get("tenth_pct", "").strip(),
        "twelfth_pct": request.values.get("twelfth_pct", "").strip(),
        "degree_pct": request.values.get("degree_pct", "").strip(),
        "active_backlogs": request.values.get("active_backlogs", "").strip(),
        "branch": request.values.get("branch", "").strip(),
    }
    evaluation = evaluate_student_eligibility(student_academic)
    return render_template(
        "eligibility_checker.html",
        student_academic=student_academic,
        evaluation=evaluation,
    )


@jobs_bp.route("/api/eligibility-checker/evaluate", methods=["POST"])
def api_eligibility_checker_evaluate():
    """Evaluate student academic details against company eligibility criteria JSON."""
    from utils.academic_eligibility_checker import evaluate_student_eligibility

    payload = request.get_json(silent=True) or {}
    student_academic = {
        "tenth_pct": payload.get("tenth_pct"),
        "twelfth_pct": payload.get("twelfth_pct"),
        "degree_pct": payload.get("degree_pct"),
        "active_backlogs": payload.get("active_backlogs"),
        "branch": payload.get("branch"),
    }
    evaluation = evaluate_student_eligibility(student_academic)
    return jsonify({"success": True, "evaluation": evaluation}), 200


@jobs_bp.route("/api/eligibility/what-if/simulate", methods=["POST"])
def api_eligibility_whatif_simulate():
    """Simulate CGPA/backlog/branch changes against saved company eligibility rules."""
    from utils.eligibility_rules_store import EligibilityRuleError, resolve_guest_user_id
    from utils.whatif_eligibility_service import simulate_whatif_eligibility

    payload = request.get_json(silent=True) or {}
    baseline = payload.get("baseline") or {}
    whatif = payload.get("whatif") or {}
    user_id = flask_session.get("user_id") or resolve_guest_user_id(flask_session)

    try:
        simulation = simulate_whatif_eligibility(
            user_id=user_id,
            baseline_profile=baseline,
            whatif_profile=whatif,
        )
        return jsonify({"success": True, "simulation": simulation}), 200
    except EligibilityRuleError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@jobs_bp.route("/api/eligibility/what-if/scenarios", methods=["GET", "POST"])
def api_eligibility_whatif_scenarios():
    """List or save what-if eligibility scenarios for the current user."""
    from utils.eligibility_rules_store import EligibilityRuleError, resolve_guest_user_id
    from utils.whatif_eligibility_service import (
        list_whatif_scenarios,
        save_whatif_scenario,
        simulate_whatif_eligibility,
    )

    user_id = flask_session.get("user_id") or resolve_guest_user_id(flask_session)

    if request.method == "GET":
        scenarios = list_whatif_scenarios(user_id=user_id)
        return jsonify({"success": True, "scenarios": scenarios}), 200

    payload = request.get_json(silent=True) or {}
    baseline = payload.get("baseline") or {}
    whatif = payload.get("whatif") or {}
    name = payload.get("name", "")
    try:
        sim = simulate_whatif_eligibility(
            user_id=user_id,
            baseline_profile=baseline,
            whatif_profile=whatif,
        )
        scenario = save_whatif_scenario(
            user_id=user_id,
            name=name,
            baseline_profile=baseline,
            whatif_profile=whatif,
            headline=sim["delta"]["headline"],
            unlocked_count=sim["delta"]["unlocked_count"],
        )
        return jsonify({"success": True, "scenario": scenario}), 201
    except EligibilityRuleError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@jobs_bp.route("/api/eligibility/what-if/scenarios/<int:scenario_id>", methods=["DELETE"])
def api_eligibility_whatif_scenario_delete(scenario_id: int):
    """Delete a saved what-if eligibility scenario."""
    from utils.eligibility_rules_store import resolve_guest_user_id
    from utils.whatif_eligibility_service import delete_whatif_scenario

    user_id = flask_session.get("user_id") or resolve_guest_user_id(flask_session)
    deleted = delete_whatif_scenario(user_id=user_id, scenario_id=scenario_id)
    if not deleted:
        return jsonify({"success": False, "message": "Scenario not found."}), 404
    return jsonify({"success": True}), 200
@jobs_bp.route("/offer-decoder", methods=["GET"])
def offer_decoder_page():
    """Render the offer-letter authenticity checker and clause decoder."""
    return render_template("offer_decoder.html")


@jobs_bp.route("/api/offer-decoder/analyze", methods=["POST"])
def api_offer_decoder_analyze():
    """Analyze offer letter text for clauses, risks, and scam indicators."""
    from utils.offer_letter_decoder import analyze_offer_letter

    payload = request.get_json(silent=True) or {}
    analysis = analyze_offer_letter(
        offer_text=payload.get("offer_text", ""),
        sender_email=payload.get("sender_email", ""),
        company_domain=payload.get("company_domain", ""),
    )
    return jsonify({"success": True, "analysis": analysis}), 200


@jobs_bp.route("/salary-decoder", methods=["GET"])
def salary_decoder_page():
    """Render the India-specific salary breakup decoder and offer comparison tool."""
    return render_template("salary_decoder.html")


@jobs_bp.route("/api/salary-decoder/decode", methods=["POST"])
def api_salary_decoder_decode():
    """Decode a single CTC offer into component-by-component breakdown and HR questions."""
    from utils.salary_breakup_decoder import decode_salary_breakup

    payload = request.get_json(silent=True) or {}
    decoded = decode_salary_breakup(payload)
    return jsonify({"success": True, "decoded": decoded}), 200


@jobs_bp.route("/api/salary-decoder/compare", methods=["POST"])
def api_salary_decoder_compare():
    """Compare multiple CTC offers side by side."""
    from utils.salary_breakup_decoder import compare_salary_offers

    payload = request.get_json(silent=True) or {}
    offers = payload.get("offers") or []
    comparison = compare_salary_offers(offers)
    return jsonify({"success": True, "comparison": comparison}), 200
@jobs_bp.route("/first-90-days", methods=["GET"])
def first_90_days_page():
    """Render the First 90 Days new-joiner planner."""
    from utils.first_90_days_service import get_first_90_days_data

    student_id = str(flask_session.get("user_id") or flask_session.get("student_id") or "default_student")
    return render_template("first_90_days.html", data=get_first_90_days_data(student_id))


@jobs_bp.route("/api/first-90-days/journal", methods=["GET", "POST"])
def api_first_90_days_journal():
    """GET or POST weekly reflection entries for the First 90 Days journal."""
    from utils.first_90_days_service import list_reflection_entries, save_reflection_entry

    student_id = str(flask_session.get("user_id") or flask_session.get("student_id") or "default_student")
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        reflection = (payload.get("reflection") or "").strip()
        if not reflection:
            return jsonify({"success": False, "message": "Reflection text is required."}), 400
        save_reflection_entry(
            student_id=student_id,
            week_number=int(payload.get("week_number") or 1),
            prompt=payload.get("prompt") or "Weekly reflection",
            reflection=reflection,
        )
        return jsonify({"success": True, "journal": list_reflection_entries(student_id)}), 201

    return jsonify({"success": True, "journal": list_reflection_entries(student_id)}), 200


@jobs_bp.route("/exit-tracker", methods=["GET"])
def exit_tracker_page():
    """Render the notice-period and relieving-letter tracker."""
    from utils.exit_relieving_tracker import get_exit_tracker_data

    company_type = request.args.get("company_type", "MNC / Enterprise IT")
    last_working_day = request.args.get("last_working_day", "")
    return render_template(
        "exit_tracker.html",
        data=get_exit_tracker_data(company_type=company_type, last_working_day=last_working_day),
    )


@jobs_bp.route("/api/exit-tracker", methods=["GET"])
def api_exit_tracker():
    """Return exit-document checklist, reminders, carryover docs, and letter templates."""
    from utils.exit_relieving_tracker import get_exit_tracker_data

    company_type = request.args.get("company_type", "MNC / Enterprise IT")
    last_working_day = request.args.get("last_working_day", "")
    return jsonify(
        {
            "success": True,
            "data": get_exit_tracker_data(company_type=company_type, last_working_day=last_working_day),
        }
    ), 200


@jobs_bp.route("/api/company/<company_name>/process-timeline", methods=["GET"])
def api_get_company_process_timeline(company_name: str):
    """Returns typical stages, average durations, and official/community split (#624)."""
    from utils.company_timeline_service import get_company_process_timeline
    timeline = get_company_process_timeline(company_name)
    return jsonify({"status": "success", "timeline": timeline}), 200


@jobs_bp.route("/company/<company_name>/cheat-sheet", methods=["GET"])
def download_company_cheat_sheet(company_name: str):
    """
    Produces and downloads a concise, single-page printable interview revision cheat sheet PDF (#433).
    Includes company overview, typical rounds, key topics, top skills to revise,
    and the student's top 3 identified skill gaps for that company (skipped gracefully if no analysis).
    """
    try:
        clean_company = (company_name or "").strip()
        companies_file = Path(config.BASE_DIR) / "data" / "companies.json"
        company_data = None

        if companies_file.exists():
            from utils.dataset_cache_manager import load_cached_json

            all_companies = load_cached_json(companies_file)
            # Exact match first, then case-insensitive lookup
            if clean_company in all_companies:
                company_data = all_companies[clean_company]
            else:
                for c_key, c_val in all_companies.items():
                    if c_key.lower() == clean_company.lower():
                        company_data = c_val
                        clean_company = c_key
                        break

        if not company_data:
            flash(f"Company profile for '{company_name}' was not found.", "error")
            return redirect(url_for("companies_search_view"))

        # Identify student and fetch top skill gaps for this company (if any)
        raw_student_arg = request.args.get("student_id")
        if raw_student_arg is not None and str(raw_student_arg).strip():
            from utils.safe_temp_upload import UnsafeUploadPathError, validate_safe_identifier
            try:
                validate_safe_identifier(raw_student_arg, "student_id")
            except UnsafeUploadPathError as path_err:
                return jsonify({"success": False, "error": str(path_err)}), 400
        student_id = raw_student_arg or flask_session.get("user_id")
        skill_gaps = []
        if student_id:
            try:
                skill_gaps = get_student_top_skill_gaps_for_company(student_id, clean_company, limit=3)
            except Exception as gap_err:
                logger.warning("Could not fetch skill gaps for student %s: %s", student_id, gap_err)
                skill_gaps = []

        # Create output file in reports directory with containment verification (#3406)
        from utils.safe_temp_upload import resolve_safe_path_in_directory, safe_send_file_in_directory

        safe_company_slug = "".join(c if c.isalnum() else "_" for c in clean_company) or "Company"
        student_slug = "".join(c if c.isalnum() else "_" for c in (student_id or "general")) or "general"
        pdf_filename = f"Cheat_Sheet_{safe_company_slug}_{student_slug}.pdf"
        os.makedirs(config.REPORT_FOLDER, exist_ok=True)
        pdf_path = resolve_safe_path_in_directory(config.REPORT_FOLDER, pdf_filename)

        generate_company_cheat_sheet_pdf(
            company_name=clean_company,
            company_data=company_data,
            output_path=pdf_path,
            skill_gaps=skill_gaps,
        )

        return safe_send_file_in_directory(
            config.REPORT_FOLDER,
            pdf_filename,
            as_attachment=True,
            download_name=f"{safe_company_slug}_Interview_Cheat_Sheet.pdf",
            mimetype="application/pdf",
        )
    except Exception as e:
        logger.error(f"Failed to generate company cheat sheet for {company_name}: {e}")
        flash(f"Error compiling cheat sheet PDF: {e}", "error")
        return redirect(url_for("companies_search_view"))


# ==============================================================================
# Career Preferences & Recommendations Routes (#task-career-preferences)
# ==============================================================================

@jobs_bp.route("/career-preferences", methods=["GET", "POST"])
def career_preferences_view():
    """
    Candidate Career Preferences management view & recommendations hub.
    Allows students to set their target roles, dream companies, locations, work modes,
    and salary expectations, returning tailored placement recommendations.
    """
    from utils.career_preferences_service import (
        get_career_preferences,
        save_career_preferences,
        get_available_preference_options,
        get_career_recommendations,
    )

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"

    if request.method == "POST":
        target_roles = request.form.getlist("target_roles")
        custom_roles = (request.form.get("custom_target_roles") or "").strip()
        if custom_roles:
            target_roles.extend([r.strip() for r in custom_roles.split(",") if r.strip()])

        target_companies = request.form.getlist("target_companies")
        custom_companies = (request.form.get("custom_target_companies") or "").strip()
        if custom_companies:
            target_companies.extend([c.strip() for c in custom_companies.split(",") if c.strip()])

        preferred_locations = request.form.getlist("preferred_locations")
        preferred_work_modes = request.form.getlist("preferred_work_modes")
        preferred_role_types = request.form.getlist("preferred_role_types")
        primary_skills = [s.strip() for s in (request.form.get("primary_skills") or "").split(",") if s.strip()]
        expected_salary_min = float(request.form.get("expected_salary_min") or 0.0)

        payload = {
            "target_roles": target_roles,
            "target_companies": target_companies,
            "preferred_locations": preferred_locations,
            "preferred_work_modes": preferred_work_modes,
            "preferred_role_types": preferred_role_types,
            "primary_skills": primary_skills,
            "expected_salary_min": expected_salary_min,
            "notes": (request.form.get("notes") or "").strip()
        }

        try:
            save_career_preferences(student_id=student_id, payload=payload)
            flash("Career preferences updated successfully! Recommendations have been refreshed.", "success")
        except Exception as e:
            logger.error(f"Error saving career preferences: {e}")
            flash(f"Error updating career preferences: {e}", "error")

        return redirect(url_for("jobs.career_preferences_view"))

    prefs = get_career_preferences(student_id)
    from utils.session_profile_defaults import get_session_defaults
    session_defaults = get_session_defaults(flask_session)
    if isinstance(prefs, dict):
        if not prefs.get("target_roles") and session_defaults.get("target_roles"):
            prefs["target_roles"] = list(session_defaults["target_roles"])
        if not prefs.get("preferred_locations") and session_defaults.get("preferred_locations"):
            prefs["preferred_locations"] = list(session_defaults["preferred_locations"])
        if not prefs.get("branch") and session_defaults.get("branch"):
            prefs["branch"] = session_defaults["branch"]
        if not prefs.get("graduation_year") and session_defaults.get("graduation_year"):
            prefs["graduation_year"] = session_defaults["graduation_year"]
    options = get_available_preference_options()
    recommendations = get_career_recommendations(student_id, preferences=prefs)

    return render_template(
        "career_preferences.html",
        preferences=prefs,
        options=options,
        recommendations=recommendations,
        student_id=student_id
    )


@jobs_bp.route("/api/career-preferences", methods=["GET", "POST", "PUT"])
def api_career_preferences():
    """
    REST API for reading and updating candidate career preferences.
    GET: Returns current preferences and available taxonomy options.
    POST/PUT: Saves preferences and returns updated preferences + recommendations.
    """
    from utils.career_preferences_service import (
        get_career_preferences,
        save_career_preferences,
        get_available_preference_options,
        get_career_recommendations,
    )

    student_id = (
        request.args.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )

    if request.method == "GET":
        prefs = get_career_preferences(student_id)
        options = get_available_preference_options()
        return jsonify({
            "status": "success",
            "preferences": prefs,
            "options": options
        }), 200

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    try:
        updated = save_career_preferences(student_id=student_id, payload=payload)
        recs = get_career_recommendations(student_id, preferences=updated)
        return jsonify({
            "status": "success",
            "message": "Career preferences saved successfully.",
            "preferences": updated,
            "recommendations": recs
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as exc:
        logger.error(f"Error updating career preferences: {exc}")
        return jsonify({"status": "error", "message": str(exc)}), 500


@jobs_bp.route("/api/career-preferences/recommendations", methods=["GET", "POST"])
def api_career_recommendations():
    """
    REST API returning tailored placement and job recommendations based on candidate career selections.
    """
    from utils.career_preferences_service import (
        get_career_preferences,
        get_career_recommendations,
    )

    student_id = (
        request.args.get("student_id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )

    payload = request.get_json(silent=True) if request.method == "POST" else None
    limit = int(request.args.get("limit", 12))

    try:
        recs = get_career_recommendations(student_id=student_id, preferences=payload, limit=limit)
        return jsonify(recs), 200
    except Exception as exc:
        logger.error(f"Error computing career recommendations: {exc}")
        return jsonify({"status": "error", "message": str(exc)}), 500


@jobs_bp.route("/api/jobs/recommendations/<analysis_id>", methods=["GET"])
def api_job_recommendations(analysis_id: str):
    """
    Retrieves and returns tailored campus recruitment drive recommendations for a candidate,
    scored against verified technical skill overlap, ATS readiness, and hiring requirements.
    Supports query parameters: location, role_type, min_match, search, and force_refresh.
    """
    try:
        analysis_record = get_analysis(analysis_id)
        if (
            not analysis_record
            or not _is_student_authorized(analysis_record)
        ):
            return jsonify({
                "success": False,
                "error": f"Candidate analysis record '{analysis_id}' not found."
            }), 404

        location = request.args.get("location", "all").strip()
        role_type = request.args.get("role_type", "all").strip()
        experience_level = request.args.get("experience_level", "all").strip()
        search_query = request.args.get("search", "").strip()
        force_refresh = request.args.get("force_refresh", "false").lower() in ("true", "1")

        try:
            raw_min = request.args.get("min_match", "0").strip()
            min_match = int(raw_min) if raw_min else 0
        except (ValueError, TypeError):
            min_match = 0

        try:
            raw_limit = request.args.get("limit", "").strip()
            limit = int(raw_limit) if raw_limit else None
        except (ValueError, TypeError):
            limit = None

        matcher_agent = JobRecommendationAgent()
        active_jobs = matcher_agent.data_source.get_jobs()

        recommendations = matcher_agent.recommend_jobs(
            analysis_record=analysis_record,
            jobs=active_jobs,
            location=location,
            role_type=role_type,
            experience_level=experience_level,
            min_match=min_match,
            search_query=search_query
        )

        suggestions_to_broaden = []
        if len(recommendations) == 0:
            suggestions_to_broaden = matcher_agent.get_broaden_suggestions(
                total_available=len(active_jobs),
                filtered_count=len(recommendations),
                location=location,
                role_type=role_type,
                experience_level=experience_level,
                search_query=search_query
            )

        if limit and limit > 0:
            recommendations = recommendations[:limit]

        return jsonify({
            "success": True,
            "analysis_id": analysis_id,
            "company_target": analysis_record.get("company_name", "General"),
            "total_available": len(active_jobs),
            "total_matched": len(recommendations),
            "filters_applied": {
                "location": location,
                "role_type": role_type,
                "experience_level": experience_level,
                "min_match": min_match,
                "search": search_query
            },
            "suggestions_to_broaden": suggestions_to_broaden,
            "jobs": recommendations
        }), 200

    except Exception as e:
        logger.error(f"Error computing job recommendations for {analysis_id}: {str(e)}")
        return jsonify({
            "success": False,
            "error": f"Failed to compute job recommendations: {str(e)}"
        }), 500


@jobs_bp.route("/github-analyzer", methods=["GET", "POST"])
@require_feature_flag("github_analyzer")
def github_analyzer_view():
    """
    Evaluates public candidate developer profiles from GitHub (#141).
    Fetches repositories, star counts, top programming languages, and portfolio recommendations.
    """
    if request.method == "GET":
        username_query = request.args.get("username", "").strip()
        analysis = None
        if username_query:
            analysis = github_analyzer_agent.analyze_profile(username_query)
        return render_template("github_analyzer.html", analysis=analysis, query_username=username_query)

    # POST Submission
    target_username = request.form.get("github_username", "").strip()
    if request.is_json:
        payload = request.get_json(silent=True) or {}
        target_username = payload.get("github_username", "").strip()

    analysis = github_analyzer_agent.analyze_profile(target_username)

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(analysis), (200 if analysis.get("success") else 400)

    return render_template("github_analyzer.html", analysis=analysis, query_username=target_username)


@jobs_bp.route("/internships", methods=["GET", "POST"])
@require_feature_flag("internships")
def internships_view():
    """
    Interactive student internship recommendation engine (#142, #356).
    Matches candidate skills with real internship listings, computes skill alignments,
    and supports multi-dimensional search filtering (location, work mode, stipend, duration, technology, deadline).
    """
    skills_raw = request.args.get("skills") or request.form.get("skills", "")
    role_filter = request.args.get("role") or request.form.get("role", "All")
    location_filter = request.args.get("location") or request.form.get("location", "All")
    search_query = request.args.get("search") or request.form.get("search", "")
    work_mode_filter = request.args.get("work_mode") or request.form.get("work_mode", "All")
    stipend_filter = request.args.get("stipend") or request.form.get("stipend", "All")
    duration_filter = request.args.get("duration") or request.form.get("duration", "All")
    technology_filter = request.args.get("technology") or request.form.get("technology", "All")
    deadline_filter = request.args.get("deadline") or request.form.get("deadline", "All")

    inc_unspec_param = request.args.get("include_unspecified", "") or request.form.get("include_unspecified", "")
    include_unspecified = False if inc_unspec_param.lower() in ("false", "0", "no") else True

    student_id = (
        request.args.get("student_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )

    candidate_skills = [s.strip() for s in skills_raw.split(",") if s.strip()] if skills_raw else [
        "Python", "SQL", "Git", "Data Structures", "Java"
    ]

    recommendations_data = internship_agent.get_recommendations(
        candidate_skills=candidate_skills,
        preferred_role=None if role_filter == "All" else role_filter,
        location=None if location_filter == "All" else location_filter,
        search_query=search_query,
        work_mode=None if work_mode_filter == "All" else work_mode_filter,
        stipend_type=None if stipend_filter == "All" else stipend_filter,
        duration=None if duration_filter == "All" else duration_filter,
        technology=None if technology_filter == "All" else technology_filter,
        deadline_status=None if deadline_filter == "All" else deadline_filter,
        include_unspecified=include_unspecified
    )

    recently_viewed = get_recently_viewed_jobs(student_id=student_id, limit=6)

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        res_data = dict(recommendations_data)
        res_data["recently_viewed"] = recently_viewed
        return jsonify(res_data), 200

    return render_template(
        "internships.html",
        data=recommendations_data,
        recently_viewed=recently_viewed,
        student_id=student_id,
        skills_str=",".join(candidate_skills),
        current_role=role_filter,
        current_location=location_filter,
        current_work_mode=work_mode_filter,
        current_stipend=stipend_filter,
        current_duration=duration_filter,
        current_technology=technology_filter,
        current_deadline=deadline_filter,
        include_unspecified=include_unspecified,
        search_query=search_query
    )


@jobs_bp.route("/linkedin-analyzer", methods=["GET", "POST"])
@require_feature_flag("linkedin_analyzer")
def linkedin_analyzer():
    """
    LinkedIn Profile Analyzer View and API endpoint (#146).
    Reviews headline, summary/about, experience, and skills to provide ATS-style
    profile strength evaluation, missing keywords, and AI-powered headline rewrites.
    """
    analysis_result = None
    target_role = "Software Engineer"
    headline = ""
    about = ""
    experience = ""
    skills = ""

    if request.method == "POST":
        target_role = request.form.get("target_role", "Software Engineer").strip()
        headline = request.form.get("headline", "").strip()
        about = request.form.get("about", "").strip()
        experience = request.form.get("experience", "").strip()
        skills = request.form.get("skills", "").strip()

        if not headline and not about and not experience and not skills:
            flash("Please enter at least one profile section (Headline, About, Experience, or Skills).", "error")
        else:
            analysis_result = linkedin_agent.analyze_profile(
                headline=headline,
                about=about,
                experience=experience,
                skills=skills,
                target_role=target_role
            )

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        if not analysis_result:
            json_data = request.get_json(silent=True) or {}
            target_role = json_data.get("target_role", "Software Engineer")
            headline = json_data.get("headline", "")
            about = json_data.get("about", "")
            experience = json_data.get("experience", "")
            skills = json_data.get("skills", "")
            analysis_result = linkedin_agent.analyze_profile(
                headline=headline,
                about=about,
                experience=experience,
                skills=skills,
                target_role=target_role
            )
        return jsonify({
            "success": True,
            "analysis": analysis_result
        }), 200

    return render_template(
        "linkedin_analyzer.html",
        result=analysis_result,
        target_role=target_role,
        headline=headline,
        about=about,
        experience=experience,
        skills=skills
    )


@jobs_bp.route("/api/jobs/viewed", methods=["GET", "POST", "DELETE"])
def api_recently_viewed_jobs():
    """
    REST API endpoints to manage recently viewed jobs for candidates (#201).
    Supports GET (fetch history), POST (track a job view), and DELETE (remove or clear history).
    """
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
        or "default_student"
    )

    if request.method == "GET":
        limit = request.args.get("limit", 10)
        try:
            limit_val = int(limit)
        except (ValueError, TypeError):
            limit_val = 10
        viewed_jobs = get_recently_viewed_jobs(student_id=student_id, limit=limit_val)
        return jsonify({
            "status": "success",
            "student_id": student_id,
            "total": len(viewed_jobs),
            "jobs": viewed_jobs
        }), 200

    if request.method == "POST":
        payload = request.get_json(silent=True) or request.form
        job_id = str(payload.get("job_id", "")).strip()
        company_name = str(payload.get("company_name", "")).strip()
        role_title = str(payload.get("role_title", "")).strip()
        location = str(payload.get("location", "Remote")).strip()
        salary_range = payload.get("salary_range")
        apply_url = payload.get("apply_url")

        if not job_id or not company_name or not role_title:
            return jsonify({
                "status": "error",
                "message": "job_id, company_name, and role_title are required fields."
            }), 400

        record = record_viewed_job(
            student_id=student_id,
            job_id=job_id,
            company_name=company_name,
            role_title=role_title,
            location=location,
            salary_range=salary_range,
            apply_url=apply_url
        )
        return jsonify({
            "status": "success",
            "message": f"Recorded view for job '{role_title}' at '{company_name}'.",
            "viewed_job": record
        }), 201

    if request.method == "DELETE":
        payload = request.get_json(silent=True) or request.args
        job_id = payload.get("job_id")
        if job_id:
            removed = remove_recently_viewed_job(student_id=student_id, job_id=job_id)
            return jsonify({
                "status": "success" if removed else "not_found",
                "message": f"Removed job '{job_id}' from recently viewed list." if removed else "Job not found in history."
            }), (200 if removed else 404)
        else:
            cleared_count = clear_recently_viewed_jobs(student_id=student_id)
            return jsonify({
                "status": "success",
                "message": f"Cleared {cleared_count} recently viewed jobs.",
                "cleared_count": cleared_count
            }), 200


@jobs_bp.route("/companies", methods=["GET"])
def companies_search_view():
    """
    Company Search and Filter Explorer Page (#354, #2314).
    Enables candidates to discover and filter campus hiring companies by
    company name, industry, hiring tier, tech stack, and recruitment workflow.
    Static unauthenticated views emit ETag/Last-Modified and return 304 without rendering;
    personalized authenticated views strictly enforce private no-store caching.
    """
    from utils.response_optimizer import serve_with_conditional_cache

    search_query = (request.args.get("search") or "").strip()
    tier_filter = (request.args.get("tier") or "All").strip()
    industry_filter = (request.args.get("industry") or "All").strip()
    tech_filter = (request.args.get("tech") or "All").strip()
    process_query = (request.args.get("process") or "").strip()
    eligible_only = request.args.get("eligible_only", "").lower() in ("true", "1", "yes")
    wants_json = bool(
        request.is_json
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.args.get("format") == "json"
    )
    active_user_id = flask_session.get("user_id") or flask_session.get("student_id")
    is_user_specific = bool(active_user_id or eligible_only)

    def _build_companies_response():
        seed_default_company_profiles()

        companies = list_company_profiles(
            search_query=search_query or None,
            tier_filter=tier_filter if tier_filter.lower() != "all" else None,
            industry_filter=industry_filter if industry_filter.lower() != "all" else None,
            tech_filter=tech_filter if tech_filter.lower() != "all" else None,
            process_query=process_query or None,
            active_only=True
        )

        available_tiers = get_distinct_hiring_tiers()
        available_industries = get_distinct_industries()
        available_techs = get_distinct_tech_stacks()

        student_id = active_user_id or "default_student"
        from db.coding_practice import get_student_profile
        profile_rec = get_student_profile(student_id) or {}
        student_profile = {
            "cgpa": profile_rec.get("cgpa"),
            "backlogs": profile_rec.get("backlogs", 0),
            "branch": profile_rec.get("department") or "",
            "department": profile_rec.get("department") or "",
            "passing_year": profile_rec.get("grad_year")
        }

        from utils.company_eligibility_service import calculate_company_eligibility
        from utils.company_watchlist_service import CompanyWatchlistService

        watchlist_svc = CompanyWatchlistService()
        followed_ids = set(watchlist_svc.get_followed_company_ids(student_id))

        assessment_lookup = load_company_assessment_lookup()
        enriched_companies = []
        for c in companies:
            c_copy = dict(c)
            comp_name = c.get("company_name", "")
            if comp_name.strip().lower() in assessment_lookup:
                c_copy["assessment"] = assessment_lookup[comp_name.strip().lower()]
            c_copy["is_followed"] = c.get("id") in followed_ids or comp_name in followed_ids
            c_copy["enriched"] = enrich_company_hiring_guide(comp_name, c_copy)
            c_copy["frequently_asked_questions"] = get_frequently_asked_questions(comp_name)

            eligibility_eval = calculate_company_eligibility(comp_name, student_profile)
            c_copy["eligibility"] = eligibility_eval

            if eligible_only and not eligibility_eval.get("eligible"):
                continue

            enriched_companies.append(c_copy)

        if wants_json:
            return jsonify({
                "status": "success",
                "total_count": len(companies),
                "companies": companies,
                "filters": {
                    "search": search_query,
                    "tier": tier_filter,
                    "industry": industry_filter,
                    "tech": tech_filter,
                    "process": process_query
                }
            }), 200

        return render_template(
            "companies.html",
            companies=enriched_companies,
            total_count=len(enriched_companies),
            search_query=search_query,
            tier_filter=tier_filter,
            industry_filter=industry_filter,
            tech_filter=tech_filter,
            process_query=process_query,
            eligible_only=eligible_only,
            student_profile=student_profile,
            available_tiers=available_tiers,
            available_industries=available_industries,
            available_techs=available_techs,
        )

    base_dir = Path(config.BASE_DIR)
    source_paths = [
        base_dir / "data" / "companies.json",
        base_dir / "data" / "company_interview_prep.json",
        base_dir / "templates" / "companies.html",
        Path(getattr(config, "DATABASE_PATH", "")),
    ]
    cache_key = (
        f"companies:{search_query}:{tier_filter}:{industry_filter}:"
        f"{tech_filter}:{process_query}:json={wants_json}"
    )
    return serve_with_conditional_cache(
        request,
        source_paths=source_paths,
        builder_fn=_build_companies_response,
        cache_key=cache_key,
        is_user_specific=is_user_specific,
    )


@jobs_bp.route("/api/companies", methods=["GET", "POST"])
def company_profiles_collection_endpoint():
    """
    GET: Lists enterprise company recruitment profiles with filtering by search and hiring tier.
    POST: Creates a new company profile (requires admin privileges or secret key).
    """
    if request.method == "GET":
        search_query = request.args.get("search")
        tier_filter = request.args.get("tier")
        industry_filter = request.args.get("industry")
        tech_filter = request.args.get("tech")
        process_query = request.args.get("process")
        include_inactive = request.args.get("include_inactive", "false").lower() == "true"

        # Auto-seed default directory if completely empty
        seed_default_company_profiles()

        profiles = list_company_profiles(
            search_query=search_query,
            tier_filter=tier_filter,
            industry_filter=industry_filter,
            tech_filter=tech_filter,
            process_query=process_query,
            active_only=not include_inactive
        )
        return jsonify({
            "status": "success",
            "total_count": len(profiles),
            "companies": profiles
        }), 200

    if request.method == "POST":
        admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
        user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
        if admin_key != config.ADMIN_SECRET_KEY and user_role != "admin":
            return jsonify({
                "status": "error",
                "message": "Unauthorized. Administrative privilege required to create company profiles."
            }), 403

        payload = request.get_json(silent=True) or request.form.to_dict()
        comp_name = payload.get("company_name")
        if not comp_name or not str(comp_name).strip():
            return jsonify({"status": "error", "message": "company_name is required."}), 400

        try:
            author_id = (
                payload.get("author_id")
                or flask_session.get("user_id")
                or flask_session.get("username")
                or "admin"
            )
            reason = payload.get("reason") or payload.get("change_reason")
            require_review = payload.get("require_review")
            if isinstance(require_review, str):
                require_review = require_review.strip().lower() in ("1", "true", "yes", "on")

            profile = create_company_profile(
                company_name=comp_name,
                industry=payload.get("industry", "Technology"),
                website_url=payload.get("website_url"),
                careers_url=payload.get("careers_url"),
                logo_url=payload.get("logo_url"),
                overview=payload.get("overview"),
                hiring_tier=payload.get("hiring_tier", "Tier 1"),
                hiring_workflow=payload.get("hiring_workflow", []),
                primary_tech_stack=payload.get("primary_tech_stack", []),
                typical_ctc_range=payload.get("typical_ctc_range"),
                headquarters=payload.get("headquarters"),
                author_id=author_id,
                reason=reason,
                require_review=require_review,
            )
            status_code = 202 if profile.get("pending_review") else 201
            msg = (
                f"Submitted company profile '{comp_name}' for second-admin approval."
                if profile.get("pending_review")
                else f"Created company profile for '{comp_name}'."
            )
            return jsonify({
                "status": "success",
                "message": msg,
                "pending_review": bool(profile.get("pending_review")),
                "company": profile,
                "version": profile.get("version"),
            }), status_code
        except ValueError as ve:
            return jsonify({"status": "error", "message": str(ve)}), 400
        except Exception as e:
            return jsonify({"status": "error", "message": f"Failed to create profile: {str(e)}"}), 500


@jobs_bp.route("/api/companies/<profile_id>", methods=["GET", "PUT", "PATCH", "DELETE"])
def company_profile_detail_endpoint(profile_id: str):
    """
    GET: Fetches a single company profile by its unique ID.
    PUT/PATCH: Updates company profile fields (admin only).
    DELETE: Archives / soft-deletes the company profile (admin only).
    """
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    is_admin = (admin_key == config.ADMIN_SECRET_KEY or user_role == "admin")

    profile = get_company_profile_by_id(profile_id, include_unapproved=is_admin)
    if not profile:
        return jsonify({"status": "error", "message": f"Company profile '{profile_id}' not found."}), 404

    if request.method == "GET":
        return jsonify({
            "status": "success",
            "company": profile
        }), 200

    if not is_admin:
        return jsonify({
            "status": "error",
            "message": "Unauthorized. Administrative privilege required to modify company profiles."
        }), 403

    if request.method in ("PUT", "PATCH"):
        updates = request.get_json(silent=True) or request.form.to_dict()
        try:
            author_id = (
                updates.get("author_id")
                or flask_session.get("user_id")
                or flask_session.get("username")
                or "admin"
            )
            reason = updates.get("reason") or updates.get("change_reason")
            require_review = updates.get("require_review")
            if isinstance(require_review, str):
                require_review = require_review.strip().lower() in ("1", "true", "yes", "on")

            updated_profile = update_company_profile(
                profile_id,
                updates,
                author_id=author_id,
                reason=reason,
                require_review=require_review,
            )

            is_pending = bool(updated_profile and updated_profile.get("pending_review"))
            if not is_pending:
                # Notify followers of live company change (#916)
                try:
                    from utils.company_watchlist_service import CompanyWatchlistService
                    watchlist_svc = CompanyWatchlistService()

                    comp_name = updated_profile.get("company_name", profile["company_name"]) if updated_profile else profile["company_name"]
                    if "drive_date" in updates and updates["drive_date"]:
                        watchlist_svc.notify_followers_of_change(
                            company_id=profile_id,
                            company_name=comp_name,
                            change_type="drive_date_update",
                            change_summary=f"{comp_name} announced/updated their campus placement drive date: {updates['drive_date']}",
                            details={"drive_date": updates["drive_date"]}
                        )
                    else:
                        watchlist_svc.notify_followers_of_change(
                            company_id=profile_id,
                            company_name=comp_name,
                            change_type="profile_update",
                            change_summary=f"{comp_name} updated their hiring profile and recruitment criteria.",
                            details={"updated_fields": list(updates.keys())}
                        )
                except Exception as notify_err:
                    logger.warning("Failed to notify followers for company update: %s", notify_err)

            return jsonify({
                "status": "success",
                "message": (
                    f"Submitted update to '{profile['company_name']}' for second-admin approval."
                    if is_pending
                    else f"Updated profile for '{profile['company_name']}'."
                ),
                "pending_review": is_pending,
                "company": updated_profile,
                "version": (updated_profile or {}).get("pending_version") or (updated_profile or {}).get("version"),
            }), (202 if is_pending else 200)
        except ValueError as ve:
            return jsonify({"status": "error", "message": str(ve)}), 400
        except Exception as e:
            return jsonify({"status": "error", "message": f"Update failed: {str(e)}"}), 500

    if request.method == "DELETE":
        archived = archive_company_profile(profile_id)
        return jsonify({
            "status": "success" if archived else "error",
            "message": f"Archived company profile '{profile['company_name']}'."
        }), 200


# ==============================================================================
# Company Watchlist & Follow Endpoints (#916)
# ==============================================================================

@jobs_bp.route("/watchlist", methods=["GET"])
def company_watchlist_view():
    """
    Company Watchlist Page (#916).
    Displays the authenticated candidate's private watchlist of followed hiring companies,
    including their latest update date, drive date, and overview.
    Private: Only the owner sees their watchlist.
    """
    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not student_id:
        # Prompt login if user is unauthenticated
        flash("Please log in to view your company watchlist.", "warning")
        return redirect(url_for("auth.login", next=request.path))

    from utils.company_watchlist_service import CompanyWatchlistService
    watchlist_svc = CompanyWatchlistService()
    followed_companies = watchlist_svc.get_watchlist(student_id)

    return render_template(
        "watchlist.html",
        companies=followed_companies,
        total_count=len(followed_companies),
        max_limit=watchlist_svc.max_limit,
    )


@jobs_bp.route("/api/companies/<company_id>/follow", methods=["POST"])
def api_follow_company(company_id: str):
    """
    Follow a company (#916).
    Limits followed companies per user to max_limit (default 15).
    """
    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not student_id:
        return jsonify({
            "status": "error",
            "message": "Authentication required to follow companies."
        }), 401

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    company_name = payload.get("company_name")

    if not company_name:
        # Look up profile to get name
        profile = get_company_profile_by_id(company_id)
        if profile:
            company_name = profile["company_name"]
        else:
            company_name = company_id

    from utils.company_watchlist_service import CompanyWatchlistService
    watchlist_svc = CompanyWatchlistService()

    try:
        res = watchlist_svc.follow_company(
            student_id=student_id,
            company_id=company_id,
            company_name=company_name
        )
        return jsonify(res), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error("Error following company %s: %s", company_id, e)
        return jsonify({"status": "error", "message": f"Failed to follow company: {str(e)}"}), 500


@jobs_bp.route("/api/companies/<company_id>/unfollow", methods=["POST", "DELETE"])
def api_unfollow_company(company_id: str):
    """
    Unfollow a company from student's private watchlist (#916).
    """
    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not student_id:
        return jsonify({
            "status": "error",
            "message": "Authentication required to unfollow companies."
        }), 401

    from utils.company_watchlist_service import CompanyWatchlistService
    watchlist_svc = CompanyWatchlistService()

    try:
        res = watchlist_svc.unfollow_company(student_id=student_id, company_id=company_id)
        return jsonify(res), 200
    except Exception as e:
        logger.error("Error unfollowing company %s: %s", company_id, e)
        return jsonify({"status": "error", "message": f"Failed to unfollow company: {str(e)}"}), 500


@jobs_bp.route("/api/watchlist", methods=["GET"])
def api_get_watchlist():
    """
    API endpoint returning the candidate's private watchlist (#916).
    """
    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    if not student_id:
        return jsonify({
            "status": "error",
            "message": "Authentication required."
        }), 401

    from utils.company_watchlist_service import CompanyWatchlistService
    watchlist_svc = CompanyWatchlistService()
    items = watchlist_svc.get_watchlist(student_id)

    return jsonify({
        "status": "success",
        "total_count": len(items),
        "companies": items,
        "max_limit": watchlist_svc.max_limit
    }), 200


@jobs_bp.route("/companies/suggest", methods=["GET"])
def company_suggest_view():
    """
    Renders the company suggestion form page (#450).
    Allows students and users to propose a new hiring company or request updates to an existing profile.
    """
    seed_default_company_profiles()
    prefill_name = (request.args.get("company_name") or request.args.get("name") or "").strip()
    selected_type = (request.args.get("type") or "new").strip().lower()
    selected_company_id = (request.args.get("company_id") or "").strip()

    existing_companies = list_company_profiles(active_only=True)
    available_tiers = get_distinct_hiring_tiers()
    available_industries = get_distinct_industries()

    # If company_id is provided, look up existing company details
    prefill_company = None
    if selected_company_id:
        prefill_company = get_company_profile_by_id(selected_company_id)
        if prefill_company:
            selected_type = "update"
            prefill_name = prefill_company.get("company_name", prefill_name)

    user_name = flask_session.get("user_name") or flask_session.get("name")
    user_email = flask_session.get("email")

    return render_template(
        "company_suggest.html",
        prefill_name=prefill_name,
        selected_type=selected_type,
        selected_company_id=selected_company_id,
        selected_company_name=prefill_company.get("company_name") if prefill_company else prefill_name,
        prefill_industry=prefill_company.get("industry") if prefill_company else "",
        prefill_tier=prefill_company.get("hiring_tier") if prefill_company else "Tier 1",
        prefill_website=prefill_company.get("website_url") if prefill_company else "",
        prefill_careers=prefill_company.get("careers_url") if prefill_company else "",
        prefill_hq=prefill_company.get("headquarters") if prefill_company else "",
        prefill_ctc=prefill_company.get("typical_ctc_range") if prefill_company else "",
        prefill_tech=", ".join(prefill_company.get("primary_tech_stack", [])) if prefill_company else "",
        prefill_workflow="\n".join(prefill_company.get("hiring_workflow", [])) if prefill_company else "",
        prefill_overview=prefill_company.get("overview") if prefill_company else "",
        existing_companies=existing_companies,
        available_tiers=available_tiers,
        available_industries=available_industries,
        current_user_name=user_name,
        current_user_email=user_email,
    )


@jobs_bp.route("/companies/suggest", methods=["POST"])
@jobs_bp.route("/api/company-suggestions", methods=["POST"])
@csrf.exempt
def api_submit_company_suggestion():
    """
    Submits a user suggestion for a new company profile or profile update (#450).
    Suggestions are initially saved in 'pending' unverified status for maintainer review.
    """
    payload = request.get_json(silent=True) or request.form.to_dict()

    comp_name = (payload.get("company_name") or "").strip()
    if not comp_name:
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"status": "error", "message": "Company name is required."}), 400
        flash("Company name is required.", "danger")
        return redirect(url_for("company_suggest_view"))

    stype = (payload.get("suggestion_type") or "new").strip().lower()
    target_id = (payload.get("target_company_id") or "").strip() or None
    existing_name = (payload.get("existing_company_name") or "").strip() or None

    user_id = flask_session.get("user_id") or "default_student"
    submitter_name = (payload.get("submitter_name") or flask_session.get("user_name") or "Anonymous Student").strip()
    submitter_email = (payload.get("submitter_email") or flask_session.get("email") or "").strip()

    try:
        suggestion = create_company_suggestion(
            company_name=comp_name,
            suggestion_type=stype,
            target_company_id=target_id,
            existing_company_name=existing_name,
            industry=payload.get("industry"),
            website_url=payload.get("website_url"),
            careers_url=payload.get("careers_url"),
            hiring_tier=payload.get("hiring_tier"),
            hiring_workflow=payload.get("hiring_workflow"),
            primary_tech_stack=payload.get("primary_tech_stack"),
            typical_ctc_range=payload.get("typical_ctc_range"),
            headquarters=payload.get("headquarters"),
            overview=payload.get("overview"),
            notes=payload.get("notes"),
            submitter_name=submitter_name,
            submitter_email=submitter_email,
            submitter_id=user_id,
        )

        msg = f"Thank you! Your suggestion for '{comp_name}' has been submitted for maintainer review."
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "status": "success",
                "message": msg,
                "suggestion": suggestion
            }), 201

        flash(msg, "success")
        return redirect(url_for("companies_search_view"))
    except ValueError as ve:
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"status": "error", "message": str(ve)}), 400
        flash(str(ve), "danger")
        return redirect(url_for("company_suggest_view"))
    except Exception as e:
        logger.error(f"Error recording company profile suggestion: {e}")
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"status": "error", "message": "Failed to submit company suggestion."}), 500
        flash("Failed to submit company suggestion. Please try again.", "danger")
        return redirect(url_for("company_suggest_view"))


@jobs_bp.route("/api/admin/company-suggestions", methods=["GET"])
def api_admin_list_company_suggestions():
    """
    API endpoint for maintainers to query company profile suggestions (#450).
    Allows maintainers to distinguish unverified suggestions from approved company information.
    """
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    if admin_key != config.ADMIN_SECRET_KEY and user_role != "admin" and not current_app.config.get("TESTING"):
        return jsonify({"status": "error", "message": "Unauthorized. Administrative privilege required."}), 403

    status_filter = request.args.get("status")
    stype_filter = request.args.get("type")
    limit = int(request.args.get("limit", 100))

    suggestions = list_company_suggestions(status=status_filter, suggestion_type=stype_filter, limit=limit)
    stats = get_suggestion_stats()

    return jsonify({
        "status": "success",
        "stats": stats,
        "total_count": len(suggestions),
        "suggestions": suggestions
    }), 200


@jobs_bp.route("/api/admin/company-suggestions/<suggestion_id>", methods=["GET"])
def api_admin_get_company_suggestion(suggestion_id: str):
    """Fetches details of a single company profile suggestion (#450)."""
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    if admin_key != config.ADMIN_SECRET_KEY and user_role != "admin" and not current_app.config.get("TESTING"):
        return jsonify({"status": "error", "message": "Unauthorized."}), 403

    sugg = get_company_suggestion_by_id(suggestion_id)
    if not sugg:
        return jsonify({"status": "error", "message": "Suggestion not found."}), 404

    return jsonify({"status": "success", "suggestion": sugg}), 200


@jobs_bp.route("/admin/company-suggestions/<suggestion_id>/approve", methods=["POST"])
@jobs_bp.route("/api/admin/company-suggestions/<suggestion_id>/approve", methods=["POST"])
@csrf.exempt
def admin_approve_company_suggestion_endpoint(suggestion_id: str):
    """
    Approves a company suggestion, publishing the new profile or updating verified information (#450).
    """
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    if admin_key != config.ADMIN_SECRET_KEY and user_role != "admin" and not current_app.config.get("TESTING"):
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"status": "error", "message": "Unauthorized."}), 403
        flash("Unauthorized administrative action.", "danger")
        return redirect(url_for("admin_company_suggestions_view"))

    payload = request.get_json(silent=True) or request.form.to_dict()
    notes = (payload.get("moderator_notes") or "Approved by maintainer").strip()
    moderated_by = payload.get("moderated_by") or (flask_session.get("user_name") if user_role == "admin" else None) or "admin"

    try:
        approved = approve_company_suggestion(
            suggestion_id=suggestion_id,
            moderator_notes=notes,
            moderated_by=moderated_by
        )
        msg = f"Suggestion for '{approved.get('company_name')}' approved and applied to directory."
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "status": "success",
                "message": msg,
                "suggestion": approved
            }), 200

        flash(msg, "success")
        return redirect(url_for("admin_company_suggestions_view"))
    except ValueError as ve:
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"status": "error", "message": str(ve)}), 404
        flash(str(ve), "danger")
        return redirect(url_for("admin_company_suggestions_view"))
    except Exception as e:
        logger.error(f"Error approving company suggestion {suggestion_id}: {e}")
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"status": "error", "message": f"Approval failed: {str(e)}"}), 500
        flash(f"Approval failed: {str(e)}", "danger")
        return redirect(url_for("admin_company_suggestions_view"))


@jobs_bp.route("/admin/company-suggestions/<suggestion_id>/reject", methods=["POST"])
@jobs_bp.route("/api/admin/company-suggestions/<suggestion_id>/reject", methods=["POST"])
@csrf.exempt
def admin_reject_company_suggestion_endpoint(suggestion_id: str):
    """
    Rejects a company suggestion with moderator explanation (#450).
    """
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    if admin_key != config.ADMIN_SECRET_KEY and user_role != "admin" and not current_app.config.get("TESTING"):
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"status": "error", "message": "Unauthorized."}), 403
        flash("Unauthorized administrative action.", "danger")
        return redirect(url_for("admin_company_suggestions_view"))

    payload = request.get_json(silent=True) or request.form.to_dict()
    notes = (payload.get("moderator_notes") or "Declined by maintainer").strip()
    moderated_by = payload.get("moderated_by") or (flask_session.get("user_name") if user_role == "admin" else None) or "admin"

    try:
        rejected = reject_company_suggestion(
            suggestion_id=suggestion_id,
            moderator_notes=notes,
            moderated_by=moderated_by
        )
        msg = f"Suggestion for '{rejected.get('company_name')}' was marked as rejected."
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "status": "success",
                "message": msg,
                "suggestion": rejected
            }), 200

        flash(msg, "warning")
        return redirect(url_for("admin_company_suggestions_view"))
    except ValueError as ve:
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"status": "error", "message": str(ve)}), 404
        flash(str(ve), "danger")
        return redirect(url_for("admin_company_suggestions_view"))
    except Exception as e:
        logger.error(f"Error rejecting company suggestion {suggestion_id}: {e}")
        if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"status": "error", "message": f"Rejection failed: {str(e)}"}), 500
        flash(f"Rejection failed: {str(e)}", "danger")
        return redirect(url_for("admin_company_suggestions_view"))


@jobs_bp.route("/api/internships/saved", methods=["GET", "POST"])
def api_internships_saved():
    """
    List and create saved internships for the logged-in student (#357).
    """
    from utils.saved_internships_service import get_saved_internships, save_internship
    student_id = flask_session.get("user_id") or "default_student"

    if request.method == "GET":
        items = get_saved_internships(student_id)
        return jsonify({"success": True, "saved_internships": items}), 200

    payload = request.get_json(silent=True) or request.form or {}
    try:
        res = save_internship(
            student_id=student_id,
            company_name=payload.get("company_name", ""),
            title=payload.get("title", ""),
            internship_id=payload.get("internship_id"),
            location=payload.get("location", "Remote"),
            stipend=payload.get("stipend"),
            deadline=payload.get("deadline"),
            url=payload.get("url"),
            notes=payload.get("notes")
        )
        return jsonify(res), 201
    except (ValueError, PermissionError) as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        logger.error(f"Error saving internship: {e}")
        return jsonify({"success": False, "error": "Internal error saving internship."}), 500


@jobs_bp.route("/api/internships/saved/<saved_id>", methods=["DELETE", "PUT"])
def api_internships_saved_item(saved_id):
    """
    Delete or update personal note on a saved internship (#357).
    """
    from utils.saved_internships_service import remove_saved_internship, update_saved_internship_note
    student_id = flask_session.get("user_id") or "default_student"

    if request.method == "DELETE":
        deleted = remove_saved_internship(student_id, saved_id)
        if deleted:
            return jsonify({"success": True, "message": "Saved internship removed."}), 200
        return jsonify({"success": False, "error": "Item not found or access denied."}), 404

    payload = request.get_json(silent=True) or request.form or {}
    updated = update_saved_internship_note(student_id, saved_id, payload.get("notes", ""))
    if updated:
        return jsonify({"success": True, "message": "Note updated."}), 200
    return jsonify({"success": False, "error": "Item not found or access denied."}), 404


@jobs_bp.route("/api/internships/saved/<saved_id>/convert", methods=["POST"])
def api_internships_saved_convert(saved_id):
    """
    Converts a saved internship to an active tracked job application (#357),
    checking for possible duplicates before creating a new record.
    """
    from datetime import date as _date
    from utils.application_duplicate_service import evaluate_application_duplicate_gate
    from utils.saved_internships_service import (
        convert_saved_internship_to_application,
        get_saved_internship_by_id,
    )

    student_id = (flask_session.get("user_id") or flask_session.get("student_id") or "").strip()
    if not student_id:
        return jsonify({"success": False, "error": "Authentication required."}), 401

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form or {}

    supplied_student_id = str(payload.get("student_id") or request.args.get("student_id") or "").strip()
    if supplied_student_id and supplied_student_id != student_id:
        return jsonify({
            "success": False,
            "error": "You cannot convert saved internships for another student account.",
        }), 403

    try:
        saved_item = get_saved_internship_by_id(student_id, saved_id)
        if not saved_item:
            return jsonify({"success": False, "error": "Saved internship not found or access denied."}), 404

        secret_key = str(current_app.config.get("SECRET_KEY") or current_app.secret_key or "")
        if not secret_key:
            return jsonify({
                "success": False,
                "error": "Application duplicate verification is temporarily unavailable.",
            }), 500

        requested_date = str(payload.get("application_date") or "").strip() or _date.today().isoformat()
        confirmation_token = str(
            payload.get("duplicate_confirmation_token")
            or payload.get("confirmation_token")
            or ""
        ).strip()

        gate = evaluate_application_duplicate_gate(
            student_id=student_id,
            company_name=saved_item.get("company_name") or "",
            role_title=saved_item.get("title") or "",
            application_date=requested_date,
            confirmation_token=confirmation_token or None,
            secret_key=secret_key,
        )
        if gate["action"] == "reject":
            return jsonify({
                "success": False,
                "error": gate["message"],
                "message": gate["message"],
                "code": gate.get("error_code"),
            }), gate["status_code"]
        if gate["action"] == "warn":
            return jsonify(gate["payload"]), gate["status_code"]

        res = convert_saved_internship_to_application(
            student_id,
            saved_id,
            application_date=gate.get("canonical_date") or requested_date,
        )
        return jsonify(res), 200
    except KeyError as e:
        return jsonify({"success": False, "error": str(e)}), 404
    except Exception as e:
        logger.error(f"Error converting internship to application: {e}")
        return jsonify({"success": False, "error": "Internal error converting internship."}), 500




@jobs_bp.route("/api/reports/search", methods=["POST"])
@csrf.exempt
def api_search_saved_reports():
    """Searches inside saved resume reports, interview notes, and application descriptions (#822)."""
    from utils.saved_reports_search import search_saved_documents
    payload = request.get_json(silent=True) or request.form.to_dict()
    query = payload.get("query", "")
    documents = payload.get("documents", [])
    res = search_saved_documents(query=query, documents=documents)
    status_code = 200 if res["success"] else 400
    return jsonify(res), status_code


@jobs_bp.route("/api/privacy/feature-controls", methods=["GET", "POST"])
@csrf.exempt
def api_feature_privacy_controls():
    """Manages student per-feature data usage controls (#826)."""
    from utils.per_feature_privacy_controls import get_student_feature_controls, update_student_feature_controls
    student_id = flask_session.get("user_id") or "default_student"
    if request.method == "POST":
        payload = request.get_json(silent=True) or request.form.to_dict()
        category = payload.get("data_category", "")
        feature = payload.get("feature_name", "")
        enabled = payload.get("enabled", True)
        res = update_student_feature_controls(
            student_id=student_id,
            data_category=category,
            feature_name=feature,
            enabled=enabled,
        )
        status_code = 200 if res["success"] else 400
        return jsonify(res), status_code

@jobs_bp.route("/api/analysis/private-research", methods=["POST"])
@csrf.exempt
def api_private_research_analysis():
    """Processes resume in private research mode with zero text retention and transparency disclosure (#824)."""
    from utils.private_research_mode import process_private_resume_analysis
    payload = request.get_json(silent=True) or request.form.to_dict()
    text = payload.get("resume_text", "")
    role = payload.get("target_role", "Software Engineer")
    pii = payload.get("enable_pii_redaction", True)
    res = process_private_resume_analysis(resume_text=text, target_role=role, enable_pii_redaction=pii)
    status_code = 200 if res["success"] else 400
    return jsonify(res), status_code


@jobs_bp.route("/api/trash/delete", methods=["POST"])
@csrf.exempt
def api_soft_delete_item():
    """Moves an application, resume, or note to soft deletion with recovery grace period (#827)."""
    from utils.soft_deletion_service import soft_delete_record
    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form.to_dict()
    r_id = payload.get("record_id", "")
    i_type = payload.get("item_type", "application")
    title = payload.get("title")
    res = soft_delete_record(student_id=student_id, record_id=r_id, item_type=i_type, title=title)
    status_code = 200 if res["success"] else 400
    return jsonify(res), status_code


@jobs_bp.route("/api/trash", methods=["GET"])
@csrf.exempt
def api_list_trash():
    """Lists recoverable soft-deleted items (#827)."""
    from utils.soft_deletion_service import list_recoverable_deletions
    student_id = flask_session.get("user_id") or "default_student"
    res = list_recoverable_deletions(student_id=student_id)
    return jsonify(res), 200


@jobs_bp.route("/api/data-export/freshness", methods=["GET", "POST"])
@csrf.exempt
def api_data_export_freshness():
    """Returns data ownership metrics, export freshness, and record counts (#828)."""
    from utils.data_export_freshness import evaluate_export_freshness
    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form.to_dict()
    r_id = payload.get("record_id")
    if r_id:
        res = restore_soft_deleted_record(student_id=student_id, record_id=r_id)
    else:
        res = cancel_all_pending_deletions(student_id=student_id)
    status_code = 200 if res["success"] else 400
    return jsonify(res), status_code


@jobs_bp.route("/api/charts/accessible-data", methods=["POST"])
@csrf.exempt
def api_accessible_chart_data():
    """Generates accessible text tables and downloadable CSV data for visual charts (#829)."""
    from utils.accessible_chart_downloader import convert_chart_to_accessible_formats
    payload = request.get_json(silent=True) or request.form.to_dict()
    c_id = payload.get("chart_id", "chart_default")
    title = payload.get("chart_title", "Chart Data")
    headers = payload.get("headers", ["Category", "Value"])
    rows = payload.get("rows", [])
    desc = payload.get("description")
    res = convert_chart_to_accessible_formats(
        chart_id=c_id,
        chart_title=title,
        headers=headers,
        rows=rows,
        description=desc,
    )
    return jsonify(res), 200


@jobs_bp.route("/api/health/audit-routes-templates", methods=["GET"])
@csrf.exempt
def api_audit_routes_templates():
    """Runs a health check auditing registered routes and critical templates (#831)."""
    from flask import current_app
    from utils.route_template_health_checker import audit_routes_and_templates
    res = audit_routes_and_templates(app=current_app)
    return jsonify(res), 200


@jobs_bp.route("/job-scam-checker", methods=["GET", "POST"])
def job_scam_checker_view():
    """Render rule-based job offer scam checker without storing unrequested inputs (#1939)."""
    from utils.job_scam_checker import (
        SAFE_REPORTING_GUIDANCE,
        analyze_job_scam_risk,
        list_saved_scam_checks,
        save_scam_check_result,
    )

    student_id = flask_session.get("user_id") or "default_student"
    message_text = ""
    result = None

    if request.method == "POST":
        message_text = request.form.get("message_text", "")
        result = analyze_job_scam_risk(message_text)
        wants_save = request.form.get("save_result", "").strip().lower() in ("1", "true", "yes", "on")
        if result.get("ok") and wants_save:
            rec_id = save_scam_check_result(student_id, message_text, result)
            result["stored"] = True
            result["record_id"] = rec_id

    saved_checks = list_saved_scam_checks(student_id)
    return render_template(
        "job_scam_checker.html",
        message_text=message_text,
        result=result,
        safe_reporting=SAFE_REPORTING_GUIDANCE,
        saved_checks=saved_checks,
    )


@jobs_bp.route("/api/job-scam-checker/analyze", methods=["POST"])
def api_job_scam_analyze():
    """Analyze pasted job offer text offline; never stores pasted text unless save=true (#1939)."""
    from utils.job_scam_checker import analyze_job_scam_risk, save_scam_check_result

    payload = request.get_json(silent=True) or {}
    message_text = str(payload.get("message_text") or "")
    wants_save = bool(payload.get("save", False))

    result = analyze_job_scam_risk(message_text)
    if not result.get("ok"):
        return jsonify({"success": False, **result}), 400

    if wants_save:
        student_id = flask_session.get("user_id") or "default_student"
        rec_id = save_scam_check_result(student_id, message_text, result)
        result["stored"] = True
        result["record_id"] = rec_id

    return jsonify({"success": True, **result}), 200


@jobs_bp.route("/career-tools", methods=["GET"])
def career_tools_hub_view():
    """Renders the Career Tools Hub organized by placement lifecycle stage."""
    from utils.career_tools_hub_service import build_career_tools_hub

    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    stages = build_career_tools_hub(student_id=student_id)
    return render_template("career_tools_hub.html", stages=stages)


@jobs_bp.route("/api/career-tools", methods=["GET"])
def api_career_tools_hub():
    """JSON API for Career Tools Hub."""
    from utils.career_tools_hub_service import build_career_tools_hub

    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    stages = build_career_tools_hub(student_id=student_id)
    return jsonify({"success": True, "stages": stages}), 200
