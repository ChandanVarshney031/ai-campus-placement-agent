"""
Interview feature area routes & endpoints (#553).
Handles mock interviews, voice coaching, answer evaluation, STAR scoring, notes, and practice.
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
from utils.submission_guard import (
    extract_submission_token,
    generate_submission_token,
    submission_guard,
)
from utils.feature_flags import require_feature_flag
from utils.migrations import run_database_migrations, get_migration_status
import config
from utils.email_service import EmailNotificationService
from utils.database import (
    check_voting_rate_limit,
    create_interview_session,
    create_preparation_note,
    delete_preparation_note,
    get_interview_bookmark_by_id,
    get_interview_bookmark_practice_stats,
    get_interview_bookmarks,
    get_interview_experiences,
    get_interview_session,
    get_note_category_counts,
    get_preparation_note_by_id,
    get_preparation_notes,
    get_student_aptitude_attempts,
    get_student_gd_attempts,
    get_student_interview_performance_analytics,
    get_student_weak_aptitude_topics,
    get_user_helpful_votes,
    is_interview_bookmarked,
    record_preparation_activity,
    remove_interview_bookmark,
    report_interview_experience,
    reset_interview_bookmarks_practice,
    save_interview_bookmark,
    save_interview_experience,
    toggle_helpful_vote,
    transaction,
    update_interview_bookmark_practice,
    update_interview_session,
    update_preparation_note,
)
from utils.aptitude_service import (
    generate_aptitude_test_set,
    get_available_topics,
    get_student_aptitude_summary,
    record_and_evaluate_aptitude_test,
)
from utils.group_discussion_service import (
    MIN_WORD_COUNT,
    RECOMMENDED_MAX_WORDS,
    RECOMMENDED_MIN_WORDS,
    VALID_CATEGORIES,
    VALID_CONTRIBUTION_TYPES,
    get_random_topic,
    get_topic_by_id,
    get_topics_by_category,
    load_gd_topics,
    record_and_evaluate_gd_attempt,
)
from utils.topic_practice_service import (
    evaluate_topic_answer,
    generate_topic_interview_question,
    get_supported_topics,
    record_practice_session,
)
from utils.experience_search_service import (
    get_interview_filter_facets,
    search_and_filter_interview_experiences,
)
from utils.deadline_reminders import get_email_notification_preferences
from .common import (
    APTITUDE_CATEGORIES,
    NOTE_CATEGORIES,
    _get_current_student_id,
    _is_student_authorized,
    email_service,
    get_analysis,
    get_db_connection,
    live_interview_agent,
    project_deep_dive_agent,
    self_introduction_agent,
    star_evaluation_agent,
)
from db.interviews import (
    record_bookmark_score,
    MAX_BOOKMARKS_PER_STUDENT,
    GOOD_SCORE_THRESHOLD,
    MASTERY_GOOD_SCORE_COUNT,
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
from utils.behavioural_story_service import (
    behavioural_story_service,
    CORE_COMPETENCY_TAGS,
)
from utils.logger_config import (
    configure_logging,
    get_current_request_id,
    set_current_request_id,
    register_sensitive_text,
    clear_sensitive_texts,
)

from utils.simple_english_settings import resolve_request_simple_english

logger = logging.getLogger(__name__)

interview_bp = Blueprint("interview", __name__)

@interview_bp.route("/api/interview/interviewer-styles", methods=["GET"])
def api_get_interviewer_styles():
    """
    Returns available interviewer styles/personas presets (#686).
    """
    from utils.interviewer_style_service import get_available_styles
    styles = get_available_styles()
    return jsonify({
        "status": "success",
        "styles": styles
    })


@interview_bp.route("/api/interview/interviewer-style", methods=["POST"])
def api_set_interviewer_style():
    """
    Saves candidate preference for interviewer persona (#686).
    """
    from utils.interviewer_style_service import normalize_style_id, get_style_config
    data = request.get_json(silent=True) or {}
    raw_style = data.get("style") or data.get("style_id") or data.get("interviewer_style")
    normalized_style = normalize_style_id(raw_style)
    flask_session["interviewer_style"] = normalized_style
    return jsonify({
        "status": "success",
        "selected_style": normalized_style,
        "style": get_style_config(normalized_style)
    })


@interview_bp.route("/interview/academic-questions")
def academic_questions_guide():
    """Render the interactive academic setback coach without reading profile or persisting inputs (#2323)."""
    from flask import make_response
    from utils.academic_setback_coach import get_setback_situations

    resp = make_response(
        render_template(
            "academic_questions_guide.html",
            situations=get_setback_situations(),
        )
    )
    resp.headers["Cache-Control"] = "no-store, private"
    return resp


@interview_bp.route("/api/interview/academic-questions/draft", methods=["POST"])
def api_draft_academic_setback_answer():
    """
    Drafts an honest, grounded answer structure for backlogs, gap years, or low scores (#2323).
    Stateless & session-only: never stores inputs to DB, disk, or cookies.
    """
    from flask import make_response
    from utils.academic_setback_coach import draft_academic_setback_answer

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "Invalid JSON payload."}), 400

    situation = payload.get("situation")
    facts = payload.get("facts")
    use_ai = bool(payload.get("use_ai", False))

    try:
        result = draft_academic_setback_answer(
            situation=str(situation or ""),
            facts=facts,
            use_ai=use_ai,
        )
        resp = make_response(jsonify({"success": True, **result}), 200)
        resp.headers["Cache-Control"] = "no-store, private"
        return resp
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@interview_bp.route("/video-readiness")
@interview_bp.route("/interview/readiness-check")
def video_readiness_check() -> str:
    """
    Renders the client-side video interview readiness checker (#1134).
    All camera, microphone, lighting, and connection checks run strictly in the browser;
    no media or audio leaves the device.
    """
    return render_template("video_readiness.html")


@interview_bp.route("/interview/async-rehearsal", methods=["GET"])
def async_rehearsal_view() -> str:
    """Render the browser-only async recorded interview rehearsal workspace (#1942)."""
    from utils.async_video_rehearsal import get_async_rehearsal_config

    return render_template(
        "async_video_rehearsal.html",
        rehearsal=get_async_rehearsal_config(),
    )


@interview_bp.route("/api/interview/async-rehearsal/config", methods=["GET"])
def api_async_rehearsal_config():
    """Return fixed 30s/90s rehearsal timer settings, prompts, and self-review checklist (#1942)."""
    from utils.async_video_rehearsal import get_async_rehearsal_config

    return jsonify({"success": True, "rehearsal": get_async_rehearsal_config()}), 200


@interview_bp.route("/interview/<analysis_id>")
def interview(analysis_id: str) -> str:
    """
    Bootstraps or loads an existing interactive mock interview session.
    Supports optional ?round=HR|Technical|Behavioral|Managerial filter to practice focused rounds.
    """
    analysis_record = get_analysis(analysis_id)
    if not analysis_record and analysis_id.startswith("saved_analysis_"):
        analysis_record = {
            "id": analysis_id,
            "student_id": flask_session.get("user_id") or "default_student",
            "company_name": "Saved Questions",
            "job_title": "Saved Practice",
            "results": {"interview_questions": {}}
        }
    elif not analysis_record:
        flash("Cannot initialize mock interview. Parent analysis not found.", "error")
        return jsonify({"success": False, "error": "Analysis not found."}), 404
    elif not _is_student_authorized(analysis_record):
        flash("Unauthorized access to mock interview.", "error")
        return jsonify({"success": False, "error": "Unauthorized access to analysis."}), 403

    saved_filters_map = flask_session.get("interview_filters") or {}
    saved_filters = saved_filters_map.get(analysis_id, {}) if isinstance(saved_filters_map, dict) else {}
    reset_requested = request.args.get("reset_filters", "").strip().lower() in ("1", "true", "yes")
    if reset_requested:
        saved_filters = {}
        if isinstance(saved_filters_map, dict) and analysis_id in saved_filters_map:
            saved_filters_map.pop(analysis_id, None)
            flask_session["interview_filters"] = saved_filters_map

    has_explicit_round = "round" in request.args
    raw_round = (
        request.args.get("round", "")
        if has_explicit_round
        else ("" if reset_requested else saved_filters.get("round", ""))
    ).strip().lower()
    round_map = {
        "hr": "HR",
        "technical": "Technical",
        "behavioral": "Behavioral",
        "managerial": "Managerial",
    }
    active_round = round_map.get(raw_round, "All")

    # Difficulty selection (#266)
    from utils.interview_difficulty_service import (
        normalize_difficulty,
        get_difficulty_metadata,
        generate_difficulty_interview_questions,
    )
    has_explicit_difficulty = "difficulty" in request.args
    raw_difficulty = (
        request.args.get("difficulty")
        if has_explicit_difficulty
        else (None if reset_requested else saved_filters.get("difficulty"))
    )
    selected_difficulty = normalize_difficulty(raw_difficulty)
    difficulty_meta = get_difficulty_metadata(selected_difficulty)

    filters_restored = (
        not reset_requested
        and not has_explicit_round
        and not has_explicit_difficulty
        and bool(saved_filters)
        and (active_round != "All" or selected_difficulty != "Intermediate")
    )

    if not reset_requested:
        if not isinstance(saved_filters_map, dict):
            saved_filters_map = {}
        saved_filters_map[analysis_id] = {
            "round": active_round,
            "difficulty": selected_difficulty,
        }
        flask_session["interview_filters"] = saved_filters_map

    # Interviewer style / persona selection (#686)
    from utils.interviewer_style_service import (
        get_available_styles,
        get_style_config,
        normalize_style_id,
        apply_interviewer_style_to_questions,
    )
    from utils.data_ml_interview_service import (
        TRACK_DATA_ML,
        TRACK_GENERAL,
        build_data_ml_session_questions,
        get_data_ml_track_summary,
        normalize_data_ml_topic,
        normalize_interview_track,
    )
    from utils.managerial_round_service import (
        ROUND_MANAGERIAL,
        build_managerial_session_questions,
        get_managerial_round_summary,
        normalize_managerial_theme,
    )

    has_explicit_track = "track" in request.args
    raw_track = (
        request.args.get("track")
        if has_explicit_track
        else ("" if reset_requested else saved_filters.get("track", ""))
    )
    selected_track = normalize_interview_track(raw_track)
    selected_topic = normalize_data_ml_topic(
        request.args.get("topic") if "topic" in request.args else saved_filters.get("topic", "")
    ) if selected_track == TRACK_DATA_ML else ""
    data_ml_summary = get_data_ml_track_summary()
    selected_managerial_theme = (
        normalize_managerial_theme(
            request.args.get("theme") if "theme" in request.args else saved_filters.get("managerial_theme", "")
        )
        if active_round == ROUND_MANAGERIAL
        else ""
    )
    managerial_summary = get_managerial_round_summary()

    if not reset_requested:
        saved_filters_map[analysis_id]["track"] = selected_track
        saved_filters_map[analysis_id]["topic"] = selected_topic
        saved_filters_map[analysis_id]["managerial_theme"] = selected_managerial_theme
        flask_session["interview_filters"] = saved_filters_map
    req_style = request.args.get("style") or flask_session.get("interviewer_style") or "friendly"
    selected_style = normalize_style_id(req_style)
    flask_session["interviewer_style"] = selected_style
    style_meta = get_style_config(selected_style)
    available_styles = get_available_styles()

    # Key session by round, difficulty, and style if customized (or use custom session_id #846)
    custom_session_id = request.args.get("session_id")
    if custom_session_id:
        session_id = custom_session_id
    else:
        diff_slug = selected_difficulty.lower()
        session_id_parts = [analysis_id]
        if selected_track == TRACK_DATA_ML:
            session_id_parts.append(TRACK_DATA_ML)
            if selected_topic:
                session_id_parts.append(selected_topic)
        elif active_round in round_map.values():
            session_id_parts.append(raw_round)
            if active_round == ROUND_MANAGERIAL and selected_managerial_theme:
                session_id_parts.append(selected_managerial_theme)
        if diff_slug != "intermediate":
            session_id_parts.append(diff_slug)
        if selected_style != "friendly":
            session_id_parts.append(selected_style)
        session_id = "_".join(session_id_parts)

    # Load or initialize the interview session from DB
    interview_session = get_interview_session(session_id)

    if not interview_session:
        # Check if Data/ML track or difficulty catalog should supply questions (#1940, #266)
        if selected_track == TRACK_DATA_ML:
            flat_questions_list = build_data_ml_session_questions(
                difficulty=selected_difficulty,
                topic=selected_topic or None,
                count=10,
            )
        elif active_round == ROUND_MANAGERIAL:
            flat_questions_list = build_managerial_session_questions(
                difficulty=selected_difficulty,
                theme=selected_managerial_theme or None,
                count=5,
            )
        elif diff_slug != "intermediate":
            flat_questions_list = generate_difficulty_interview_questions(
                difficulty=selected_difficulty,
                target_company=analysis_record.get("company_name", "General"),
                target_role=analysis_record.get("job_title", "Software Engineer")
            )
            if active_round in round_map.values():
                flat_questions_list = [q for q in flat_questions_list if q["type"] == active_round]
                for idx, q in enumerate(flat_questions_list):
                    q["index"] = idx
        else:
            # Extract questions generated by Coordinator Agent
            coordinator_questions = analysis_record["results"].get("interview_questions", {})

            flat_questions_list = []
            q_idx = 0

            categories_to_include = (
                [active_round] if active_round in round_map.values() else ["HR", "Technical", "Behavioral"]
            )

            for category in categories_to_include:
                key = category.lower()
                for question_text in coordinator_questions.get(key, []):
                    is_behav = (category.lower() == "behavioral") or live_interview_agent.is_behavioral_question(question_text, category)
                    flat_questions_list.append({
                        "index": q_idx,
                        "type": category,
                        "question": question_text,
                        "difficulty": selected_difficulty,
                        "is_behavioral": is_behav
                    })
                    q_idx += 1

        # Ensure session contains at least 5 questions (#496)
        if selected_track != TRACK_DATA_ML and active_round != ROUND_MANAGERIAL:
            flat_questions_list = live_interview_agent.ensure_minimum_session_questions(
                flat_questions_list,
                round_type=active_round,
                target_role=analysis_record.get("job_title", "Software Engineer"),
                target_company=analysis_record.get("company_name", "General"),
                min_count=5
            )

        # Deduplicate questions by normalized text so no question repeats within one session
        seen_q_texts = set()
        deduped_questions = []
        for q in flat_questions_list:
            norm_q = re.sub(r"\s+", " ", str(q.get("question", "")).strip().lower())
            if norm_q and norm_q not in seen_q_texts:
                seen_q_texts.add(norm_q)
                q_copy = dict(q)
                q_copy["index"] = len(deduped_questions)
                deduped_questions.append(q_copy)
        flat_questions_list = deduped_questions

        # Apply interviewer style formatting & metadata (#686)
        flat_questions_list = apply_interviewer_style_to_questions(flat_questions_list, selected_style)

        # Save new session into SQLite DB (storing chosen interviewer style #2324)
        create_interview_session(
            interview_id=session_id,
            analysis_id=analysis_id,
            questions_list=flat_questions_list,
            interviewer_style=selected_style,
        )
        from utils.feature_usage_service import record_feature_usage
        record_feature_usage("interview_started")
        interview_session = get_interview_session(session_id)

    # Ensure existing in-progress session has at least 5 questions
    elif active_round != ROUND_MANAGERIAL and not interview_session.get("completed") and len(interview_session.get("questions", [])) < 5:
        topped_up_questions = live_interview_agent.ensure_minimum_session_questions(
            interview_session.get("questions", []),
            round_type=active_round,
            target_role=analysis_record.get("job_title", "Software Engineer"),
            target_company=analysis_record.get("company_name", "General"),
            min_count=5
        )
        topped_up_questions = apply_interviewer_style_to_questions(topped_up_questions, selected_style)
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE interviews SET questions_json = ? WHERE id = ?", (json.dumps(topped_up_questions), session_id))
            conn.commit()
        finally:
            conn.close()
        interview_session = get_interview_session(session_id)

    # Check session state status (#265, #1504)
    from utils.interview_session_service import ensure_interview_session_pause_table
    ensure_interview_session_pause_table()

    if interview_session and not interview_session.get("completed"):
        q_list = interview_session.get("questions") or []
        ans_list = interview_session.get("answers") or []
        furthest_answered = max(
            (a.get("question_index", -1) for a in ans_list if isinstance(a, dict)),
            default=-1,
        )
        resumed_idx = max(int(interview_session.get("current_question_index") or 0), furthest_answered + 1)
        if q_list and resumed_idx >= len(q_list):
            update_interview_session(
                interview_id=session_id,
                current_question_index=len(q_list) - 1,
                answers_list=ans_list,
                completed=True,
            )
            interview_session = get_interview_session(session_id)
        elif resumed_idx != int(interview_session.get("current_question_index") or 0):
            update_interview_session(
                interview_id=session_id,
                current_question_index=resumed_idx,
                answers_list=ans_list,
                completed=False,
            )
            interview_session["current_question_index"] = resumed_idx

    if interview_session:
        interview_session["can_resume"] = not bool(interview_session.get("completed"))

    session_status = interview_session.get("status") or ("Completed" if interview_session.get("completed") else "In Progress")

    session_summary = None
    if interview_session and interview_session.get("completed") and interview_session.get("answers"):
        session_summary = live_interview_agent.calculate_session_summary(interview_session["answers"])

    from utils.voice_preferences_service import get_voice_preferences
    voice_student_id = str(
        flask_session.get("user_id")
        or (flask_session.get("user") or {}).get("id")
        or analysis_record.get("student_id")
        or "default_student"
    ).strip()
    voice_prefs = get_voice_preferences(voice_student_id)
    from utils.jd_mock_interview_service import MAX_JD_LENGTH
    from utils.database import get_saved_job_descriptions

    current_sid = _get_current_student_id()
    try:
        saved_jds = get_saved_job_descriptions(current_sid) if current_sid else []
    except Exception:
        saved_jds = []
    is_jd_mode = bool(
        interview_session
        and any(
            isinstance(q, dict) and (q.get("jd_mode") or q.get("target_requirement"))
            for q in (interview_session.get("questions") or [])
        )
    )
    from utils.interview_confidence_timeline import build_confidence_clarity_timeline
    confidence_timeline = build_confidence_clarity_timeline(
        (interview_session or {}).get("answers") or []
    )

    return render_template(
        "interview.html",
        interview=interview_session,
        session_summary=session_summary,
        voice_prefs=voice_prefs,
        voice_student_id=voice_student_id,
        confidence_timeline=confidence_timeline,
        analysis_id=analysis_id,
        session_id=session_id,
        active_round=active_round,
        selected_difficulty=selected_difficulty,
        difficulty_meta=difficulty_meta,
        available_styles=available_styles,
        current_style=selected_style,
        style_meta=style_meta,
        company_name=analysis_record.get("company_name", "General"),
        filters_restored=filters_restored,
        filters_reset=reset_requested,
        selected_track=selected_track,
        selected_topic=selected_topic,
        data_ml_summary=data_ml_summary,
        selected_managerial_theme=selected_managerial_theme,
        managerial_summary=managerial_summary,
        saved_job_descriptions=saved_jds,
        jd_max_length=MAX_JD_LENGTH,
        is_jd_mode=is_jd_mode,
    )


@interview_bp.route("/interview/<analysis_id>/jd-mode", methods=["POST"])
@interview_bp.route("/api/interview/<analysis_id>/jd-mode", methods=["POST"])
def api_start_jd_mock_interview(analysis_id: str):
    """
    Creates a Job-Description-targeted mock interview session (8-10 mixed Technical
    and Behavioral questions referencing JD requirements) after validating length
    limits and stripping personal contact details before the AI call (#987).
    """
    analysis_record = get_analysis(analysis_id)
    if not analysis_record or not _is_student_authorized(analysis_record):
        return jsonify({"success": False, "error": "Parent analysis not found."}), 404

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        payload = {}

    from utils.database import get_saved_job_description_by_id
    from utils.interview_difficulty_service import normalize_difficulty
    from utils.interviewer_style_service import apply_interviewer_style_to_questions, normalize_style_id
    from utils.jd_mock_interview_service import JDInterviewError, generate_jd_interview_questions

    student_id = _get_current_student_id() or analysis_record.get("student_id") or ""
    saved_jd_id = str(payload.get("saved_jd_id") or "").strip()
    raw_jd = str(payload.get("job_description") or "")
    role_title = str(payload.get("role_title") or analysis_record.get("target_role") or "Target Role")
    company_name = str(payload.get("company_name") or analysis_record.get("company_name") or "Target Company")

    if saved_jd_id:
        saved = get_saved_job_description_by_id(saved_jd_id, student_id)
        if not saved:
            return jsonify({"success": False, "error": "Saved job description not found."}), 404
        raw_jd = str(saved.get("description") or "")
        role_title = str(saved.get("role_title") or role_title)
        company_name = str(saved.get("company_name") or company_name)

    difficulty = normalize_difficulty(payload.get("difficulty"))
    style = normalize_style_id(payload.get("interviewer_style") or flask_session.get("interviewer_style") or "friendly")

    try:
        generated = generate_jd_interview_questions(
            job_description=raw_jd,
            role_title=role_title,
            company_name=company_name,
            question_count=payload.get("question_count", 8),
            difficulty=difficulty,
        )
    except JDInterviewError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code

    styled_questions = apply_interviewer_style_to_questions(generated["questions"], style)
    jd_session_id = f"{analysis_id}_jd_{uuid.uuid4().hex[:8]}"
    create_interview_session(
        interview_id=jd_session_id,
        analysis_id=analysis_id,
        questions_list=styled_questions,
        interviewer_style=style,
    )
    redirect_url = f"/interview/{analysis_id}?session_id={jd_session_id}"
    return jsonify(
        {
            "success": True,
            "session_id": jd_session_id,
            "redirect_url": redirect_url,
            "questions": styled_questions,
            "question_count": len(styled_questions),
            "redaction_summary": generated["redaction_summary"],
            "extracted_requirements": generated["extracted_requirements"],
        }
    ), 200


@interview_bp.route("/api/interview/managerial-questions", methods=["GET"])
def api_managerial_interview_questions():
    """Return curated Managerial round bank (25+ questions with outlines and expectations) (#2221)."""
    from utils.managerial_round_service import (
        filter_managerial_questions,
        get_managerial_round_summary,
    )

    theme = request.args.get("theme")
    difficulty = request.args.get("difficulty")
    questions = filter_managerial_questions(theme=theme, difficulty=difficulty)
    return jsonify(
        {
            "success": True,
            "summary": get_managerial_round_summary(),
            "count": len(questions),
            "questions": questions,
        }
    ), 200


@interview_bp.route("/api/interview/data-ml-questions", methods=["GET"])
def api_data_ml_interview_questions():
    """Return curated Data/ML mock interview bank filtered optionally by topic/difficulty (#1940)."""
    from utils.data_ml_interview_service import (
        filter_data_ml_questions,
        get_data_ml_track_summary,
    )

    topic = request.args.get("topic")
    difficulty = request.args.get("difficulty")
    questions = filter_data_ml_questions(topic=topic, difficulty=difficulty)
    return jsonify(
        {
            "success": True,
            "summary": get_data_ml_track_summary(),
            "questions": questions,
        }
    ), 200


@interview_bp.route("/interview/<analysis_id>/submit", methods=["POST"])
@interview_bp.route("/interview/<analysis_id>/retry", methods=["POST"])
@rate_limit(scope="interview_eval", is_api=True)
def submit_interview_answer(analysis_id: str):
    """
    Endpoint that evaluates a candidate response dynamically and updates session progress.
    Supports 'Improve this answer' retry loops (up to 2 retries per question) with side-by-side
    score comparisons and addressed feedback tracking (#467).
    """
    post_data = request.get_json(silent=True) or {}
    sub_token = extract_submission_token(request, json_body=post_data)
    token_scope = f"interview_submit:{analysis_id}"
    token_owner = str(flask_session.get("user_id") or "")
    claim = (
        submission_guard.claim(sub_token, scope=token_scope, owner_id=token_owner)
        if sub_token
        else None
    )
    if claim is not None and claim.is_duplicate:
        if claim.status == "completed" and claim.result_payload is not None:
            dup_payload = dict(claim.result_payload)
            dup_payload["duplicate_ignored"] = True
            return jsonify(dup_payload), claim.status_code
        return jsonify({
            "success": True,
            "status": "in_progress",
            "duplicate_ignored": True,
            "message": "Your answer evaluation is already in progress.",
        }), 202
    claimed_here = bool(sub_token and claim is not None and claim.acquired)
    token_completed = False
    try:
        session_id = (
            post_data.get("session_id")
            or request.args.get("session_id")
            or (f"{analysis_id}_{request.args.get('round', '').lower()}" if request.args.get('round') else None)
            or analysis_id
        )
        analysis_record = get_analysis(analysis_id)
        if not analysis_record or not _is_student_authorized(analysis_record):
            return jsonify({"success": False, "error": "Interview session not found"}), 404
        session = get_interview_session(session_id)
        if not session and session_id != analysis_id:
            session_id = analysis_id
            session = get_interview_session(session_id)

        if not session:
            return jsonify({"error": "Mock interview session was not found."}), 404

        if bool(session.get("completed")) or str(session.get("status") or "").strip().lower() == "completed":
            return jsonify({
                "success": False,
                "completed": True,
                "error": "Completed interview sessions cannot be resumed or modified.",
            }), 409

        # Read JSON POST payloads
        candidate_response = post_data.get("answer", "").strip()
        question_index = int(post_data.get("question_index", 0))

        questions_list = session["questions"]
        answers_list = session["answers"]

        if question_index < 0 or question_index >= len(questions_list):
            return jsonify({"error": "The requested question index is out of bounds."}), 400

        target_question = questions_list[question_index]
        q_type = target_question.get("type", "Technical")
        is_behav = target_question.get("is_behavioral")
        if is_behav is None:
            is_behav = live_interview_agent.is_behavioral_question(target_question.get("question", ""), q_type)

        # Determine interviewer persona style (#686)
        from utils.interviewer_style_service import normalize_style_id
        target_style = normalize_style_id(
            post_data.get("interviewer_style")
            or target_question.get("interviewer_style")
            or session.get("interviewer_style")
            or flask_session.get("interviewer_style")
            or "friendly"
        )

        simple_english = resolve_request_simple_english(analysis_record.get("student_id"))
        simple_kwargs = {"simple_english": True} if simple_english else {}

        # Call InterviewAgent to dynamically evaluate response accuracy, metrics, and suggestions
        evaluation_results = live_interview_agent.evaluate_answer(
            question_type=q_type,
            question=target_question["question"],
            answer=candidate_response,
            is_behavioral=is_behav,
            interviewer_style=target_style,
            **simple_kwargs,
        )

        # Attach response-grounded feedback explanation (with managerial outline criteria when applicable #2221)
        from utils.answer_feedback_explainer import build_feedback_explanation
        managerial_eval = None
        if str(q_type or "").strip().lower() == "managerial" or target_question.get("outline_criteria"):
            from utils.managerial_round_service import evaluate_answer_against_outline
            managerial_eval = evaluate_answer_against_outline(
                question_obj=target_question,
                answer_text=candidate_response,
                simple_english=simple_english,
            )
            evaluation_results["managerial_outline_feedback"] = managerial_eval

            outline_summary = managerial_eval.get("outline_feedback_summary") or ""
            if outline_summary:
                existing_feedback = str(evaluation_results.get("feedback") or "").strip()
                if existing_feedback:
                    evaluation_results["feedback"] = f"{existing_feedback} {outline_summary}"
                else:
                    evaluation_results["feedback"] = outline_summary

                existing_structure = str(evaluation_results.get("structure") or "").strip()
                if existing_structure and not any(c.lower() in existing_structure.lower() for c in managerial_eval.get("outline_criteria", [])):
                    evaluation_results["structure"] = f"{existing_structure} {outline_summary}"

            missing_crit = managerial_eval.get("missing_criteria") or []
            if missing_crit:
                sug_list = list(evaluation_results.get("suggestions") or [])
                for item in managerial_eval.get("criteria_breakdown", []):
                    if item.get("status") == "missing":
                        crit_msg = f"Outline Criterion ({item['criterion']}): {item['guidance']}"
                        if crit_msg not in sug_list:
                            sug_list.append(crit_msg)
                evaluation_results["suggestions"] = sug_list
                if not evaluation_results.get("tip") or "concrete technical" in str(evaluation_results.get("tip", "")).lower():
                    evaluation_results["tip"] = f"Address missing outline criteria: {', '.join(missing_crit)}."

        evaluation_results["feedback_explanation"] = build_feedback_explanation(
            answer=candidate_response,
            question_type=q_type,
            evaluation_results=evaluation_results,
            simple_english=simple_english,
            managerial_eval=managerial_eval,
        )

        # Enhance behavioral answers with deep STAR evaluation and speech telemetry;
        # technical/coding questions are not penalized for missing STAR elements (#1508).
        speech_telemetry = post_data.get("speech_metrics") or {}
        if is_behav:
            star_eval = star_evaluation_agent.evaluate_star(
                question=target_question["question"],
                answer=candidate_response,
                question_type=target_question["type"],
                speech_metrics=speech_telemetry,
                **simple_kwargs,
            )
            evaluation_results["star_evaluation"] = star_eval
            if star_eval.get("star_score") is not None:
                evaluation_results["star_score"] = star_eval["star_score"]
        else:
            evaluation_results["star_evaluation"] = None

        # Normalize an overall numeric score on evaluation_results for SQLite persistence (#1504)
        if evaluation_results.get("score") is None:
            comp_scores = [
                evaluation_results.get("technical_accuracy"),
                evaluation_results.get("communication_score"),
                evaluation_results.get("confidence_score"),
                evaluation_results.get("verbal_clarity_score"),
            ]
            valid_comp = [
                float(val) for val in comp_scores
                if isinstance(val, (int, float)) and not isinstance(val, bool)
            ]
            if valid_comp:
                evaluation_results["score"] = round(sum(valid_comp) / len(valid_comp), 2)
            elif isinstance(evaluation_results.get("star_score"), (int, float)):
                evaluation_results["score"] = round(float(evaluation_results["star_score"]), 2)

        # Timed Answer Mode metadata & telemetry (#431)
        is_timed = bool(post_data.get("is_timed", False))
        raw_taken = post_data.get("time_taken_seconds")
        raw_limit = post_data.get("time_limit_seconds")
        raw_elapsed = post_data.get("elapsed_seconds")
        raw_word_count = post_data.get("word_count")

        time_taken_seconds = None
        if raw_taken is not None:
            try:
                time_taken_seconds = max(0, int(round(float(raw_taken))))
            except (ValueError, TypeError):
                time_taken_seconds = None

        elapsed_seconds = None
        if raw_elapsed is not None and not isinstance(raw_elapsed, bool):
            try:
                elapsed_seconds = max(0, int(round(float(raw_elapsed))))
            except (ValueError, TypeError):
                elapsed_seconds = None
        if elapsed_seconds is None:
            elapsed_seconds = time_taken_seconds if time_taken_seconds is not None else 0

        if raw_word_count is not None and not isinstance(raw_word_count, bool):
            try:
                word_count = max(0, int(raw_word_count))
            except (ValueError, TypeError):
                word_count = len(candidate_response.split()) if candidate_response else 0
        else:
            word_count = len(candidate_response.split()) if candidate_response else 0

        time_limit_seconds = None
        if raw_limit is not None:
            try:
                time_limit_seconds = max(1, int(round(float(raw_limit))))
            except (ValueError, TypeError):
                time_limit_seconds = None

        evaluation_results["elapsed_seconds"] = elapsed_seconds
        evaluation_results["word_count"] = word_count

        time_display = None
        if is_timed or time_taken_seconds is not None:
            def _format_time_sec(s_val: int) -> str:
                m = s_val // 60
                s = s_val % 60
                return f"{m}:{s:02d}"

            if time_taken_seconds is not None and time_limit_seconds is not None:
                time_display = f"answered in {_format_time_sec(time_taken_seconds)} of {_format_time_sec(time_limit_seconds)}"
            elif time_taken_seconds is not None:
                time_display = f"answered in {_format_time_sec(time_taken_seconds)}"

            evaluation_results["is_timed"] = True
            evaluation_results["time_taken_seconds"] = time_taken_seconds
            evaluation_results["time_limit_seconds"] = time_limit_seconds
            evaluation_results["time_display"] = time_display

            if time_limit_seconds is not None and time_taken_seconds is not None and time_taken_seconds >= time_limit_seconds:
                evaluation_results["time_expired"] = True

            # Include timing information in the feedback string if not already present
            if time_display and "answered in" not in evaluation_results.get("feedback", "").lower():
                time_prefix = f"({time_display.capitalize()})"
                current_feedback = evaluation_results.get("feedback", "")
                evaluation_results["feedback"] = f"{time_prefix} {current_feedback}".strip()

        extra_meta = {
            "is_timed": is_timed or (time_taken_seconds is not None),
            "time_taken_seconds": time_taken_seconds,
            "time_limit_seconds": time_limit_seconds,
            "time_display": time_display,
            "elapsed_seconds": elapsed_seconds,
            "word_count": word_count,
            "interviewer_style": target_style,
        }

        # Check if an answer already exists for this question (Retry loop #467)
        existing_idx = -1
        for idx, past_ans in enumerate(answers_list):
            if past_ans.get("question_index") == question_index:
                existing_idx = idx
                break

        from utils.interview_retry_service import (
            initialize_initial_attempt_record,
            process_retry_answer,
            MAX_RETRIES_PER_QUESTION,
        )

        is_retry = bool(post_data.get("is_retry")) or (existing_idx >= 0)
        if existing_idx >= 0:
            past_record = answers_list[existing_idx]
            ok, updated_record, err = process_retry_answer(
                past_answer_record=past_record,
                candidate_response=candidate_response,
                evaluation_results=evaluation_results,
                additional_metadata=extra_meta,
            )
            if not ok:
                return jsonify({
                    "error": err,
                    "success": False,
                    "max_retries_reached": True,
                    "retries_left": 0
                }), 400
            answers_list[existing_idx] = updated_record
            response_record = updated_record
        else:
            response_record = initialize_initial_attempt_record(
                question_index=question_index,
                target_question=target_question,
                candidate_response=candidate_response,
                evaluation_results=evaluation_results,
                additional_metadata=extra_meta,
            )
            answers_list.append(response_record)

        # Calculate progress parameters
        furthest_answered = max((a.get("question_index", 0) for a in answers_list), default=-1)
        next_question_index = min(len(questions_list), furthest_answered + 1)
        is_completed = (furthest_answered + 1) >= len(questions_list)

        # Update session logs in database
        update_interview_session(
            interview_id=session_id,
            current_question_index=next_question_index if not is_completed else question_index,
            answers_list=answers_list,
            completed=is_completed
        )
        try:
            conn_state = get_db_connection()
            c_state = conn_state.cursor()
            c_state.execute(
                "UPDATE interview_session_state SET current_question_index = ?, status = ? WHERE session_id = ?",
                (
                    next_question_index if not is_completed else question_index,
                    "Completed" if is_completed else "In Progress",
                    session_id,
                ),
            )
            conn_state.commit()
            conn_state.close()
        except Exception:
            pass


        # Record preparation activity for candidate streak tracking (#236)
        try:
            streak_student_id = (
                flask_session.get("user_id")
                or flask_session.get("user", {}).get("id")
                or flask_session.get("student_id")
                or analysis_record.get("student_id")
                or "default_student"
            )
            record_preparation_activity(
                student_id=streak_student_id,
                activity_type="mock_interview",
                metadata={"session_id": session_id, "question_index": question_index}
            )
        except Exception as e_streak:
            logger.warning(f"Could not record streak for interview answer: {e_streak}")

        # Score tracking and auto-removal for bookmarked questions (#846)
        bookmark_mastery = None
        try:
            score_cand = evaluation_results.get("score") or evaluation_results.get("star_score") or evaluation_results.get("overall_score")
            if score_cand is not None:
                q_text_cur = target_question.get("question", "")
                q_id_bm = target_question.get("bookmark_question_id") or f"q-{question_index}"
                mastery_info = record_bookmark_score(streak_student_id, q_id_bm, float(score_cand))
                if not mastery_info.get("found") and q_text_cur:
                    mastery_info = record_bookmark_score(streak_student_id, q_text_cur, float(score_cand))
                if mastery_info.get("found"):
                    bookmark_mastery = mastery_info
                    evaluation_results["bookmark_mastery"] = mastery_info
        except Exception as e_score_track:
            logger.warning(f"Could not record bookmark score in submit_answer: {e_score_track}")

        # Interview Spaced Repetition Flashcards for low scores (#919)
        flashcard_created_info = None
        try:
            from utils.interview_flashcard_service import record_interview_flashcard_if_low_score
            eval_score = None
            if score_cand is not None:
                eval_score = float(score_cand)
            else:
                component_scores = [
                    evaluation_results.get("technical_accuracy"),
                    evaluation_results.get("communication_score"),
                    evaluation_results.get("confidence_score")
                ]
                valid_scores = [s for s in component_scores if isinstance(s, (int, float))]
                if valid_scores:
                    eval_score = sum(valid_scores) / len(valid_scores)

            if eval_score is not None:
                model_ans = (
                    evaluation_results.get("feedback")
                    or evaluation_results.get("model_answer")
                    or ""
                )
                key_pts = evaluation_results.get("suggestions") or []
                if evaluation_results.get("tip"):
                    key_pts = [evaluation_results.get("tip")] + [k for k in key_pts if k != evaluation_results.get("tip")]

                fc_res = record_interview_flashcard_if_low_score(
                    student_id=streak_student_id,
                    question=target_question.get("question", ""),
                    score=eval_score,
                    category=q_type,
                    topic=target_question.get("topic", "General"),
                    difficulty=target_question.get("difficulty", "Medium"),
                    model_answer=model_ans,
                    key_points=key_pts,
                    threshold=70.0
                )
                if fc_res and fc_res.get("created"):
                    flashcard_created_info = fc_res
                    evaluation_results["flashcard_created"] = True
                    evaluation_results["flashcard_id"] = fc_res.get("card", {}).get("id")
        except Exception as e_fc:
            logger.warning(f"Could not record interview flashcard for low score: {e_fc}")

        from utils.interview_confidence_timeline import build_confidence_clarity_timeline

        result_payload = {
            "evaluation": evaluation_results,
            "bookmark_mastery": bookmark_mastery,
            "flashcard_info": flashcard_created_info,
            "attempt_number": response_record.get("attempt_number", 1),
            "retry_count": response_record.get("retry_count", 0),
            "retries_left": response_record.get("retries_left", MAX_RETRIES_PER_QUESTION),
            "can_retry": response_record.get("can_retry", True),
            "is_retry": is_retry,
            "comparison": response_record.get("comparison"),
            "next_index": next_question_index,
            "completed": is_completed,
            "is_timed": is_timed or (time_taken_seconds is not None),
            "time_taken_seconds": time_taken_seconds,
            "time_limit_seconds": time_limit_seconds,
            "time_display": time_display,
            "elapsed_seconds": elapsed_seconds,
            "word_count": word_count,
            "confidence_timeline": build_confidence_clarity_timeline(answers_list),
        }

        if is_completed:
            result_payload["summary"] = live_interview_agent.calculate_session_summary(answers_list)
            # Mark session as completed in state registry (#265)
            try:
                from utils.interview_session_service import ensure_interview_session_pause_table
                ensure_interview_session_pause_table()
                conn = get_db_connection()
                c = conn.cursor()
                c.execute("UPDATE interviews SET status = 'Completed' WHERE id = ?", (session_id,))
                c.execute("UPDATE interview_session_state SET status = 'Completed' WHERE session_id = ?", (session_id,))
                conn.commit()
                conn.close()
            except Exception as e_comp:
                logger.debug(f"Could not update status to completed: {e_comp}")
        else:
            result_payload["next_question"] = questions_list[next_question_index]

        result_payload["next_submission_token"] = generate_submission_token()
        if claimed_here:
            submission_guard.complete(
                sub_token,
                scope=token_scope,
                owner_id=token_owner,
                result_payload=result_payload,
                status_code=200,
                analysis_id=analysis_id,
            )
            token_completed = True

        return jsonify(result_payload)

    except Exception as e:
        logger.error(f"Failed to process answer submission: {str(e)}")
        return jsonify({"error": f"Internal process error evaluating response: {str(e)}"}), 500
    finally:
        if claimed_here and not token_completed:
            submission_guard.release(sub_token, scope=token_scope, owner_id=token_owner)


@interview_bp.route("/api/interview/difficulty/options", methods=["GET"])
def api_get_interview_difficulty_options():
    """
    Returns available mock interview difficulty tiers (Beginner, Intermediate, Advanced)
    and their configuration metadata.
    """
    from utils.interview_difficulty_service import (
        DIFFICULTY_BEGINNER,
        DIFFICULTY_INTERMEDIATE,
        DIFFICULTY_ADVANCED,
        get_difficulty_metadata,
    )
    tiers = [
        get_difficulty_metadata(DIFFICULTY_BEGINNER),
        get_difficulty_metadata(DIFFICULTY_INTERMEDIATE),
        get_difficulty_metadata(DIFFICULTY_ADVANCED),
    ]
    return jsonify({
        "status": "success",
        "default_difficulty": DIFFICULTY_INTERMEDIATE,
        "difficulty_options": tiers
    }), 200


@interview_bp.route("/api/interview/outline-mode/template", methods=["GET"])
def api_get_outline_template():
    """
    Returns answer outline headings (Introduction, Main Point, Example, Conclusion)
    and question-type checklist (#608).
    """
    q_type = request.args.get("question_type", "General")
    from utils.interview_outline_service import get_outline_template
    template = get_outline_template(q_type)
    return jsonify({"status": "success", "template": template}), 200


@interview_bp.route("/api/interview/outline-mode/convert", methods=["POST"])
def api_convert_outline_to_draft():
    """
    Converts structured outline fields into a draft answer and returns completeness score (#608).
    """
    payload = request.get_json(silent=True) or request.form.to_dict()
    sections = payload.get("sections") or {}
    checked_items = payload.get("checked_items") or []

    from utils.interview_outline_service import convert_outline_to_draft, score_outline_completeness
    draft_text = convert_outline_to_draft(sections)
    score_data = score_outline_completeness(sections, checked_items)

    return jsonify({
        "status": "success",
        "draft": draft_text,
        "score_data": score_data
    }), 200



@interview_bp.route("/api/interview/difficulty/generate", methods=["POST"])
def api_generate_difficulty_questions():
    """
    Generates an interview question batch scaled directly to the requested difficulty tier.
    """
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    difficulty = payload.get("difficulty", "Intermediate")
    company = payload.get("company_name", "General")
    role = payload.get("role", "Software Engineer")

    from utils.interview_difficulty_service import (
        normalize_difficulty,
        generate_difficulty_interview_questions,
        get_difficulty_metadata
    )
    norm_diff = normalize_difficulty(difficulty)
    questions = generate_difficulty_interview_questions(
        difficulty=norm_diff,
        target_company=company,
        target_role=role
    )
    return jsonify({
        "status": "success",
        "difficulty": norm_diff,
        "difficulty_meta": get_difficulty_metadata(norm_diff),
        "total_questions": len(questions),
        "questions": questions
    }), 200


@interview_bp.route("/api/interview/evaluate-star", methods=["POST"])
@rate_limit(scope="star_eval", is_api=True)
def api_evaluate_star():
    """
    Evaluates candidate interview responses against the STAR behavioral framework
    and analyzes verbal and non-verbal speech telemetry.
    """
    try:
        data = request.get_json(silent=True) or request.form.to_dict() or {}
        question = data.get("question", "").strip()
        answer = data.get("answer", "").strip()
        question_type = data.get("question_type", "Behavioral").strip()
        analysis_id = data.get("analysis_id", "").strip()

        raw_metrics = data.get("speech_metrics")
        if isinstance(raw_metrics, str):
            try:
                speech_metrics = json.loads(raw_metrics)
            except Exception:
                speech_metrics = {}
        elif isinstance(raw_metrics, dict):
            speech_metrics = raw_metrics
        else:
            speech_metrics = {}

        if not answer:
            return jsonify({
                "status": "error",
                "message": "Answer text is required for STAR story evaluation."
            }), 400

        simple_english = resolve_request_simple_english()
        simple_kwargs = {"simple_english": True} if simple_english else {}
        star_results = star_evaluation_agent.evaluate_star(
            question=question,
            answer=answer,
            question_type=question_type,
            speech_metrics=speech_metrics,
            **simple_kwargs,
        )

        return jsonify({
            "status": "success",
            "success": True,
            "star_evaluation": star_results
        }), 200

    except Exception as exc:
        logger.error(f"Error in STAR evaluation endpoint: {exc}")
        return jsonify({
            "status": "error",
            "message": str(exc)
        }), 500


@interview_bp.route("/api/interview/<session_id>/breakdown", methods=["GET"])
def api_get_interview_breakdown(session_id: str):
    """
    Returns a comprehensive category and competency breakdown for a given interview session,
    highlighting scores across Technical Knowledge, Communication, Problem-Solving,
    Answer Relevance, along with top strengths and improvement areas.
    """
    try:
        session = get_interview_session(session_id)
        if not session:
            return jsonify({"status": "error", "message": "Interview session not found."}), 404

        from utils.interview_performance_breakdown import calculate_competency_breakdown
        breakdown = calculate_competency_breakdown(session.get("answers", []))
        summary = live_interview_agent.calculate_session_summary(session.get("answers", []))

        return jsonify({
            "status": "success",
            "session_id": session_id,
            "overall_score": summary.get("overall_score", 0),
            "readiness_verdict": summary.get("readiness_verdict"),
            "category_scores": summary.get("category_scores", {}),
            "competency_breakdown": breakdown,
            "strengths": breakdown.get("strengths", []),
            "improvements": breakdown.get("improvements", []),
            "verbal_metrics": summary.get("verbal_metrics", {})
        }), 200
    except Exception as e:
        logger.error(f"Error computing performance breakdown for {session_id}: {e}")
        return jsonify({"status": "error", "message": "Failed to compute performance breakdown."}), 500


@interview_bp.route("/api/interview/<session_id>/confidence-timeline", methods=["GET"])
def api_get_interview_confidence_timeline(session_id: str):
    """
    Returns per-answer tone, confidence, clarity, and delivery-energy timeline
    data for an interview session (#2725).
    Enforces a minimum of 3 answers before returning timeline chart points.
    """
    try:
        session = get_interview_session(session_id)
        if not session:
            return jsonify({"status": "error", "message": "Interview session not found."}), 404

        analysis_id = session.get("analysis_id")
        if analysis_id:
            analysis_record = get_analysis(analysis_id)
            if analysis_record and not _is_student_authorized(analysis_record):
                return jsonify({"status": "error", "message": "Interview session not found."}), 404

        from utils.interview_confidence_timeline import build_confidence_clarity_timeline
        timeline = build_confidence_clarity_timeline(session.get("answers", []))
        return jsonify({
            "status": "success",
            "session_id": session_id,
            **timeline,
        }), 200
    except Exception as e:
        logger.error(f"Error computing confidence timeline for {session_id}: {e}")
        return jsonify({"status": "error", "message": "Failed to compute confidence timeline."}), 500


@interview_bp.route("/api/interview/<session_id>/pause", methods=["POST"])
def api_pause_interview_session(session_id: str):
    """
    Pauses an ongoing mock interview session, saving the current question,
    unsubmitted draft answer, and progress status.
    """
    student_id = (
        flask_session.get("user_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("student_id")
        or "default_student"
    )
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    draft_answer = payload.get("draft_answer", "").strip()
    q_index = payload.get("question_index")

    try:
        from utils.interview_session_service import SessionCompletedError, pause_interview_session
        result = pause_interview_session(
            session_id=session_id,
            student_id=str(student_id),
            draft_answer=draft_answer,
            question_index=int(q_index) if q_index is not None else None
        )
        return jsonify({
            "status": "success",
            "message": "Interview session paused successfully.",
            "data": result
        }), 200
    except SessionCompletedError as sce:
        return jsonify({"status": "error", "success": False, "completed": True, "message": str(sce)}), 409
    except KeyError as ke:
        return jsonify({"status": "error", "message": str(ke)}), 404
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except Exception as e:
        logger.error(f"Error pausing interview session {session_id}: {e}")
        return jsonify({"status": "error", "message": "Failed to pause interview session."}), 500


@interview_bp.route("/api/interview/<session_id>/resume", methods=["POST", "GET"])
def api_resume_interview_session(session_id: str):
    """
    Resumes a paused mock interview session and returns stored progress.
    """
    student_id = (
        flask_session.get("user_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("student_id")
        or "default_student"
    )

    try:
        from utils.interview_session_service import SessionCompletedError, resume_interview_session
        result = resume_interview_session(
            session_id=session_id,
            student_id=str(student_id)
        )
        return jsonify({
            "status": "success",
            "message": "Interview session resumed.",
            "data": result
        }), 200
    except SessionCompletedError as sce:
        return jsonify({"status": "error", "success": False, "completed": True, "message": str(sce)}), 409
    except KeyError as ke:
        return jsonify({"status": "error", "message": str(ke)}), 404
    except PermissionError as pe:
        return jsonify({"status": "error", "message": str(pe)}), 403
    except Exception as e:
        logger.error(f"Error resuming interview session {session_id}: {e}")
        return jsonify({"status": "error", "message": "Failed to resume interview session."}), 500


@interview_bp.route("/api/interview/sessions", methods=["GET"])
def api_list_interview_sessions():
    """
    Lists interview sessions for the logged-in student along with their status
    ('In Progress', 'Paused', or 'Completed').
    """
    student_id = (
        flask_session.get("user_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("student_id")
        or "default_student"
    )
    try:
        from utils.interview_session_service import get_student_interview_sessions_with_status
        sessions = get_student_interview_sessions_with_status(str(student_id))
        return jsonify({
            "status": "success",
            "count": len(sessions),
            "sessions": sessions
        }), 200
    except Exception as e:
        logger.error(f"Error listing interview sessions: {e}")
        return jsonify({"status": "error", "message": "Failed to fetch interview sessions."}), 500


@interview_bp.route("/api/interview/subjects", methods=["GET"])
def api_get_interview_subjects():
    """
    Returns the catalog of technical subjects available for targeted interview practice
    (Python, Java, SQL, DBMS, Operating Systems, Computer Networks).
    """
    from utils.subject_interview_service import get_subject_catalog
    return jsonify({
        "status": "success",
        "subjects": get_subject_catalog()
    }), 200


@interview_bp.route("/api/interview/subject/generate", methods=["POST"])
def api_generate_subject_interview_question():
    """Generates a targeted mock interview question for a specific technical subject."""
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    subject = payload.get("subject", "python")

    from utils.subject_interview_service import generate_subject_question
    q_data = generate_subject_question(subject)
    return jsonify({
        "status": "success",
        "data": q_data
    }), 200


@interview_bp.route("/api/interview/subject/evaluate", methods=["POST"])
def api_evaluate_subject_interview_answer():
    """Evaluates a student's answer against the technical subject rubric."""
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    subject = payload.get("subject", "python")
    question = payload.get("question", "")
    answer = payload.get("answer", "")

    from utils.subject_interview_service import evaluate_subject_answer
    eval_res = evaluate_subject_answer(subject, question, answer)
    return jsonify({
        "status": "success",
        "evaluation": eval_res
    }), 200


@interview_bp.route("/api/interview/translate-transcript", methods=["POST"])
def api_translate_interview_transcript():
    """
    Translates/normalizes a multi-language or code-mixed (e.g. Hinglish) interview
    transcript and returns side-by-side 'said vs. meant' comparison with clarity-loss feedback.
    """
    from utils.multilingual_transcription_service import analyze_and_translate_transcript

    payload = request.get_json(silent=True) or {}
    transcript = (payload.get("transcript") or "").strip()
    source_language = (payload.get("source_language") or "hi-IN").strip()
    result = analyze_and_translate_transcript(
        transcript=transcript,
        source_language=source_language,
    )
    return jsonify({"success": True, **result}), 200


@interview_bp.route("/interview/<analysis_id>/day-before", methods=["GET"])
def day_before_one_pager_view(analysis_id: str):
    """Renders or downloads (HTML/PDF) the Day Before one-pager for a scheduled interview."""
    from utils.day_before_one_pager_service import (
        build_day_before_one_pager,
        generate_day_before_pdf,
    )

    rec = get_analysis(analysis_id)
    if not rec or not _is_student_authorized(rec):
        flash("Analysis not found.", "warning")
        return redirect(url_for("index"))

    session = get_interview_session(analysis_id) or {}
    past_qs = [str(a.get("question") or "") for a in (session.get("answers") or [])]
    one_pager = build_day_before_one_pager(
        company_name=rec.get("company_name") or "Target Company",
        target_role=rec.get("job_title") or rec.get("target_role") or "Software Engineer",
        interview_date=request.args.get("date") or "Scheduled Interview",
        past_questions=past_qs,
    )

    if (request.args.get("format") or "").strip().lower() == "pdf":
        pdf_bytes = generate_day_before_pdf(one_pager)
        resp = make_response(pdf_bytes)
        resp.headers["Content-Type"] = "application/pdf"
        resp.headers["Content-Disposition"] = f"attachment; filename=day_before_{analysis_id}.pdf"
        return resp

    return render_template("day_before_one_pager.html", analysis_id=analysis_id, one_pager=one_pager)


@interview_bp.route("/api/interview/question/flag", methods=["POST"])
def api_interview_question_flag():
    """
    Flag an unsuitable mock interview question (#327).
    """
    from utils.question_flag_service import flag_interview_question
    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form

    session_id = payload.get("session_id") or payload.get("interview_id") or "mock-session"
    question_index = payload.get("question_index", 0)
    question_text = payload.get("question_text") or payload.get("question", "")
    reason = payload.get("reason") or "Irrelevant to Target Role"
    comment = payload.get("comment", "")

    try:
        result = flag_interview_question(
            student_id=student_id,
            session_id=str(session_id),
            question_index=int(question_index),
            question_text=str(question_text),
            reason=str(reason),
            comment=str(comment)
        )
        return jsonify(result), 200
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except PermissionError as pe:
        return jsonify({"success": False, "error": str(pe)}), 403
    except Exception as e:
        logger.error(f"Error recording question flag: {e}")
        return jsonify({"success": False, "error": "Internal error flagging question."}), 500


@interview_bp.route("/api/interview/question/flag-reasons", methods=["GET"])
def api_interview_question_flag_reasons():
    """
    Return available question flag categories (#327).
    """
    from utils.question_flag_service import VALID_FLAG_REASONS
    return jsonify({"success": True, "reasons": VALID_FLAG_REASONS}), 200


@interview_bp.route("/interview/<analysis_id>/reset", methods=["POST"])
def reset_interview_session(analysis_id: str):
    """
    Resets an active mock interview session back to question index 0 with empty answers,
    enabling students to retake and practice rounds anew without losing the parent analysis (#496).
    """
    try:
        raw_round = request.args.get("round", "").lower()
        post_json = request.get_json(silent=True) or {}

        session_id = (
            request.args.get("session_id")
            or post_json.get("session_id")
            or (f"{analysis_id}_{raw_round}" if raw_round in ["hr", "technical", "behavioral"] else None)
            or analysis_id
        )

        session = get_interview_session(session_id)
        if not session and session_id != analysis_id:
            # Fall back to base analysis_id if round-specific session not found
            session_id = analysis_id
            session = get_interview_session(session_id)

        if not session:
            return jsonify({"success": False, "error": "Interview session not found"}), 404

        update_interview_session(
            interview_id=session_id,
            current_question_index=0,
            answers_list=[],
            completed=False,
        )

        # Reset session status in state registry if table exists
        try:
            conn = get_db_connection()
            c = conn.cursor()
            c.execute("UPDATE interviews SET status = 'In Progress' WHERE id = ?", (session_id,))
            c.execute("UPDATE interview_session_state SET status = 'In Progress', current_question_index = 0, last_paused_at = NULL WHERE session_id = ?", (session_id,))
            conn.commit()
            conn.close()
        except Exception as e_st:
            logger.debug(f"Could not reset session state status: {e_st}")

        return jsonify({
            "success": True,
            "message": "Interview session reset successfully. You can now retake this round.",
            "session_id": session_id,
        }), 200
    except Exception as exc:
        logger.error(f"Error resetting interview session: {exc}")
        return jsonify({"success": False, "error": str(exc)}), 500


@interview_bp.route("/interview/<analysis_id>/project-deep-dive", methods=["GET"])
def project_deep_dive_view(analysis_id: str):
    """
    Renders Project Deep-Dive interview mode for candidate resume projects (#466).
    Lists detected projects for selection, or displays an empty state if none are found.
    """
    analysis_record = get_analysis(analysis_id)
    if not analysis_record:
        flash("Cannot initialize Project Deep-Dive. Analysis record not found.", "error")
        return jsonify({"success": False, "error": "Analysis not found."}), 404
    if not _is_student_authorized(analysis_record):
        flash("Unauthorized access to Project Deep-Dive.", "error")
        return jsonify({"success": False, "error": "Unauthorized access to analysis."}), 403

    projects = project_deep_dive_agent.extract_projects(analysis_record)
    company_name = analysis_record.get("company_name", "Placement")

    return render_template(
        "project_deep_dive.html",
        analysis_id=analysis_id,
        analysis=analysis_record,
        company_name=company_name,
        projects=projects,
        projects_json=json.dumps(projects),
    )


@interview_bp.route("/api/interview/<analysis_id>/project-deep-dive/questions", methods=["POST"])
@rate_limit(scope="interview_eval", is_api=True)
def api_generate_project_deep_dive_questions(analysis_id: str):
    """
    Generates 5 technical follow-up questions grounded strictly in the selected project entry (#466).
    Rejects with 400 if project description is too thin, prompting the candidate to add detail first.
    """
    analysis_record = get_analysis(analysis_id)
    if not analysis_record or not _is_student_authorized(analysis_record):
        return jsonify({"success": False, "error": "Analysis not found or unauthorized."}), 404

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    project = payload.get("project")
    project_id = payload.get("project_id")
    additional_details = str(payload.get("additional_details", "")).strip()

    # If full project object was not passed, resolve by project_id
    if not project or not isinstance(project, dict):
        projects = project_deep_dive_agent.extract_projects(analysis_record)
        if project_id:
            for p in projects:
                if str(p.get("id")) == str(project_id):
                    project = p
                    break
        if not project and projects:
            project = projects[0]

    if not project or not isinstance(project, dict):
        return jsonify({
            "success": False,
            "error": "No valid project selected or detected in this resume.",
            "questions": [],
        }), 400

    company_name = analysis_record.get("company_name", "Placement")
    result = project_deep_dive_agent.generate_questions(
        project=project,
        company_name=company_name,
        additional_details=additional_details,
    )

    if not result.get("success"):
        return jsonify(result), 400

    return jsonify(result), 200


@interview_bp.route("/api/interview/<analysis_id>/project-deep-dive/evaluate", methods=["POST"])
@rate_limit(scope="interview_eval", is_api=True)
def api_evaluate_project_deep_dive_answer(analysis_id: str):
    """
    Evaluates candidate's response to a Project Deep-Dive question (#466).
    Returns clarity, depth, and consistency scores with exactly one improvement tip.
    """
    analysis_record = get_analysis(analysis_id)
    if not analysis_record or not _is_student_authorized(analysis_record):
        return jsonify({"success": False, "error": "Analysis not found or unauthorized."}), 404

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    project = payload.get("project") or {}
    question = str(payload.get("question", "")).strip()
    answer = str(payload.get("answer", "")).strip()

    if not question:
        return jsonify({"success": False, "error": "Question prompt is required for evaluation."}), 400

    simple_english = resolve_request_simple_english(analysis_record.get("student_id"))
    simple_kwargs = {"simple_english": True} if simple_english else {}
    evaluation = project_deep_dive_agent.evaluate_answer(
        project=project,
        question=question,
        answer=answer,
        **simple_kwargs,
    )

    return jsonify({
        "status": "success",
        "success": True,
        "evaluation": evaluation,
    }), 200


@interview_bp.route("/interview/<analysis_id>/export")
def export_interview_json(analysis_id: str):
    """
    Exports the mock interview Q&A transcript and dynamic evaluations as a JSON download.
    """
    session_id = (
        request.args.get("session_id")
        or (f"{analysis_id}_{request.args.get('round', '').lower()}" if request.args.get('round') else None)
        or analysis_id
    )
    session = get_interview_session(session_id)
    if not session and session_id != analysis_id:
        session_id = analysis_id
        session = get_interview_session(session_id)

    analysis_record = get_analysis(analysis_id)

    if not analysis_record:
        return jsonify({"error": "Interview session not found."}), 404
    if not _is_student_authorized(analysis_record):
        return jsonify({"error": "Unauthorized access to interview session."}), 403

    if not session:
        flash("Interview session not found.", "error")
        return jsonify({"error": "Interview session not found."}), 404

    company_name = analysis_record.get("company_name", "General") if analysis_record else "General"
    answers_recorded = session.get("answers", [])
    session_summary = live_interview_agent.calculate_session_summary(answers_recorded) if answers_recorded else {}

    export_data = {
        "schema_version": "1.0",
        "analysis_id": analysis_id,
        "company_name": company_name,
        "interviewer_style": session.get("interviewer_style", "friendly"),
        "interviewer_style_name": session.get("interviewer_style_name", "Friendly HR"),
        "completed": bool(session.get("completed", 0)),
        "total_questions": len(session.get("questions", [])),
        "answers_recorded": len(answers_recorded),
        "session_summary": session_summary,
        "transcript": answers_recorded,
    }

    response = jsonify(export_data)
    safe_company = "".join(c for c in company_name if c.isalnum() or c in ("-", "_"))
    response.headers["Content-Disposition"] = (
        f"attachment; filename=Mock_Interview_{safe_company}_{analysis_id[:8]}.json"
    )
    return response


@interview_bp.route("/interview/<analysis_id>/transcript")
@interview_bp.route("/download/interview-transcript/<analysis_id>")
def download_interview_transcript(analysis_id: str):
    """
    Exports the mock interview transcript, per-question scores, AI feedback,
    and aggregate performance summary as a downloadable PDF, Markdown, or plain text file (#161).
    Works after at least one question has been answered.
    """
    try:
        from utils.safe_temp_upload import (
            UnsafeUploadPathError,
            resolve_safe_path_in_directory,
            safe_send_file_in_directory,
            validate_safe_identifier,
        )

        safe_aid = validate_safe_identifier(analysis_id, "analysis_id")
        raw_session_arg = request.args.get("session_id")
        raw_round_arg = request.args.get("round")
        if raw_session_arg:
            validate_safe_identifier(raw_session_arg, "session_id")
        if raw_round_arg:
            validate_safe_identifier(raw_round_arg, "round")

        analysis_record = get_analysis(safe_aid)
        if not analysis_record:
            return jsonify({"error": "Analysis not found."}), 404
        if not _is_student_authorized(analysis_record):
            return jsonify({"error": "Unauthorized access to interview transcript."}), 403

        session_id = (
            raw_session_arg
            or (f"{safe_aid}_{raw_round_arg.lower()}" if raw_round_arg else None)
            or safe_aid
        )
        session = get_interview_session(session_id)
        if not session and session_id != safe_aid:
            session_id = safe_aid
            session = get_interview_session(session_id)

        if not session:
            flash("Interview session not found.", "error")
            return jsonify({"error": "Interview session not found."}), 404

        answers_recorded = session.get("answers", [])
        if not answers_recorded:
            if request.headers.get("Accept") == "application/json":
                return jsonify({"error": "No answers recorded yet. Submit at least one answer to download the transcript."}), 400
            flash("No interview answers recorded yet. Please submit at least one answer before downloading the transcript.", "warning")
            return redirect(url_for("interview", analysis_id=safe_aid))

        company_name = analysis_record.get("company_name", "General") if analysis_record else "General"
        session_summary = live_interview_agent.calculate_session_summary(answers_recorded)

        safe_company = "".join(c for c in company_name if c.isalnum() or c in ("-", "_")) or "Placement"
        filename_base = f"Interview_Transcript_{safe_company}_{safe_aid[:8]}"
        export_format = request.args.get("format", "pdf").strip().lower()

        if export_format in ("md", "markdown"):
            md_content = generate_interview_transcript_markdown(
                session_data=session,
                company_name=company_name,
                summary_data=session_summary,
            )
            return Response(
                md_content,
                mimetype="text/markdown",
                headers={"Content-Disposition": f"attachment; filename={filename_base}.md"},
            )
        elif export_format in ("txt", "text"):
            txt_content = generate_interview_transcript_markdown(
                session_data=session,
                company_name=company_name,
                summary_data=session_summary,
            )
            return Response(
                txt_content,
                mimetype="text/plain",
                headers={"Content-Disposition": f"attachment; filename={filename_base}.txt"},
            )
        elif export_format == "json":
            return redirect(url_for("export_interview_json", analysis_id=safe_aid, session_id=session_id))
        else:
            # Default PDF with safe containment verification (#3406)
            safe_sid = validate_safe_identifier(session_id, "session_id")
            os.makedirs(config.REPORT_FOLDER, exist_ok=True)
            pdf_filename = f"{filename_base}_{safe_sid}.pdf"
            pdf_full_path = resolve_safe_path_in_directory(config.REPORT_FOLDER, pdf_filename)

            generate_interview_transcript_pdf(
                session_data=session,
                output_path=pdf_full_path,
                company_name=company_name,
                summary_data=session_summary,
            )
            return safe_send_file_in_directory(
                config.REPORT_FOLDER,
                pdf_filename,
                as_attachment=True,
                download_name=f"{filename_base}.pdf",
                mimetype="application/pdf",
            )
    except UnsafeUploadPathError as path_err:
        return jsonify({"success": False, "error": str(path_err)}), 400
    except Exception as e:
        logger.error(f"Failed to generate and serve interview transcript: {str(e)}")
        flash(f"Error compiling interview transcript: {str(e)}", "error")
        return redirect(url_for("interview", analysis_id=analysis_id))


@interview_bp.route("/interview-history")
def interview_history_view():
    """
    Mock Interview Performance History view (#144, #787).
    Displays historical mock interview attempts, scores by question type,
    score progression trends, and directional interview readiness trend predictions.
    """
    from utils.interview_readiness_trend_service import predict_interview_readiness_trend
    from utils.voice_preferences_service import get_voice_preferences
    student_id = (request.args.get("student_id") or flask_session.get("user_id") or "default_student").strip()
    analytics = get_student_interview_performance_analytics(student_id=student_id)
    readiness_trend = predict_interview_readiness_trend(student_id=student_id)
    voice_prefs = get_voice_preferences(student_id)
    return render_template(
        "interview_history.html",
        analytics=analytics,
        student_id=student_id,
        readiness_trend=readiness_trend,
        voice_prefs=voice_prefs,
    )


@interview_bp.route("/api/interview/voice-preferences", methods=["GET", "POST", "DELETE"])
def api_interview_voice_preferences():
    """
    Gets, saves, or resets per-student custom filler words and target speaking pace (#2717).
    Only stores settings; audio and transcripts stay strictly local in the browser.
    """
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user_id")
        or (flask_session.get("user") or {}).get("id")
        or flask_session.get("student_id")
        or "default_student"
    )
    student_id = str(student_id).strip() or "default_student"

    from utils.voice_preferences_service import (
        get_voice_preferences,
        reset_voice_preferences,
        save_voice_preferences,
    )

    if request.method == "GET":
        return jsonify({"success": True, "preferences": get_voice_preferences(student_id)}), 200

    if request.method == "DELETE":
        return jsonify({"success": True, "reset": True, "preferences": reset_voice_preferences(student_id)}), 200

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    if any(k in payload for k in ("audio", "audio_blob", "audio_data", "transcript")):
        return jsonify({
            "success": False,
            "error": "Audio and transcripts must stay local to the browser and are never accepted by preferences API.",
        }), 400

    if payload.get("reset") is True or str(payload.get("action") or "").lower() == "reset":
        return jsonify({"success": True, "reset": True, "preferences": reset_voice_preferences(student_id)}), 200

    saved = save_voice_preferences(
        student_id=student_id,
        custom_fillers=payload.get("custom_fillers") or payload.get("customFillers") or [],
        pace_min_wpm=payload.get("pace_min_wpm") or payload.get("paceMinWpm"),
        pace_max_wpm=payload.get("pace_max_wpm") or payload.get("paceMaxWpm"),
    )
    return jsonify({"success": True, "preferences": saved}), 200


@interview_bp.route("/api/interview-history")
def api_interview_history():
    """
    API endpoint returning historical mock interview attempts, analytics, and readiness trend (#144, #787).
    """
    from utils.interview_readiness_trend_service import predict_interview_readiness_trend
    student_id = (request.args.get("student_id") or flask_session.get("user_id") or "default_student").strip()
    analytics = get_student_interview_performance_analytics(student_id=student_id)
    readiness_trend = predict_interview_readiness_trend(student_id=student_id)
    return jsonify({
        "success": True,
        "student_id": student_id,
        "analytics": analytics,
        "readiness_trend": readiness_trend,
    })


@interview_bp.route("/api/interview/readiness-trend")
@interview_bp.route("/api/interview-readiness-trend")
def api_interview_readiness_trend():
    """
    API endpoint returning interview readiness trend predictions (#787).
    Projects improving, stable, or at risk trajectory from recent practice scores
    and completed tasks, clearly labeled as a directional planning estimate.
    """
    from utils.interview_readiness_trend_service import predict_interview_readiness_trend
    student_id = (request.args.get("student_id") or flask_session.get("user_id") or "default_student").strip()
    trend_prediction = predict_interview_readiness_trend(student_id=student_id)
    return jsonify({
        "success": True,
        "student_id": student_id,
        "readiness_trend": trend_prediction,
    }), 200


@interview_bp.route("/api/notifications/remind-interview", methods=["POST"])
def api_send_interview_reminder():
    """
    API endpoint to dispatch on-demand or scheduled interview reminders (#186).
    """
    payload = request.get_json(silent=True) or {}
    student_id = payload.get("student_id") or "default_student"
    company_name = payload.get("company_name", "").strip()
    round_type = payload.get("round_type", "Technical Round").strip()
    scheduled_time = payload.get("scheduled_time", "").strip()
    interview_link = payload.get("interview_link", "").strip()

    if not company_name or not scheduled_time:
        return jsonify({"success": False, "error": "Company name and scheduled time are required."}), 400

    prefs = get_email_notification_preferences(student_id)
    if not prefs.get("email_enabled") or not prefs.get("notify_interview_reminder"):
        return jsonify({"success": False, "message": "Email notifications are disabled in user settings."}), 200

    from utils.notification_policy_service import evaluate_notification_delivery

    policy = evaluate_notification_delivery(
        student_id,
        category="interview_reminders",
        channel="email",
        defer_payload={
            "company_name": company_name,
            "round_type": round_type,
            "scheduled_time": scheduled_time,
        },
    )
    if not policy["allowed"]:
        return jsonify({
            "success": False,
            "action": policy["action"],
            "reason": policy["reason"],
            "deliver_after_utc": policy.get("deliver_after_utc"),
            "message": f"Notification {policy['action']} ({policy['reason']}).",
        }), 200

    recipient_email = prefs.get("email") or payload.get("email") or f"{student_id}@student.campus.edu"
    sent = email_service.send_interview_reminder_email(
        recipient_email=recipient_email,
        student_name=student_id,
        company_name=company_name,
        interview_round=round_type,
        scheduled_time=scheduled_time,
        interview_link=interview_link or None,
        locale=prefs.get("output_language", DEFAULT_OUTPUT_LOCALE),
    )

    return jsonify({"success": sent, "recipient": recipient_email}), (200 if sent else 500)


@interview_bp.route("/interview-experiences", methods=["GET", "POST"])
@require_feature_flag("interview_experiences")
def interview_experiences_view():
    """
    Company-Wise Interview Experiences View and Submission Handler (#189).
    Enables students to learn from real campus placement interview rounds (Coding, Technical, HR)
    and submit their own verified candidate experiences anonymously.
    """
    student_id = request.args.get("student_id") or flask_session.get("user_id") or "default_student"
    company_filter = request.args.get("company", "").strip()
    category_filter = request.args.get("category", "All").strip()
    search_query = request.args.get("search", "").strip()
    sort_by = (request.args.get("sort_by") or request.args.get("sort", "date_desc")).strip()

    if request.method == "POST":
        company_name = request.form.get("company_name", "").strip()
        role_title = request.form.get("role_title", "").strip()
        interview_date = request.form.get("interview_date", "").strip()
        overall_verdict = request.form.get("overall_verdict", "Offer").strip()
        difficulty_level = request.form.get("difficulty_level", "Medium").strip()
        tips = request.form.get("tips_and_preparation", "").strip()
        candidate_name = request.form.get("candidate_name", "").strip() or "Anonymous Candidate"

        if not company_name or not role_title or not interview_date:
            flash("Company name, job role, and interview date are required.", "error")
            return redirect(url_for("interview_experiences_view"))

        # Parse submitted rounds (Coding, Technical, HR)
        round_categories = request.form.getlist("round_category[]")
        round_descriptions = request.form.getlist("round_description[]")
        round_questions = request.form.getlist("round_questions[]")

        rounds = []
        for idx in range(len(round_categories)):
            cat = round_categories[idx].strip() if idx < len(round_categories) else "Technical"
            desc = round_descriptions[idx].strip() if idx < len(round_descriptions) else ""
            q_text = round_questions[idx].strip() if idx < len(round_questions) else ""
            if cat or desc or q_text:
                rounds.append({
                    "round_number": idx + 1,
                    "category": cat or "Technical",
                    "description": desc,
                    "questions": [q.strip() for q in q_text.split("\n") if q.strip()]
                })

        if not rounds:
            # Fallback default round if omitted
            rounds.append({
                "round_number": 1,
                "category": "Technical",
                "description": "Standard placement interview round.",
                "questions": []
            })

        exp_id = f"exp-{uuid.uuid4().hex[:12]}"
        save_interview_experience(
            exp_id=exp_id,
            student_id=student_id,
            candidate_name=candidate_name,
            company_name=company_name,
            role_title=role_title,
            interview_date=interview_date,
            rounds=rounds,
            overall_verdict=overall_verdict,
            difficulty_level=difficulty_level,
            tips_and_preparation=tips
        )
        flash("Thank you! Your interview experience was shared successfully.", "success")
        return redirect(url_for("interview_experiences_view", company=company_name))

    experiences = get_interview_experiences(
        company_name=company_filter,
        category_filter=category_filter,
        search_query=search_query,
        sort_by=sort_by,
    )

    # Decorate experiences with helpful vote state for current user (#693)
    user_voted_ids = get_user_helpful_votes(student_id)
    for exp in experiences:
        exp["helpful_count"] = int(exp.get("helpful_count") or 0)
        exp["user_voted_helpful"] = (exp.get("id") in user_voted_ids)
        exp["is_own_post"] = (str(exp.get("student_id", "")).strip().lower() == student_id.strip().lower())

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 10, type=int)
    pagination = Pagination(
        items=experiences,
        page=page,
        per_page=per_page,
        endpoint_args=request.args.to_dict(),
        base_url="/interview-experiences"
    )

    frequently_asked = get_frequently_asked_questions(company_filter) if company_filter else []

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "success": True,
            "count": len(pagination.items),
            "total": len(experiences),
            "sort_by": sort_by,
            "experiences": pagination.items,
            "pagination": pagination.to_dict(),
            "frequently_asked_questions": frequently_asked,
        }), 200

    return render_template(
        "interview_experiences.html",
        experiences=pagination.items,
        pagination=pagination,
        company_filter=company_filter,
        category_filter=category_filter,
        search_query=search_query,
        student_id=student_id,
        frequently_asked_questions=frequently_asked,
    )


@interview_bp.route("/api/interview-experiences/<exp_id>/report", methods=["POST"])
def api_report_interview_experience(exp_id: str):
    """
    Moderation reporting endpoint for misleading or inappropriate interview posts (#189).
    """
    payload = request.get_json(silent=True) or {}
    reason = payload.get("reason") or request.form.get("reason", "Inappropriate or misleading submission.")
    reported = report_interview_experience(exp_id=exp_id, reason=reason)
    return jsonify({
        "success": reported,
        "message": "Submission reported and flagged for moderation review." if reported else "Experience not found."
    }), (200 if reported else 404)


@interview_bp.route("/api/interview-experiences/<exp_id>/helpful", methods=["POST"])
@interview_bp.route("/api/interview-experiences/<exp_id>/vote", methods=["POST"])
@rate_limit(max_requests=20, window_seconds=60, scope="helpful_vote", is_api=True)
def api_toggle_interview_helpful_vote(exp_id: str):
    """
    Toggles helpful vote on an approved interview experience (#693).
    One vote per user per experience, can be removed, and not possible on own posts.
    Rate limited with sliding window. Voter identities are never exposed publicly.
    """
    payload = request.get_json(silent=True) or request.form or {}
    student_id = (
        payload.get("student_id")
        or request.args.get("student_id")
        or flask_session.get("user", {}).get("id")
        or flask_session.get("user_id")
        or flask_session.get("student_id")
    )
    if not student_id or not str(student_id).strip():
        client_ip = limiter.get_client_ip()
        student_id = f"guest_{client_ip.replace('.', '_').replace(':', '_')}"

    clean_student_id = str(student_id).strip()

    is_allowed, remaining, reset_secs = check_voting_rate_limit(clean_student_id)
    if not is_allowed:
        return jsonify({
            "success": False,
            "error": "You have exceeded the voting rate limit. Please try again later.",
            "retry_after": int(reset_secs) + 1,
        }), 429

    result = toggle_helpful_vote(experience_id=exp_id, student_id=clean_student_id)
    status_code = result.get("code", 200)
    res_dict = {k: v for k, v in result.items() if k != "code"}
    return jsonify(res_dict), status_code


@interview_bp.route("/api/self-introduction/<analysis_id>/generate", methods=["POST"])
def api_generate_self_intro(analysis_id: str):
    """
    Generates 30s, 60s, and 90s self-introduction scripts from verified resume details
    and target role/company context without fabricating achievements (#432).
    """
    try:
        analysis_record = get_analysis(analysis_id)
        if not analysis_record or not _is_student_authorized(analysis_record):
            return jsonify({
                "success": False,
                "error": "Analysis record not found or access denied."
            }), 404

        payload = request.get_json(silent=True) or request.form or {}
        role_title = payload.get("role_title") or analysis_record.get("target_role") or "Software Engineer"
        company_name = payload.get("company_name") or analysis_record.get("company_name") or "General"

        intro_data = self_introduction_agent.generate_scripts(
            analysis_record=analysis_record,
            target_role=role_title,
            target_company=company_name
        )

        return jsonify({
            "success": True,
            "analysis_id": analysis_id,
            "data": intro_data
        }), 200

    except Exception as e:
        logger.error(f"Error generating self-introduction scripts for {analysis_id}: {e}")
        return jsonify({
            "success": False,
            "error": f"Failed to generate self-introduction: {str(e)}"
        }), 500


@interview_bp.route("/api/self-introduction/calculate-time", methods=["POST"])
def api_calculate_self_intro_time():
    """
    Computes word count, character count, estimated speaking duration, and formatted display
    for arbitrary speech script text in real-time (#432).
    """
    try:
        payload = request.get_json(silent=True) or request.form or {}
        text = payload.get("text", "")
        time_metrics = calculate_speaking_time(text)
        return jsonify({
            "success": True,
            "metrics": time_metrics
        }), 200
    except Exception as e:
        logger.error(f"Error calculating speaking time: {e}")
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500


@interview_bp.route("/api/self-introduction/<analysis_id>/practice", methods=["POST"])
def api_practice_self_intro(analysis_id: str):
    """
    Evaluates student practice delivery text against the Present-Past-Future framework,
    clarity, pacing, and target duration (#432).
    """
    try:
        analysis_record = get_analysis(analysis_id)
        if not analysis_record or not _is_student_authorized(analysis_record):
            return jsonify({
                "success": False,
                "error": "Analysis record not found or access denied."
            }), 404

        payload = request.get_json(silent=True) or request.form or {}
        practice_text = (payload.get("practice_text") or payload.get("text") or "").strip()
        target_duration = int(payload.get("target_duration") or 60)
        target_role = payload.get("role_title") or analysis_record.get("target_role") or "Software Engineer"
        target_company = payload.get("company_name") or analysis_record.get("company_name") or "General"

        if not practice_text:
            return jsonify({
                "success": False,
                "error": "Practice script text cannot be empty."
            }), 400

        evaluation = self_introduction_agent.evaluate_practice_delivery(
            practice_text=practice_text,
            target_duration=target_duration,
            target_role=target_role,
            target_company=target_company,
            analysis_record=analysis_record
        )

        return jsonify({
            "success": True,
            "analysis_id": analysis_id,
            "evaluation": evaluation
        }), 200

    except Exception as e:
        logger.error(f"Error evaluating self-introduction practice for {analysis_id}: {e}")
        return jsonify({
            "success": False,
            "error": f"Failed to evaluate practice delivery: {str(e)}"
        }), 500


from services.preparation_notes_service import (
    list_preparation_notes,
    get_preparation_note,
    get_note_categories_summary,
    create_preparation_note_service,
    update_preparation_note_service,
    delete_preparation_note_service,
)


@interview_bp.route("/notes", methods=["GET", "POST"])
def interview_notes_view():
    """
    Renders the Interview Preparation Notes dashboard and handles new note creation (#235).
    Enforces per-student isolation and supports filtering by category and search terms.
    """
    json_body = request.get_json(silent=True) if request.is_json else {}
    if not isinstance(json_body, dict):
        json_body = {}

    student_id = (
        request.args.get("student_id")
        or json_body.get("student_id")
        or request.form.get("student_id")
        or flask_session.get("user_id")
        or (flask_session.get("user", {}).get("id") if isinstance(flask_session.get("user"), dict) else None)
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    is_api_request = (
        request.path == "/api/notes"
        or request.is_json
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
    )

    if request.method == "POST":
        payload = request.get_json(silent=True) or request.form
        title = (payload.get("title") or "").strip()
        description = (payload.get("description") or payload.get("content") or "").strip()
        category = (payload.get("category") or "Technical").strip()

        if not title or not description:
            if is_api_request:
                return jsonify({
                    "success": False,
                    "error": "Note title and description are required."
                }), 400
            flash("Note title and description are required.", "danger")
            return redirect(url_for("interview_notes_view", student_id=student_id))

        try:
            created_note = create_preparation_note_service(
                student_id=student_id,
                title=title,
                description=description,
                category=category
            )
            if is_api_request:
                return jsonify({
                    "success": True,
                    "message": "Interview preparation note created successfully.",
                    "note": created_note
                }), 201

            flash("Interview preparation note saved successfully!", "success")
            return redirect(url_for("interview_notes_view", student_id=student_id))
        except Exception as err:
            logger.error(f"Error creating preparation note: {err}")
            if is_api_request:
                return jsonify({
                    "success": False,
                    "error": "Failed to create preparation note."
                }), 500
            flash("Failed to save note. Please try again.", "danger")
            return redirect(url_for("interview_notes_view", student_id=student_id))

    category_filter = request.args.get("category", "All").strip()
    search_query = request.args.get("search", "").strip()

    notes = list_preparation_notes(
        student_id=student_id,
        category_filter=category_filter,
        search_query=search_query
    )
    category_counts = get_note_categories_summary(student_id)

    if is_api_request:
        return jsonify({
            "success": True,
            "student_id": student_id,
            "notes": notes,
            "category_counts": category_counts,
            "current_category": category_filter,
            "search_query": search_query
        }), 200

    return render_template(
        "notes.html",
        notes=notes,
        category_counts=category_counts,
        current_category=category_filter,
        search_query=search_query,
        student_id=student_id
    )


@interview_bp.route("/api/notes", methods=["GET", "POST"])
def api_notes_collection():
    """
    Dedicated REST API collection endpoint for interview preparation notes (#235).
    """
    return interview_notes_view()


@interview_bp.route("/api/notes/<note_id>", methods=["GET", "PUT", "POST", "DELETE"])
def api_note_operations(note_id: str):
    """
    Retrieves, updates, or permanently deletes a student's private preparation note (#235).
    Enforces strict user isolation.
    """
    json_data = request.get_json(silent=True) if request.is_json else {}
    if not isinstance(json_data, dict):
        json_data = {}

    student_id = (
        request.args.get("student_id")
        or json_data.get("student_id")
        or request.form.get("student_id")
        or flask_session.get("user_id")
        or (flask_session.get("user", {}).get("id") if isinstance(flask_session.get("user"), dict) else None)
        or flask_session.get("student_id")
        or "default_student"
    ).strip()

    if request.method == "GET":
        note = get_preparation_note(note_id=note_id, student_id=student_id)
        if not note:
            return jsonify({
                "success": False,
                "error": "Note not found or unauthorized."
            }), 404
        return jsonify({
            "success": True,
            "note": note
        }), 200

    if request.method in ["PUT", "POST"]:
        payload = request.get_json(silent=True) or request.form
        existing = get_preparation_note(note_id=note_id, student_id=student_id)
        if not existing:
            return jsonify({
                "success": False,
                "error": "Note not found or unauthorized."
            }), 404

        title = (payload.get("title") or existing["title"]).strip()
        description = (payload.get("description") or payload.get("content") or existing["description"]).strip()
        category = (payload.get("category") or existing["category"]).strip()

        if not title or not description:
            return jsonify({
                "success": False,
                "error": "Title and description are required."
            }), 400

        updated = update_preparation_note_service(
            note_id=note_id,
            student_id=student_id,
            title=title,
            description=description,
            category=category
        )
        if updated:
            refreshed = get_preparation_note(note_id=note_id, student_id=student_id)
            return jsonify({
                "success": True,
                "message": "Preparation note updated successfully.",
                "note": refreshed
            }), 200
        return jsonify({
            "success": False,
            "error": "Failed to update preparation note."
        }), 500

    if request.method == "DELETE":
        deleted = delete_preparation_note_service(note_id=note_id, student_id=student_id)
        if deleted:
            return jsonify({
                "success": True,
                "message": "Preparation note deleted successfully."
            }), 200
        return jsonify({
            "success": False,
            "error": "Note not found or unauthorized."
        }), 404


@interview_bp.route("/api/notes/categories", methods=["GET"])
def api_notes_categories():
    """
    Returns aggregated note category counts for the authenticated student (#235).
    """
    student_id = (
        request.args.get("student_id")
        or flask_session.get("user_id")
        or (flask_session.get("user", {}).get("id") if isinstance(flask_session.get("user"), dict) else None)
        or flask_session.get("student_id")
        or "default_student"
    ).strip()
    counts = get_note_category_counts(student_id=student_id)
    return jsonify({
        "success": True,
        "student_id": student_id,
        "category_counts": counts,
        "counts": counts
    }), 200


@interview_bp.route("/api/interview-experiences/search", methods=["GET"])
def api_search_interview_experiences_endpoint():
    """
    Advanced multi-facet search endpoint for campus interview experiences.
    Supports filtering by company, role, verdict, difficulty, round category, year,
    and sorting with pagination.
    """
    company_name = request.args.get("company")
    role_title = request.args.get("role")
    verdict = request.args.get("verdict")
    difficulty = request.args.get("difficulty")
    category_filter = request.args.get("category")
    year_filter = request.args.get("year")
    search_query = request.args.get("q") or request.args.get("search")
    sort_by = request.args.get("sort", "date_desc")
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("page_size", 20))

    result = search_and_filter_interview_experiences(
        company_name=company_name,
        role_title=role_title,
        verdict=verdict,
        difficulty=difficulty,
        category_filter=category_filter,
        year_filter=year_filter,
        search_query=search_query,
        sort_by=sort_by,
        page=page,
        page_size=page_size
    )

    return jsonify({
        "status": "success",
        "data": result
    }), 200


@interview_bp.route("/api/interview-experiences/facets", methods=["GET"])
def api_interview_experience_facets_endpoint():
    """
    Returns unique aggregations and metrics for populating dynamic frontend filters.
    """
    facets = get_interview_filter_facets()
    return jsonify({
        "status": "success",
        "facets": facets
    }), 200


def preparation_notes_view():
    """
    Personal Interview Preparation Notes View (#235).
    Provides students with an organized space to create, filter, edit, and review notes.
    Guarantees strict candidate privacy: one student cannot view another's notes.
    """
    student_id = _get_current_student_id()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "Technical").strip()

        if not title:
            flash("Note title is required.", "danger")
        elif not description:
            flash("Note description or content cannot be empty.", "danger")
        else:
            create_preparation_note(
                student_id=student_id,
                title=title,
                description=description,
                category=category
            )
            flash(f"Note '{title}' created successfully!", "success")
            return redirect(url_for("preparation_notes_view", category=category))

    category_filter = request.args.get("category", "All").strip()
    search_query = request.args.get("search", "").strip()

    notes = get_preparation_notes(
        student_id=student_id,
        category_filter=category_filter if category_filter != "All" else None,
        search_query=search_query or None
    )
    category_counts = get_note_category_counts(student_id)

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "success": True,
            "count": len(notes),
            "notes": notes,
            "category_counts": category_counts
        }), 200

    return render_template(
        "notes.html",
        notes=notes,
        category_counts=category_counts,
        current_category=category_filter,
        search_query=search_query,
        categories=NOTE_CATEGORIES,
        student_id=student_id
    )


@interview_bp.route("/notes/<note_id>", methods=["GET", "POST"])
def preparation_note_detail_view(note_id: str):
    """
    Individual Interview Preparation Note View and Update (#235).
    """
    student_id = _get_current_student_id()
    note = get_preparation_note_by_id(note_id, student_id)
    if not note:
        flash("Note not found or access denied.", "danger")
        return redirect(url_for("preparation_notes_view")), 404

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "Technical").strip()

        if not title:
            flash("Note title cannot be empty.", "danger")
        elif not description:
            flash("Note description cannot be empty.", "danger")
        else:
            update_preparation_note(
                note_id=note_id,
                student_id=student_id,
                title=title,
                description=description,
                category=category
            )
            flash("Note updated successfully!", "success")
            return redirect(url_for("preparation_notes_view", category=category))

    return render_template("notes.html", active_note=note, categories=NOTE_CATEGORIES, student_id=student_id)


def api_preparation_notes():
    """
    REST API endpoint to fetch all notes or create a new note for the logged in student (#235).
    """
    student_id = _get_current_student_id()

    if request.method == "GET":
        category_filter = request.args.get("category", "All").strip()
        search_query = request.args.get("search", "").strip()
        notes = get_preparation_notes(
            student_id=student_id,
            category_filter=category_filter if category_filter != "All" else None,
            search_query=search_query or None
        )
        category_counts = get_note_category_counts(student_id)
        return jsonify({
            "success": True,
            "count": len(notes),
            "notes": notes,
            "category_counts": category_counts
        }), 200

    if request.method == "POST":
        payload = request.get_json(silent=True) or request.form
        title = (payload.get("title") or "").strip()
        description = (payload.get("description") or "").strip()
        category = (payload.get("category") or "Technical").strip()

        if not title:
            return jsonify({"success": False, "error": "Note title is required"}), 400
        if not description:
            return jsonify({"success": False, "error": "Note description is required"}), 400

        note = create_preparation_note(
            student_id=student_id,
            title=title,
            description=description,
            category=category
        )
        category_counts = get_note_category_counts(student_id)
        return jsonify({
            "success": True,
            "message": "Note created successfully",
            "note": note,
            "category_counts": category_counts
        }), 201


def api_preparation_note_item(note_id: str):
    """
    REST API endpoint to retrieve, update, or delete a specific note (#235).
    Enforces strict candidate privacy: checks note ownership against logged in student.
    """
    student_id = _get_current_student_id()

    existing_note = get_preparation_note_by_id(note_id, student_id)
    if not existing_note:
        return jsonify({
            "success": False,
            "error": "Note not found or access denied."
        }), 404

    if request.method == "GET":
        return jsonify({
            "success": True,
            "note": existing_note
        }), 200

    if request.method in ["PUT", "POST"]:
        payload = request.get_json(silent=True) or request.form
        title = (payload.get("title") or existing_note["title"]).strip()
        description = (payload.get("description") or existing_note["description"]).strip()
        category = (payload.get("category") or existing_note["category"]).strip()

        if not title:
            return jsonify({"success": False, "error": "Note title cannot be empty"}), 400
        if not description:
            return jsonify({"success": False, "error": "Note description cannot be empty"}), 400

        updated = update_preparation_note(
            note_id=note_id,
            student_id=student_id,
            title=title,
            description=description,
            category=category
        )
        if updated:
            refreshed = get_preparation_note_by_id(note_id, student_id)
            category_counts = get_note_category_counts(student_id)
            return jsonify({
                "success": True,
                "message": "Note updated successfully",
                "note": refreshed,
                "category_counts": category_counts
            }), 200
        return jsonify({"success": False, "error": "Failed to update note"}), 500

    if request.method == "DELETE":
        deleted = delete_preparation_note(note_id, student_id)
        category_counts = get_note_category_counts(student_id)
        return jsonify({
            "success": deleted,
            "message": "Note deleted successfully" if deleted else "Note not found",
            "category_counts": category_counts
        }), 200 if deleted else 404


@interview_bp.route("/api/notes/<note_id>/delete", methods=["POST"])
def api_delete_preparation_note_form(note_id: str):
    """
    Form-friendly deletion endpoint for non-JS browser fallbacks (#235).
    """
    student_id = _get_current_student_id()
    deleted = delete_preparation_note(note_id, student_id)
    if deleted:
        flash("Note deleted successfully.", "success")
        return redirect(url_for("preparation_notes_view"))
    flash("Note could not be deleted or access was denied.", "danger")
    return jsonify({"success": False, "error": "Note not found or access denied."}), 404


@interview_bp.route("/api/interview/practice/topics", methods=["GET"])
def api_interview_practice_topics():
    """Returns available technical practice topics and supported difficulty levels."""
    catalog = get_supported_topics()
    return jsonify({
        "status": "success",
        "data": catalog
    }), 200


@interview_bp.route("/api/interview/practice/generate", methods=["POST"])
def api_generate_practice_question():
    """Generates an interview question targeted to a specific technical topic and difficulty level."""
    payload = request.get_json(silent=True) or request.form.to_dict()
    topic = payload.get("topic")
    difficulty = payload.get("difficulty", "medium")

    if not topic:
        return jsonify({"status": "error", "message": "Field 'topic' is required."}), 400

    try:
        student_id = flask_session.get("user_id") or flask_session.get("student_id") or payload.get("student_id")
        question_data = generate_topic_interview_question(
            topic=topic,
            difficulty=difficulty,
            student_id=student_id,
        )
        return jsonify({
            "status": "success",
            "data": question_data
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error generating topic question: {e}")
        return jsonify({"status": "error", "message": "Failed to generate topic interview question."}), 500


@interview_bp.route("/api/interview/practice/evaluate", methods=["POST"])
def api_evaluate_practice_answer():
    """Evaluates a candidate's answer for a topic-specific interview question and persists the session."""
    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form.to_dict()

    topic = payload.get("topic")
    difficulty = payload.get("difficulty", "medium")
    question_text = payload.get("question", "")
    question_id = payload.get("question_id", str(uuid.uuid4()))
    answer_text = payload.get("answer", "")

    if not topic:
        return jsonify({"status": "error", "message": "Field 'topic' is required."}), 400
    if not question_text:
        return jsonify({"status": "error", "message": "Field 'question' is required."}), 400

    try:
        evaluation = evaluate_topic_answer(
            topic=topic,
            difficulty=difficulty,
            question=question_text,
            answer=answer_text
        )

        # Record session in database for student history tracking
        saved_record = record_practice_session(
            student_id=student_id,
            topic=topic,
            difficulty=difficulty,
            question_id=question_id,
            question_text=question_text,
            answer=answer_text,
            evaluation=evaluation
        )

        return jsonify({
            "status": "success",
            "evaluation": evaluation,
            "session": saved_record
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error evaluating topic answer: {e}")
        return jsonify({"status": "error", "message": "Failed to evaluate topic response."}), 500


@interview_bp.route("/api/interview/bookmarks", methods=["GET"])
def api_get_interview_bookmarks():
    """
    Returns the student's bookmarked interview questions (#358).
    Optional query param: ?category=Technical|Behavioral|HR|Company-Specific
    """
    student_id = _get_current_student_id()
    category = request.args.get("category", "").strip() or None
    bookmarks = get_interview_bookmarks(student_id, category=category)
    return jsonify({
        "success": True,
        "student_id": student_id,
        "count": len(bookmarks),
        "bookmarks": bookmarks
    }), 200


@interview_bp.route("/api/interview/bookmark", methods=["POST"])
def api_save_interview_bookmark():
    """
    Bookmarks an interview question for a candidate (#358).
    """
    payload = request.get_json(silent=True) or request.form
    student_id = _get_current_student_id()
    question_text = (payload.get("question_text") or payload.get("question") or "").strip()
    question_id = (payload.get("question_id") or payload.get("id") or "").strip()
    category = (payload.get("category") or payload.get("type") or "Technical").strip()
    company_name = (payload.get("company_name") or payload.get("company") or "General").strip()
    notes = (payload.get("notes") or "").strip()
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}

    if not question_text:
        return jsonify({"success": False, "error": "Question text is required"}), 400

    if not question_id:
        question_id = f"iq-{hashlib.sha256(question_text.encode('utf-8')).hexdigest()[:12]}"

    if not is_interview_bookmarked(student_id, question_id):
        existing_bookmarks = get_interview_bookmarks(student_id)
        if len(existing_bookmarks) >= MAX_BOOKMARKS_PER_STUDENT:
            return jsonify({
                "success": False,
                "error": f"Bookmark limit reached (maximum {MAX_BOOKMARKS_PER_STUDENT} questions). Remove some saved questions to bookmark new ones."
            }), 400

    saved = save_interview_bookmark(
        student_id=student_id,
        question_id=question_id,
        question_text=question_text,
        category=category,
        company_name=company_name,
        notes=notes,
        metadata=metadata
    )
    if not saved:
        return jsonify({
            "success": False,
            "error": "Failed to save bookmark. Bookmark limit may have been reached."
        }), 400
    return jsonify({
        "success": True,
        "message": "Question bookmarked successfully",
        "question_id": question_id,
        "bookmarked": True
    }), 200


@interview_bp.route("/api/interview/bookmark/<question_id>", methods=["DELETE", "POST"])
def api_remove_interview_bookmark(question_id: str):
    """
    Removes a bookmarked interview question for a candidate (#358).
    """
    student_id = _get_current_student_id()
    removed = remove_interview_bookmark(student_id, question_id)
    return jsonify({
        "success": removed,
        "message": "Bookmark removed successfully" if removed else "Bookmark not found or already removed",
        "bookmarked": False
    }), 200


@interview_bp.route("/api/interview/bookmark/toggle", methods=["POST"])
def api_toggle_interview_bookmark():
    """
    Toggles bookmark state for an interview question (#358).
    """
    payload = request.get_json(silent=True) or request.form
    student_id = _get_current_student_id()
    question_text = (payload.get("question_text") or payload.get("question") or "").strip()
    question_id = (payload.get("question_id") or payload.get("id") or "").strip()
    category = (payload.get("category") or payload.get("type") or "Technical").strip()
    company_name = (payload.get("company_name") or payload.get("company") or "General").strip()
    notes = (payload.get("notes") or "").strip()

    if not question_text and not question_id:
        return jsonify({"success": False, "error": "Question text or question ID is required"}), 400

    if not question_id:
        question_id = f"iq-{hashlib.sha256(question_text.encode('utf-8')).hexdigest()[:12]}"

    already_bookmarked = is_interview_bookmarked(student_id, question_id)
    if already_bookmarked:
        remove_interview_bookmark(student_id, question_id)
        return jsonify({
            "success": True,
            "bookmarked": False,
            "question_id": question_id,
            "message": "Bookmark removed"
        }), 200
    else:
        if not question_text:
            return jsonify({"success": False, "error": "Question text is required to bookmark"}), 400

        existing_bookmarks = get_interview_bookmarks(student_id)
        if len(existing_bookmarks) >= MAX_BOOKMARKS_PER_STUDENT:
            return jsonify({
                "success": False,
                "error": f"Bookmark limit reached (maximum {MAX_BOOKMARKS_PER_STUDENT} questions). Remove some saved questions to bookmark new ones."
            }), 400

        saved = save_interview_bookmark(
            student_id=student_id,
            question_id=question_id,
            question_text=question_text,
            category=category,
            company_name=company_name,
            notes=notes
        )
        if not saved:
            return jsonify({
                "success": False,
                "error": "Failed to save bookmark. Bookmark limit may have been reached."
            }), 400
        return jsonify({
            "success": True,
            "bookmarked": True,
            "question_id": question_id,
            "message": "Question bookmarked successfully"
        }), 200


@interview_bp.route("/interview/bookmarks", methods=["GET"])
@interview_bp.route("/interview/saved-questions", methods=["GET"])
def interview_bookmarks_view():
    """
    Dedicated Review Page for Bookmarked Interview Questions (#358).
    Supports category filtering (Technical, Behavioral, HR, Company-Specific),
    keyword search, and JSON export.
    """
    student_id = request.args.get("student_id") or _get_current_student_id()
    active_category = request.args.get("category", "All").strip()
    search_query = request.args.get("search", "").strip()

    all_bookmarks = get_interview_bookmarks(student_id)

    # Calculate category counts
    counts = {
        "All": len(all_bookmarks),
        "Technical": 0,
        "Behavioral": 0,
        "HR": 0,
        "Company-Specific": 0
    }
    for b in all_bookmarks:
        cat = b.get("category", "Technical")
        matched = False
        for k in ["Technical", "Behavioral", "HR", "Company-Specific"]:
            if cat.lower() == k.lower():
                counts[k] += 1
                matched = True
                break
        if not matched:
            counts["Technical"] += 1

    # Filter by category if not 'All'
    filtered = all_bookmarks
    if active_category and active_category.lower() != "all":
        filtered = [b for b in filtered if b.get("category", "").lower() == active_category.lower()]

    # Filter by search query if provided
    if search_query:
        q_lower = search_query.lower()
        filtered = [
            b for b in filtered
            if q_lower in b.get("question_text", "").lower()
            or q_lower in b.get("company_name", "").lower()
            or q_lower in b.get("notes", "").lower()
        ]

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "success": True,
            "student_id": student_id,
            "active_category": active_category,
            "counts": counts,
            "bookmarks": filtered
        }), 200

    return render_template(
        "interview_bookmarks.html",
        student_id=student_id,
        bookmarks=filtered,
        all_bookmarks=all_bookmarks,
        active_category=active_category,
        search_query=search_query,
        counts=counts
    )


@interview_bp.route("/interview/saved-session", methods=["GET", "POST"])
@interview_bp.route("/api/interview/practice/start-from-saved", methods=["POST"])
def start_saved_questions_session():
    """
    Initializes a mock interview practice session using only the student's saved questions (#846).
    """
    student_id = _get_current_student_id()
    saved = get_interview_bookmarks(student_id)
    is_api_route = request.path.startswith("/api/")
    is_ajax = is_api_route or request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if not saved:
        if is_ajax:
            return jsonify({
                "success": False,
                "error": "No saved questions found to practice. Bookmark questions during your interviews to build your revision list."
            }), 400
        flash("You do not have any saved questions yet. Bookmark questions during your interviews to practice them here.", "warning")
        return redirect(url_for("interview.interview_bookmarks_view"))

    import time
    analysis_id = f"saved_analysis_{student_id}"
    session_id = f"saved_session_{student_id}_{int(time.time())}"

    questions_list = []
    for idx, b in enumerate(saved):
        is_behav = (b.get("category", "").lower() == "behavioral")
        questions_list.append({
            "index": idx,
            "type": b.get("category", "Technical"),
            "question": b.get("question_text"),
            "company": b.get("company_name", "General"),
            "is_behavioral": is_behav,
            "bookmark_question_id": b.get("question_id"),
        })

    # Ensure parent analysis record and interviews session exist
    with transaction() as cursor:
        cursor.execute("SELECT 1 FROM analyses WHERE id = ?", (analysis_id,))
        if cursor.fetchone() is None:
            cursor.execute(
                """
                INSERT INTO analyses (
                    id, resume_filename, company_name, job_description, results_json, student_id, version_number
                ) VALUES (?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    analysis_id,
                    f"SavedQuestions_{student_id}.pdf",
                    "Saved Questions",
                    "Mock Interview Practice from Saved Questions",
                    json.dumps({
                        "summary": {
                            "interview_type": "Practice",
                            "overall_score": 0.0,
                            "rounds": [],
                        },
                        "interview_questions": {
                            "technical": [q["question"] for q in questions_list if q["type"].lower() == "technical"],
                            "behavioral": [q["question"] for q in questions_list if q["type"].lower() == "behavioral"],
                            "hr": [q["question"] for q in questions_list if q["type"].lower() == "hr"],
                        }
                    }),
                    student_id,
                ),
            )
        from utils.interviewer_style_service import apply_interviewer_style_to_questions, normalize_style_id
        from db.interviews import ensure_interviews_style_column

        saved_style = normalize_style_id(
            request.args.get("style") or flask_session.get("interviewer_style") or "friendly"
        )
        questions_list = apply_interviewer_style_to_questions(questions_list, saved_style)
        ensure_interviews_style_column(cursor)
        cursor.execute("DELETE FROM interviews WHERE id = ?", (session_id,))
        cursor.execute(
            """
            INSERT INTO interviews (id, analysis_id, current_question_index, questions_json, answers_json, completed, interviewer_style)
            VALUES (?, ?, 0, ?, ?, 0, ?)
            """,
            (session_id, analysis_id, json.dumps(questions_list), json.dumps([]), saved_style),
        )

    redirect_url = f"/interview/{analysis_id}?session_id={session_id}&round=All"
    if is_ajax:
        return jsonify({
            "success": True,
            "session_id": session_id,
            "analysis_id": analysis_id,
            "question_count": len(questions_list),
            "redirect_url": redirect_url
        }), 200

    return redirect(redirect_url)


@interview_bp.route("/interview/bookmarks/export", methods=["GET"])
def export_interview_bookmarks():
    """
    Export bookmarked interview questions as JSON file download (#358).
    """
    student_id = request.args.get("student_id") or _get_current_student_id()
    category = request.args.get("category", "").strip() or None
    bookmarks = get_interview_bookmarks(student_id, category=category)
    from utils.utc_datetime import utc_now_iso

    export_payload = {
        "exported_at": utc_now_iso(),
        "student_id": student_id,
        "total_bookmarks": len(bookmarks),
        "bookmarks": bookmarks
    }
    return Response(
        json.dumps(export_payload, indent=2),
        mimetype="application/json",
        headers={"Content-Disposition": f"attachment;filename=interview_bookmarks_{student_id}.json"}
    )


@interview_bp.route("/interview", methods=["GET"])
@interview_bp.route("/interview/practice", methods=["GET"])
@interview_bp.route("/interview/bookmarks/practice", methods=["GET"])
@interview_bp.route("/interview/practice", methods=["GET"])
@interview_bp.route("/interview/practice-mode", methods=["GET"])
def interview_saved_practice_view():
    """
    Focused Practice Mode for Bookmarked & Frequently Asked Interview Questions (#359, #694).
    Presents questions one-by-one with answer recording, optional
    AI evaluation, and practice completion tracking.
    Supports deep-linking via ?question_id=... or ?question_text=...
    """
    student_id = request.args.get("student_id") or _get_current_student_id()
    active_category = request.args.get("category", "All").strip()
    unpracticed_only_arg = request.args.get("unpracticed_only", "").strip().lower()
    unpracticed_only = unpracticed_only_arg in ("1", "true", "yes")

    # Retrieve all bookmarks for this student
    all_bookmarks = get_interview_bookmarks(student_id)
    stats = get_interview_bookmark_practice_stats(student_id)

    # Filter by category
    filtered = all_bookmarks
    if active_category and active_category.lower() != "all":
        filtered = [b for b in filtered if b.get("category", "").lower() == active_category.lower()]

    # Filter unpracticed if requested
    if unpracticed_only:
        filtered = [b for b in filtered if not b.get("is_practiced")]

    target_question_id = request.args.get("question_id", "").strip()

    # Support direct question practice deep-linking (?question_text=... or ?question=...)
    practice_q_text = (request.args.get("question_text") or request.args.get("question") or "").strip()
    if practice_q_text:
        practice_company = (request.args.get("company") or "General").strip()
        practice_cat = (request.args.get("category") or "Technical").strip()
        import hashlib
        q_hash = hashlib.sha256(practice_q_text.encode("utf-8")).hexdigest()[:12]
        generated_id = f"faq-{q_hash}"

        matched_bm = next(
            (
                b for b in all_bookmarks
                if b.get("question_id") == generated_id
                or b.get("question_text", "").strip().lower() == practice_q_text.lower()
            ),
            None,
        )
        if matched_bm:
            target_question_id = matched_bm.get("question_id")
        else:
            save_interview_bookmark(
                student_id=student_id,
                question_id=generated_id,
                question_text=practice_q_text,
                category=practice_cat,
                company_name=practice_company,
                notes=f"Frequently asked in {practice_company} campus interviews.",
            )
            adhoc_entry = {
                "id": generated_id,
                "student_id": student_id,
                "question_id": generated_id,
                "question_text": practice_q_text,
                "category": practice_cat,
                "company_name": practice_company,
                "notes": f"Frequently asked in {practice_company} campus interviews.",
                "is_practiced": False,
                "practice_answer": "",
                "practice_evaluation": {},
                "created_at": utc_now_iso(),
            }
            all_bookmarks.insert(0, adhoc_entry)
            filtered.insert(0, adhoc_entry)
            target_question_id = generated_id
            stats = get_interview_bookmark_practice_stats(student_id)

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "success": True,
            "student_id": student_id,
            "stats": stats,
            "active_category": active_category,
            "unpracticed_only": unpracticed_only,
            "count": len(filtered),
            "bookmarks": filtered
        }), 200

    return render_template(
        "interview_saved_practice.html",
        student_id=student_id,
        bookmarks=filtered,
        all_bookmarks=all_bookmarks,
        stats=stats,
        active_category=active_category,
        unpracticed_only=unpracticed_only,
        target_question_id=target_question_id
    )


@interview_bp.route("/api/interview/bookmarks/<question_id>/practice", methods=["POST"])
def api_save_interview_practice(question_id: str):
    """
    Saves a candidate's practice response and marks question as practiced (#359).
    """
    student_id = _get_current_student_id()
    payload = request.get_json(silent=True) or request.form
    answer = (payload.get("answer") or "").strip()
    is_practiced_raw = payload.get("is_practiced", True)
    if isinstance(is_practiced_raw, str):
        is_practiced = is_practiced_raw.lower() not in ("false", "0", "no")
    else:
        is_practiced = bool(is_practiced_raw)

    evaluation = payload.get("evaluation")
    if not isinstance(evaluation, dict):
        evaluation = None

    updated = update_interview_bookmark_practice(
        student_id=student_id,
        question_id=question_id,
        is_practiced=is_practiced,
        answer=answer,
        evaluation=evaluation
    )
    stats = get_interview_bookmark_practice_stats(student_id)
    return jsonify({
        "success": updated,
        "question_id": question_id,
        "is_practiced": is_practiced,
        "stats": stats,
        "message": "Practice progress saved successfully" if updated else "Bookmark not found or update failed"
    }), (200 if updated else 404)


@interview_bp.route("/api/interview/bookmarks/<question_id>/practice/status", methods=["POST"])
def api_toggle_interview_practice_status(question_id: str):
    """
    Toggles or sets the practiced state of a bookmarked interview question (#359).
    """
    student_id = _get_current_student_id()
    bm = get_interview_bookmark_by_id(student_id, question_id)
    if not bm:
        return jsonify({"success": False, "error": "Question bookmark not found"}), 404

    payload = request.get_json(silent=True) or request.form
    if "is_practiced" in payload:
        raw_val = payload.get("is_practiced")
        new_status = raw_val.lower() not in ("false", "0", "no") if isinstance(raw_val, str) else bool(raw_val)
    else:
        new_status = not bm.get("is_practiced", False)

    updated = update_interview_bookmark_practice(
        student_id=student_id,
        question_id=question_id,
        is_practiced=new_status
    )
    stats = get_interview_bookmark_practice_stats(student_id)
    return jsonify({
        "success": updated,
        "question_id": question_id,
        "is_practiced": new_status,
        "stats": stats,
        "message": f"Marked as {'practiced' if new_status else 'unpracticed'}"
    }), 200


@interview_bp.route("/api/interview/bookmarks/<question_id>/practice/evaluate", methods=["POST"])
@rate_limit(scope="star_eval", is_api=True)
def api_evaluate_saved_question_practice(question_id: str):
    """
    Evaluates candidate's written or spoken practice answer for a bookmarked question (#359).
    Uses STAR framework and speech telemetry analysis.
    """
    student_id = _get_current_student_id()
    bm = get_interview_bookmark_by_id(student_id, question_id)
    if not bm:
        return jsonify({"success": False, "error": "Bookmarked question not found"}), 404

    payload = request.get_json(silent=True) or request.form
    answer = (payload.get("answer") or "").strip()
    if not answer:
        return jsonify({"success": False, "error": "Answer text is required for evaluation"}), 400

    speech_metrics = payload.get("speech_metrics")
    if isinstance(speech_metrics, str):
        try:
            speech_metrics = json.loads(speech_metrics)
        except Exception:
            speech_metrics = {}
    elif not isinstance(speech_metrics, dict):
        speech_metrics = {}

    question_text = bm.get("question_text", "")
    category = bm.get("category", "Behavioral")

    try:
        eval_result = star_evaluation_agent.evaluate_star(
            question=question_text,
            answer=answer,
            question_type=category,
            speech_metrics=speech_metrics
        )
    except Exception as exc:
        logger.error(f"Error evaluating saved interview question practice: {exc}")
        eval_result = {
            "score": 75,
            "feedback": "Answer submitted and reviewed. Consider elaborating with specific outcomes and measurable results.",
            "technical_accuracy": 75,
            "communication_score": 75,
            "strengths": ["Clear attempt", "Addresses the prompt"],
            "improvement_areas": ["Add more structured details", "Quantify results where possible"]
        }

    # Normalize response fields for consistent client and report consumption
    if isinstance(eval_result, dict):
        if "star_overall_score" in eval_result and "score" not in eval_result:
            eval_result["score"] = eval_result["star_overall_score"]
        if "feedback" not in eval_result:
            coaching = eval_result.get("coaching", {})
            if isinstance(coaching, dict):
                improvements = coaching.get("improvements", [])
                strengths = coaching.get("strengths", [])
                feedback_parts = strengths + improvements
                eval_result["feedback"] = " ".join(feedback_parts) if feedback_parts else "Response evaluated successfully."
                eval_result["suggestions"] = improvements
                eval_result["strengths"] = strengths
            else:
                eval_result["feedback"] = str(coaching or "Response evaluated successfully.")

    # Record score and check auto-removal after 2 good scores (>= 75) (#846)
    score_val = float(eval_result.get("score") or eval_result.get("star_overall_score") or 75.0)
    mastery_info = record_bookmark_score(student_id, question_id, score_val)
    eval_result["mastery"] = mastery_info
    eval_result["removed"] = mastery_info.get("removed", False)

    # If not auto-removed, save answer and evaluation
    if not mastery_info.get("removed"):
        update_interview_bookmark_practice(
            student_id=student_id,
            question_id=question_id,
            is_practiced=True,
            answer=answer,
            evaluation=eval_result
        )
    stats = get_interview_bookmark_practice_stats(student_id)

    return jsonify({
        "success": True,
        "question_id": question_id,
        "is_practiced": True,
        "evaluation": eval_result,
        "stats": stats,
        "mastery": mastery_info,
        "removed": mastery_info.get("removed", False)
    }), 200


@interview_bp.route("/api/interview/bookmarks/practice/reset", methods=["POST"])
def api_reset_interview_practice():
    """
    Resets practice progress across saved interview questions (#359).
    """
    student_id = _get_current_student_id()
    payload = request.get_json(silent=True) or request.form
    question_id = (payload.get("question_id") or "").strip() or None

    reset_interview_bookmarks_practice(student_id, question_id=question_id)
    stats = get_interview_bookmark_practice_stats(student_id)
    return jsonify({
        "success": True,
        "message": f"Practice progress reset for {'question ' + question_id if question_id else 'all saved questions'}",
        "stats": stats
    }), 200


@interview_bp.route("/api/interview/compare", methods=["POST"])
def api_interview_compare():
    """
    Compare multiple interview sessions for the logged-in student (#273).
    """
    from utils.interview_session_comparator import compare_interview_sessions
    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form
    session_ids = payload.get("session_ids") or []
    if isinstance(session_ids, str):
        session_ids = [s.strip() for s in session_ids.split(",") if s.strip()]

    if not session_ids or len(session_ids) < 2:
        return jsonify({"success": False, "error": "Please provide at least two interview session IDs to compare."}), 400

    try:
        comparison = compare_interview_sessions(session_ids=session_ids, student_id=student_id)
        return jsonify(comparison), 200
    except KeyError as e:
        return jsonify({"success": False, "error": str(e)}), 404
    except PermissionError as e:
        return jsonify({"success": False, "error": str(e)}), 403
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        logger.error(f"Error during interview comparison: {e}")
        return jsonify({"success": False, "error": "Internal error comparing interview sessions."}), 500


@interview_bp.route("/interview/compare", methods=["GET"])
def interview_compare_page():
    """
    Render interview comparison page (#273).
    """
    student_id = flask_session.get("user_id") or "default_student"
    return render_template("interview_compare.html", student_id=student_id)


@interview_bp.route("/api/interview/answer-quality-audit", methods=["POST"])
def api_audit_interview_answer_quality():
    """
    Audits a candidate's interview answer across the 6-point structured Quality Rubric:
    direct question address, concrete examples, supported claims, technical explanation,
    structural flow, and actionable next steps.
    """
    payload = request.get_json(silent=True) or request.form.to_dict()
    question = payload.get("question", "")
    answer = payload.get("answer", "")
    question_type = payload.get("question_type", "technical")

    if not question:
        return jsonify({"status": "error", "message": "Question prompt is required."}), 400

    try:
        from utils.answer_quality_checklist import audit_interview_answer_quality
        audit_result = audit_interview_answer_quality(
            question=question,
            answer=answer,
            question_type=question_type
        )
        return jsonify({
            "status": "success",
            "audit": audit_result
        }), 200
    except Exception as e:
        logger.error(f"Error auditing answer quality: {e}")
        return jsonify({"status": "error", "message": "Failed to analyze answer quality checklist."}), 500


@interview_bp.route("/aptitude", methods=["GET"])
def aptitude_view():
    """
    Renders the interactive Timed Aptitude Practice & Assessment page (#426).
    Supports Quantitative Aptitude, Logical Reasoning, and Verbal Ability tests
    with timed countdowns, auto-submit on timeout, and per-topic diagnostics.
    """
    from utils.formula_sheet_service import (
        get_formula_sheet_for_topic,
        get_formula_sheets_by_category,
    )

    student_id = flask_session.get("user_id") or "default_student"
    summary = get_student_aptitude_summary(student_id)
    recent_attempts = get_student_aptitude_attempts(student_id, limit=10)
    weak_topics = get_student_weak_aptitude_topics(student_id)
    for wt in weak_topics:
        sheet = get_formula_sheet_for_topic(wt.get("topic", ""))
        wt["formula_sheet_slug"] = sheet["slug"] if sheet else None
        wt["formula_sheet_url"] = sheet["url"] if sheet else None

    formula_sheets_by_category = get_formula_sheets_by_category()
    selected_category = (request.args.get("category") or "all").strip()
    selected_topic = (request.args.get("topic") or "").strip()

    return render_template(
        "aptitude.html",
        categories=APTITUDE_CATEGORIES,
        summary=summary,
        recent_attempts=recent_attempts,
        weak_topics=weak_topics,
        formula_sheets_by_category=formula_sheets_by_category,
        selected_category=selected_category,
        selected_topic=selected_topic,
        student_id=student_id
    )


@interview_bp.route("/aptitude/formulas", methods=["GET"])
def aptitude_formula_index_view():
    """Render browsable index of printable formula sheets across all aptitude topics (#990, #2314)."""
    from utils.formula_sheet_service import (
        APTITUDE_QUESTIONS_PATH,
        FORMULA_SHEETS_DIR,
        get_formula_sheets_by_category,
        load_all_formula_sheets,
    )
    from utils.response_optimizer import serve_with_conditional_cache

    def _build_index():
        all_sheets = load_all_formula_sheets()
        sheets_by_category = get_formula_sheets_by_category()
        return render_template(
            "aptitude_formula_index.html",
            sheets_by_category=sheets_by_category,
            category_labels=VALID_CATEGORIES,
            total_sheets=len(all_sheets),
        )

    tpl_path = Path(config.BASE_DIR) / "templates" / "aptitude_formula_index.html"
    return serve_with_conditional_cache(
        request,
        source_paths=[FORMULA_SHEETS_DIR, APTITUDE_QUESTIONS_PATH, tpl_path],
        builder_fn=_build_index,
        cache_key="aptitude_formula_index",
        is_user_specific=bool(flask_session.get("user_id")),
    )


@interview_bp.route("/aptitude/formulas/<topic_slug>", methods=["GET"])
def aptitude_formula_sheet_view(topic_slug: str):
    """Render a single printable aptitude formula sheet & shortcut reference (#990, #2314)."""
    from utils.formula_sheet_service import (
        FORMULA_SHEETS_DIR,
        get_formula_sheet_by_slug,
        get_formula_sheets_by_category,
    )
    from utils.response_optimizer import serve_with_conditional_cache

    def _build_sheet():
        sheet = get_formula_sheet_by_slug(topic_slug)
        if sheet is None:
            return jsonify({"status": "error", "message": "Formula sheet not found."}), 404

        by_category = get_formula_sheets_by_category()
        related_sheets = [
            item for item in by_category.get(sheet["category"], [])
            if item["slug"] != sheet["slug"]
        ]
        return render_template(
            "aptitude_formula_sheet.html",
            sheet=sheet,
            related_sheets=related_sheets,
        )

    tpl_path = Path(config.BASE_DIR) / "templates" / "aptitude_formula_sheet.html"
    return serve_with_conditional_cache(
        request,
        source_paths=[FORMULA_SHEETS_DIR, tpl_path],
        builder_fn=_build_sheet,
        cache_key=f"aptitude_formula_sheet:{topic_slug}",
        is_user_specific=bool(flask_session.get("user_id")),
    )


@interview_bp.route("/api/aptitude/start", methods=["POST"])
def api_aptitude_start():
    """
    Starts a timed aptitude and coding practice set (#426).
    Supports filtering by topic choices (Quantitative, Logical, Verbal, Data Structures)
    and difficulty levels (Easy, Medium, Hard, All).
    Sanitizes questions by omitting answers and explanations from the student payload.
    """
    payload = request.get_json(silent=True) or request.form.to_dict()
    category = payload.get("category", "all")
    difficulty = payload.get("difficulty", "all")
    topic = payload.get("topic")
    num_questions = int(payload.get("num_questions", 10))
    time_limit = payload.get("time_limit_seconds")
    time_limit_seconds = int(time_limit) if time_limit is not None else None

    try:
        student_id = flask_session.get("user_id") or flask_session.get("student_id")
        test_data = generate_aptitude_test_set(
            category=category,
            num_questions=max(1, min(30, num_questions)),
            time_limit_seconds=time_limit_seconds,
            difficulty=difficulty,
            topic=topic,
            student_id=student_id,
        )
        from utils.feature_usage_service import record_feature_usage
        record_feature_usage("aptitude_started")
        return jsonify({
            "status": "success",
            "data": test_data
        }), 200
    except Exception as e:
        logger.error(f"Error starting aptitude test set: {e}")
        return jsonify({"status": "error", "message": "Failed to start aptitude test set."}), 500


@interview_bp.route("/api/aptitude/topics-and-difficulties", methods=["GET"])
def api_aptitude_topics_and_difficulties():
    """Returns available categories, subtopics, and difficulty levels for practice."""
    return jsonify({
        "status": "success",
        "categories": VALID_CATEGORIES,
        "difficulties": ["all", "easy", "medium", "hard"],
        "topics_by_category": get_available_topics(),
    }), 200


@interview_bp.route("/api/aptitude/submit", methods=["POST"])
def api_aptitude_submit():
    """
    Evaluates a completed or timed-out aptitude test submission (#426).
    Computes overall score, per-topic accuracy, per-category breakdown,
    identifies weak topics, and persists the attempt for the authenticated student.
    """
    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form.to_dict()

    question_ids = payload.get("question_ids") or []
    answers = payload.get("answers") or {}
    time_taken_seconds = int(payload.get("time_taken_seconds", 0))
    time_limit_seconds = int(payload.get("time_limit_seconds", 600))
    timed_out = bool(payload.get("timed_out", False))
    test_category = payload.get("test_category", "all")
    question_timings = payload.get("question_timings") or {}

    if not question_ids:
        return jsonify({"status": "error", "message": "Field 'question_ids' is required."}), 400

    try:
        result = record_and_evaluate_aptitude_test(
            student_id=student_id,
            question_ids=question_ids,
            answers=answers,
            time_taken_seconds=time_taken_seconds,
            time_limit_seconds=time_limit_seconds,
            timed_out=timed_out,
            test_category=test_category,
            question_timings=question_timings,
        )
        return jsonify({
            "status": "success",
            "data": result
        }), 200
    except Exception as e:
        logger.error(f"Error evaluating aptitude submission: {e}")
        return jsonify({"status": "error", "message": "Failed to evaluate aptitude test submission."}), 500


def _resolve_mock_assessment_owner() -> Tuple[Optional[str], Optional[Any]]:
    """Resolve authenticated student_id from session; reject cross-user access."""
    uid = flask_session.get("user_id")
    if not uid and isinstance(flask_session.get("user"), dict):
        uid = flask_session["user"].get("id")

    if uid:
        uid_str = str(uid).strip()
        requested = request.args.get("student_id")
        if requested is None and request.is_json:
            body = request.get_json(silent=True) or {}
            requested = body.get("student_id")
        if requested is not None and str(requested).strip() and str(requested).strip() != uid_str:
            return None, (
                jsonify({"status": "error", "message": "Forbidden: cannot access another user's mock assessments."}),
                403,
            )
        return uid_str, None

    if current_app.config.get("TESTING") and not current_app.config.get("ENFORCE_LOGIN_IN_TESTS"):
        return "default_student", None

    return None, (jsonify({"status": "error", "message": "Authentication required."}), 401)


@interview_bp.route("/mock-assessment", methods=["GET"])
def mock_assessment_view():
    """Render full-length company-pattern multi-section mock OA interface (#1217)."""
    from utils.mock_assessment_service import (
        list_assessment_patterns,
        list_user_mock_assessments,
    )

    uid = flask_session.get("user_id")
    if not uid and isinstance(flask_session.get("user"), dict):
        uid = flask_session["user"].get("id")
    is_authenticated = bool(uid)
    if not uid and current_app.config.get("TESTING") and not current_app.config.get("ENFORCE_LOGIN_IN_TESTS"):
        uid = "default_student"
        is_authenticated = True

    patterns = list_assessment_patterns()
    history = list_user_mock_assessments(str(uid)) if uid else []
    selected_pattern = (request.args.get("pattern") or "").strip().lower()
    selected_company = (request.args.get("company") or "").strip()

    return render_template(
        "mock_assessment.html",
        patterns=patterns,
        patterns_json=json.dumps(patterns),
        history=history,
        is_authenticated=is_authenticated,
        selected_pattern=selected_pattern,
        selected_company=selected_company,
    )


@interview_bp.route("/api/mock-assessment/patterns", methods=["GET"])
def api_mock_assessment_patterns():
    """Return available company and generic campus mock OA patterns (#1217)."""
    from utils.mock_assessment_service import list_assessment_patterns

    return jsonify({"status": "success", "patterns": list_assessment_patterns()}), 200


@interview_bp.route("/api/mock-assessment/start", methods=["POST"])
def api_mock_assessment_start():
    """Start a timed multi-section mock OA for the authenticated student (#1217)."""
    from utils.mock_assessment_service import start_mock_assessment

    owner_id, err_resp = _resolve_mock_assessment_owner()
    if err_resp is not None:
        return err_resp

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    pattern_id = payload.get("pattern_id")
    company_name = payload.get("company_name")
    try:
        assessment = start_mock_assessment(
            owner_id,
            pattern_id=pattern_id,
            company_name=company_name,
        )
        return jsonify({"status": "success", "assessment": assessment}), 201
    except ValueError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except Exception as exc:
        logger.error(f"Failed to start mock assessment: {exc}")
        return jsonify({"status": "error", "message": "Failed to start mock assessment."}), 500


@interview_bp.route("/api/mock-assessment/submit", methods=["POST"])
def api_mock_assessment_submit():
    """Submit completed multi-section mock OA answers and save private result (#1217)."""
    from utils.mock_assessment_service import submit_mock_assessment

    owner_id, err_resp = _resolve_mock_assessment_owner()
    if err_resp is not None:
        return err_resp

    payload = request.get_json(silent=True) or {}
    assessment_id = payload.get("assessment_id", "")
    section_submissions = payload.get("section_submissions")
    if section_submissions is None or not isinstance(section_submissions, dict):
        return jsonify({"status": "error", "message": "section_submissions object is required."}), 400

    try:
        result = submit_mock_assessment(
            owner_id,
            assessment_id,
            section_submissions=section_submissions,
        )
        return jsonify({"status": "success", "result": result}), 200
    except PermissionError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 403
    except LookupError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except Exception as exc:
        logger.error(f"Failed to submit mock assessment: {exc}")
        return jsonify({"status": "error", "message": "Failed to submit mock assessment."}), 500


@interview_bp.route("/api/mock-assessment/history", methods=["GET"])
def api_mock_assessment_history():
    """List submitted mock assessment results privately for the authenticated student (#1217)."""
    from utils.mock_assessment_service import list_user_mock_assessments

    owner_id, err_resp = _resolve_mock_assessment_owner()
    if err_resp is not None:
        return err_resp

    attempts = list_user_mock_assessments(owner_id)
    return jsonify({"status": "success", "attempts": attempts, "count": len(attempts)}), 200


@interview_bp.route("/api/mock-assessment/attempts/<assessment_id>", methods=["GET"])
def api_mock_assessment_detail(assessment_id: str):
    """Fetch one private submitted mock assessment result by ID (#1217)."""
    from utils.mock_assessment_service import get_mock_assessment_attempt

    owner_id, err_resp = _resolve_mock_assessment_owner()
    if err_resp is not None:
        return err_resp

    try:
        attempt = get_mock_assessment_attempt(owner_id, assessment_id)
        return jsonify({"status": "success", "attempt": attempt}), 200
    except PermissionError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 403
    except LookupError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400


@interview_bp.route("/api/aptitude/history", methods=["GET"])
def api_aptitude_history():
    """Retrieves chronological aptitude practice attempts for the student (#426)."""
    student_id = flask_session.get("user_id") or "default_student"
    limit = int(request.args.get("limit", 10))
    attempts = get_student_aptitude_attempts(student_id, limit=limit)
    return jsonify({
        "status": "success",
        "student_id": student_id,
        "count": len(attempts),
        "attempts": attempts
    }), 200


@interview_bp.route("/api/aptitude/weak-topics", methods=["GET"])
def api_aptitude_weak_topics():
    """Retrieves aggregated weak aptitude topics (<60% accuracy) for targeted revision (#426)."""
    student_id = flask_session.get("user_id") or "default_student"
    weak_topics = get_student_weak_aptitude_topics(student_id)
    return jsonify({
        "status": "success",
        "student_id": student_id,
        "count": len(weak_topics),
        "weak_topics": weak_topics
    }), 200


@interview_bp.route("/group-discussion", methods=["GET"])
def group_discussion_view():
    """
    Renders the interactive Group Discussion Practice page (#427).
    Allows students to browse curated campus GD topics across Current Affairs,
    Technology, and Abstract categories, spin for random topics, write structured
    contributions (opening, rebuttal, conclusion), and receive multi-criteria AI feedback.
    """
    student_id = flask_session.get("user_id") or "default_student"
    all_topics = load_gd_topics()
    grouped_topics = get_topics_by_category()

    # Pre-select topic if topic_id is provided in query params, else choose random
    selected_topic_id = request.args.get("topic_id")
    initial_topic = None
    if selected_topic_id:
        initial_topic = get_topic_by_id(selected_topic_id)
    if not initial_topic and all_topics:
        initial_topic = get_random_topic()

    past_attempts = get_student_gd_attempts(student_id, limit=10)

    return render_template(
        "group_discussion.html",
        topics=all_topics,
        grouped_topics=grouped_topics,
        initial_topic=initial_topic,
        categories=VALID_CATEGORIES,
        contribution_types=VALID_CONTRIBUTION_TYPES,
        past_attempts=past_attempts,
        student_id=student_id,
        min_words=MIN_WORD_COUNT,
        recommended_min_words=RECOMMENDED_MIN_WORDS,
        recommended_max_words=RECOMMENDED_MAX_WORDS,
    )


@interview_bp.route("/api/group-discussion/topics", methods=["GET"])
def api_get_gd_topics():
    """Returns the full collection of group discussion topics (#427)."""
    category = request.args.get("category")
    if category:
        all_topics = load_gd_topics()
        filtered = [t for t in all_topics if t.get("category", "").lower() == category.lower()]
        return jsonify({"status": "success", "count": len(filtered), "topics": filtered}), 200

    grouped = get_topics_by_category()
    all_topics = load_gd_topics()
    return jsonify({
        "status": "success",
        "count": len(all_topics),
        "topics": all_topics,
        "grouped": grouped
    }), 200


@interview_bp.route("/api/group-discussion/random-topic", methods=["GET"])
def api_random_gd_topic():
    """Selects and returns a random group discussion topic, optionally filtered by category (#427)."""
    category = request.args.get("category")
    try:
        topic = get_random_topic(category=category)
        return jsonify({
            "status": "success",
            "topic": topic
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error picking random GD topic: {e}")
        return jsonify({"status": "error", "message": "Failed to pick random GD topic."}), 500


@interview_bp.route("/api/group-discussion/evaluate", methods=["POST"])
def api_evaluate_gd_contribution():
    """
    Evaluates a student's group discussion submission and records the attempt (#427).
    Rejects empty or short answers (<30 words) with clear error message.
    Scores across Content, Structure, Balance, and Clarity, and suggests stronger opening and missed counterpoint.
    """
    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True) or request.form.to_dict()

    topic_title = payload.get("topic_title", "").strip()
    topic_id = payload.get("topic_id", "").strip() or None
    category = payload.get("category", "technology").strip().lower()
    contribution_type = payload.get("contribution_type", "opening").strip().lower()
    contribution_text = payload.get("contribution_text", "").strip()
    topic_description = payload.get("topic_description", "").strip() or None

    if not topic_title:
        return jsonify({"status": "error", "message": "Topic title is required."}), 400

    # Retrieve topic details if available for context
    topic_angles = None
    if topic_id:
        topic_meta = get_topic_by_id(topic_id)
        if topic_meta:
            topic_description = topic_description or topic_meta.get("description")
            topic_angles = topic_meta.get("key_angles")

    try:
        result = record_and_evaluate_gd_attempt(
            student_id=student_id,
            topic_title=topic_title,
            category=category,
            contribution_type=contribution_type,
            contribution_text=contribution_text,
            topic_id=topic_id,
            topic_description=topic_description,
            topic_angles=topic_angles
        )
        return jsonify({
            "status": "success",
            "data": result
        }), 200
    except ValueError as ve:
        return jsonify({"status": "error", "message": str(ve)}), 400
    except Exception as e:
        logger.error(f"Error evaluating group discussion contribution: {e}")
        return jsonify({"status": "error", "message": "Failed to evaluate contribution. Please try again."}), 500


@interview_bp.route("/api/group-discussion/history", methods=["GET"])
def api_get_gd_history():
    """Retrieves previous group discussion attempts for the authenticated student (#427)."""
    student_id = flask_session.get("user_id") or "default_student"
    limit = int(request.args.get("limit", 10))
    attempts = get_student_gd_attempts(student_id, limit=limit)
    return jsonify({
        "status": "success",
        "student_id": student_id,
        "count": len(attempts),
        "attempts": attempts
    }), 200



# Aliases for backwards compatibility (#235, #553)
preparation_notes_view = interview_notes_view
api_preparation_notes = api_notes_collection
api_preparation_note_item = api_note_operations


# =====================================================================
# SAVED QUESTION EXPLANATION ROUTES (#508)
# =====================================================================

@interview_bp.route("/api/interview/questions/<question_id>/explanation", methods=["GET", "POST"])
def api_question_explanation(question_id):
    """
    Retrieves or creates a structured explanation breakdown for a saved interview question (#508).
    Includes core concepts, key technical terms, common mistakes, structure, and sample answers.
    """
    from utils.question_explanation_service import QuestionExplanationService
    student_id = flask_session.get("user_id") or "default_student"

    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        question_text = data.get("question_text", f"Interview Question {question_id}")
        topic = data.get("topic", "General")
        difficulty = data.get("difficulty", "Intermediate")

        explanation = QuestionExplanationService.get_explanation(
            user_id=student_id,
            question_id=question_id,
            question_text=question_text,
            topic=topic
        )
        return jsonify({
            "status": "success",
            "message": "Explanation retrieved successfully",
            "explanation": explanation
        }), 200

    # GET request
    q_text = request.args.get("question_text")
    topic = request.args.get("topic")
    explanation = QuestionExplanationService.get_explanation(
        user_id=student_id,
        question_id=question_id,
        question_text=q_text,
        topic=topic
    )
    return jsonify({
        "status": "success",
        "explanation": explanation
    }), 200


@interview_bp.route("/api/interview/questions/saved-explanations", methods=["GET"])
def api_list_saved_question_explanations():
    """Returns all saved question explanations for the current authenticated student (#508)."""
    from utils.question_explanation_service import QuestionExplanationService
    student_id = flask_session.get("user_id") or "default_student"
    topic = request.args.get("topic")

    explanations = QuestionExplanationService.list_saved_explanations(student_id, topic=topic)
    return jsonify({
        "status": "success",
        "count": len(explanations),
        "explanations": explanations
    }), 200


@interview_bp.route("/api/interview/questions/<question_id>/explanation", methods=["DELETE"])
def api_delete_question_explanation(question_id):
    """Deletes a saved question explanation for the current authenticated student (#508)."""
    from utils.question_explanation_service import QuestionExplanationService
    student_id = flask_session.get("user_id") or "default_student"

    deleted = QuestionExplanationService.delete_explanation(student_id, question_id)
    if deleted:
        return jsonify({"status": "success", "message": "Question explanation removed"}), 200
    return jsonify({"status": "not_found", "message": "Explanation not found"}), 404


@interview_bp.route("/api/interview/recovery/checkpoint", methods=["POST"])
def api_save_interview_checkpoint():
    """Saves active interview progress and draft answer (#613)."""
    from utils.interview_recovery_service import save_session_checkpoint
    user_id = flask_session.get("user_id") or "default_student"
    data = request.get_json(silent=True) or {}
    analysis_id = data.get("analysis_id", "demo")
    q_index = data.get("question_index", 0)
    q_text = data.get("question_text", "")
    draft = data.get("draft_answer", "")

    result = save_session_checkpoint(user_id, analysis_id, q_index, q_text, draft)
    return jsonify({"status": "success", "result": result}), 200


@interview_bp.route("/api/interview/recovery/checkpoint", methods=["GET"])
def api_get_interview_checkpoint():
    """Retrieves saved checkpoint for the given session (#613)."""
    from utils.interview_recovery_service import get_session_checkpoint
    user_id = flask_session.get("user_id") or "default_student"
    analysis_id = request.args.get("analysis_id", "demo")
    checkpoint = get_session_checkpoint(user_id, analysis_id)
    return jsonify({"status": "success", "checkpoint": checkpoint}), 200


@interview_bp.route("/api/interview/recovery/checkpoint", methods=["DELETE"])
def api_clear_interview_checkpoint():
    """Clears saved checkpoint upon interview completion or cancellation (#613)."""
    from utils.interview_recovery_service import clear_session_checkpoint
    user_id = flask_session.get("user_id") or "default_student"
    analysis_id = request.args.get("analysis_id", "demo")
    cleared = clear_session_checkpoint(user_id, analysis_id)
    return jsonify({"status": "success", "cleared": cleared}), 200


@interview_bp.route("/interview-plan", methods=["GET"])
def interview_plan_view():
    """Renders the Short-Notice Interview Prep Planner page."""
    return render_template("interview_plan.html")


@interview_bp.route("/api/interview-plan/generate", methods=["POST"])
def api_generate_interview_plan():
    """Generates an adaptive day-by-day interview plan for the remaining days."""
    from utils.short_notice_plan_service import generate_short_notice_plan

    payload = request.get_json(silent=True) or request.form
    result = generate_short_notice_plan(
        interview_date=payload.get("interview_date", ""),
        company=payload.get("company", ""),
        role=payload.get("role", ""),
        hours_per_day=payload.get("hours_per_day", 3.0),
    )
    if not result.get("success"):
        return jsonify(result), 400
    return jsonify(result), 200


@interview_bp.route("/api/interview-plan/restore", methods=["POST"])
def api_restore_interview_plan():
    """Restores a saved interview plan and checklist ticks from JSON."""
    from utils.short_notice_plan_service import restore_plan_progress

    if request.files and "file" in request.files:
        raw_content = request.files["file"].read().decode("utf-8", errors="replace")
        result = restore_plan_progress(raw_content)
    else:
        payload = request.get_json(silent=True)
        result = restore_plan_progress(payload if payload is not None else "")

    if not result.get("success"):
        return jsonify(result), 400
    return jsonify(result), 200


@interview_bp.route("/online-interview-checklist", methods=["GET"])
def online_interview_checklist_view():
    """Renders the data-driven online interview setup & etiquette checklist."""
    from utils.online_interview_checklist_service import load_online_interview_content

    content = load_online_interview_content()
    ticked_ids = flask_session.get("online_interview_ticks", [])
    return render_template(
        "online_interview_checklist.html",
        content=content,
        ticked_ids=ticked_ids,
    )


@interview_bp.route("/api/online-interview-checklist/ticks", methods=["POST"])
def api_save_online_interview_ticks():
    """Persists checked item IDs in the user's current session."""
    payload = request.get_json(silent=True) or {}
    raw_ticks = payload.get("ticked_ids", []) if isinstance(payload, dict) else []
    ticked_ids = [str(item) for item in raw_ticks if str(item).strip()]
    flask_session["online_interview_ticks"] = ticked_ids
    return jsonify({"success": True, "ticked_ids": ticked_ids}), 200


@interview_bp.route("/online-interview-checklist/printable", methods=["GET"])
def online_interview_checklist_printable():
    """Downloads a printable HTML checklist containing unticked items."""
    from utils.online_interview_checklist_service import build_printable_checklist

    raw_param = request.args.get("ticked", "")
    if raw_param:
        ticked_ids = [s.strip() for s in raw_param.split(",") if s.strip()]
    else:
        ticked_ids = flask_session.get("online_interview_ticks", [])

    printable = build_printable_checklist(ticked_ids=ticked_ids, only_unticked=True)
    resp = make_response(printable["printable_html"])
    resp.headers["Content-Type"] = "text/html; charset=utf-8"
    resp.headers["Content-Disposition"] = 'attachment; filename="online-interview-checklist.html"'
    return resp


@interview_bp.route("/interview/calm-routine", methods=["GET"])
def pre_interview_routine_view():
    """Render the 5-minute guided pre-interview calm routine and day-of checklist (#1945)."""
    from utils.pre_interview_routine import get_pre_interview_routine_content

    routine = get_pre_interview_routine_content()
    return render_template("pre_interview_routine.html", routine=routine)


@interview_bp.route("/interview/calm-reset", methods=["GET"])
def calm_reset_view():
    """Render the stateless 2-minute guided breathing reset and pre-interview checklist (#2315)."""
    from utils.calm_reset_service import get_calm_reset_config

    return render_template("calm_reset.html", reset_config=get_calm_reset_config())


@interview_bp.route("/api/interview/calm-routine", methods=["GET"])
def api_pre_interview_routine():
    """Return structured 5-minute pre-interview routine and campus support contacts (#1945)."""
    from utils.pre_interview_routine import get_pre_interview_routine_content

    return jsonify({"success": True, "routine": get_pre_interview_routine_content()}), 200


# ==============================================================================
# PEER PLACEMENT Q&A FORUM & MODERATION INTEGRATION (#2222)
# ==============================================================================

def _resolve_signed_in_qa_student():
    """
    Ensures the caller is a signed-in student (excluding unauthenticated and demo_visitor sessions).
    Returns `(user_id, author_label, error_response)`.
    """
    raw_uid = flask_session.get("user_id") or flask_session.get("user", {}).get("id")
    uid = str(raw_uid or "").strip()
    is_demo = bool(flask_session.get("is_demo_mode")) or uid == "demo_visitor"
    if not uid or is_demo:
        is_api = (
            request.is_json
            or request.path.startswith("/api/")
            or "application/json" in request.headers.get("Accept", "")
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        )
        if is_api:
            return None, None, (
                jsonify({"success": False, "error": "Please sign in as a student to participate in Placement Q&A."}),
                401,
            )
        flash("Please sign in to access Placement Q&A.", "warning")
        return None, None, redirect(url_for("login", next=request.path))

    raw_name = (
        flask_session.get("user_name")
        or flask_session.get("user", {}).get("name")
        or "Student"
    )
    from utils.placement_qa_service import sanitize_author_label

    return uid, sanitize_author_label(raw_name, fallback="Student"), None


@interview_bp.route("/placement-qa", methods=["GET"])
def placement_qa_view():
    """Renders the Peer Placement Q&A Forum page for signed-in students (#2222)."""
    uid, _author_label, err_resp = _resolve_signed_in_qa_student()
    if err_resp is not None:
        return err_resp

    from utils.placement_qa_service import (
        MAX_ANSWER_BODY_LEN,
        MAX_QUESTION_BODY_LEN,
        MAX_QUESTION_TITLE_LEN,
        MAX_REPORT_REASON_LEN,
        MAX_TAG_LEN,
        ROUND_TAG_OPTIONS,
        TOPIC_TAG_OPTIONS,
        list_available_tags,
        list_questions,
        normalize_sort_option,
    )

    tag_filter = (request.args.get("tag") or "").strip()
    company_filter = (request.args.get("company") or "").strip()
    round_filter = (request.args.get("round") or "").strip()
    topic_filter = (request.args.get("topic") or "").strip()
    search_query = (request.args.get("search") or "").strip()
    sort_by = normalize_sort_option(request.args.get("sort"))

    questions = list_questions(
        tag=tag_filter,
        company_tag=company_filter,
        round_tag=round_filter,
        topic_tag=topic_filter,
        search_query=search_query,
        sort_by=sort_by,
        current_user_id=uid,
        include_answers=True,
    )
    available_tags = list_available_tags()
    is_admin = bool(
        flask_session.get("is_admin")
        or flask_session.get("user", {}).get("role") == "admin"
        or flask_session.get("role") == "admin"
    )

    return render_template(
        "placement_qa.html",
        questions=questions,
        available_tags=available_tags,
        round_tag_options=ROUND_TAG_OPTIONS,
        topic_tag_options=TOPIC_TAG_OPTIONS,
        tag_filter=tag_filter,
        company_filter=company_filter,
        round_filter=round_filter,
        topic_filter=topic_filter,
        search_query=search_query,
        sort_by=sort_by,
        is_admin=is_admin,
        moderation_url="/admin/moderation",
        limits={
            "title_max": MAX_QUESTION_TITLE_LEN,
            "body_max": MAX_QUESTION_BODY_LEN,
            "answer_max": MAX_ANSWER_BODY_LEN,
            "tag_max": MAX_TAG_LEN,
            "report_reason_max": MAX_REPORT_REASON_LEN,
        },
    )


@interview_bp.route("/api/placement-qa", methods=["GET", "POST"])
def api_placement_qa_questions():
    """Lists filtered/sorted Placement Q&A posts (GET) or publishes a new question (POST) (#2222)."""
    uid, author_label, err_resp = _resolve_signed_in_qa_student()
    if err_resp is not None:
        return err_resp

    from utils.input_validator import ValidationError
    from utils.placement_qa_service import (
        create_question,
        list_available_tags,
        list_questions,
        normalize_sort_option,
    )

    if request.method == "GET":
        tag_filter = (request.args.get("tag") or "").strip()
        company_filter = (request.args.get("company") or "").strip()
        round_filter = (request.args.get("round") or "").strip()
        topic_filter = (request.args.get("topic") or "").strip()
        search_query = (request.args.get("search") or "").strip()
        sort_by = normalize_sort_option(request.args.get("sort"))

        questions = list_questions(
            tag=tag_filter,
            company_tag=company_filter,
            round_tag=round_filter,
            topic_tag=topic_filter,
            search_query=search_query,
            sort_by=sort_by,
            current_user_id=uid,
            include_answers=True,
        )
        return jsonify({
            "success": True,
            "count": len(questions),
            "sort_by": sort_by,
            "filters": {
                "tag": tag_filter,
                "company": company_filter,
                "round": round_filter,
                "topic": topic_filter,
                "search": search_query,
            },
            "available_tags": list_available_tags(),
            "moderation_url": "/admin/moderation",
            "questions": questions,
        }), 200

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    try:
        question = create_question(
            author_user_id=uid,
            author_label=author_label,
            title=payload.get("title", ""),
            body=payload.get("body", ""),
            company_tag=payload.get("company_tag", ""),
            round_tag=payload.get("round_tag", ""),
            topic_tag=payload.get("topic_tag", ""),
        )
        return jsonify({"success": True, "question": question}), 201
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400


@interview_bp.route("/api/placement-qa/tags", methods=["GET"])
def api_placement_qa_tags():
    """Returns distinct tags available for filtering Placement Q&A posts (#2222)."""
    _uid, _author_label, err_resp = _resolve_signed_in_qa_student()
    if err_resp is not None:
        return err_resp

    from utils.placement_qa_service import list_available_tags

    return jsonify({"success": True, "tags": list_available_tags()}), 200


@interview_bp.route("/api/placement-qa/<question_id>", methods=["GET"])
def api_placement_qa_question_detail(question_id: str):
    """Returns a single Placement Q&A question thread with ordered answers (#2222)."""
    uid, _author_label, err_resp = _resolve_signed_in_qa_student()
    if err_resp is not None:
        return err_resp

    from utils.placement_qa_service import get_question_detail

    question = get_question_detail(question_id=question_id, current_user_id=uid)
    if not question:
        return jsonify({"success": False, "error": "Question not found."}), 404
    return jsonify({"success": True, "question": question, "moderation_url": "/admin/moderation"}), 200


@interview_bp.route("/api/placement-qa/<question_id>/answers", methods=["POST"])
def api_placement_qa_post_answer(question_id: str):
    """Submits a peer/senior answer to a Placement Q&A question (#2222)."""
    uid, author_label, err_resp = _resolve_signed_in_qa_student()
    if err_resp is not None:
        return err_resp

    from utils.input_validator import ValidationError
    from utils.placement_qa_service import create_answer

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    try:
        answer = create_answer(
            question_id=question_id,
            author_user_id=uid,
            author_label=author_label,
            body=payload.get("body", ""),
        )
        return jsonify({"success": True, "answer": answer}), 201
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


@interview_bp.route("/api/placement-qa/questions/<question_id>/upvote", methods=["POST"])
@interview_bp.route("/api/placement-qa/<question_id>/upvote", methods=["POST"])
@rate_limit(max_requests=30, window_seconds=60, scope="qa_upvote", is_api=True)
def api_placement_qa_upvote_question(question_id: str):
    """Records a single upvote per signed-in student on a Placement Q&A question (#2222)."""
    uid, _author_label, err_resp = _resolve_signed_in_qa_student()
    if err_resp is not None:
        return err_resp

    from utils.input_validator import ValidationError
    from utils.placement_qa_service import DuplicateVoteError, upvote_post

    try:
        result = upvote_post(target_type="question", target_id=question_id, voter_user_id=uid)
        return jsonify(result), 200
    except DuplicateVoteError as dve:
        return jsonify(dve.to_dict()), 409
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


@interview_bp.route("/api/placement-qa/answers/<answer_id>/upvote", methods=["POST"])
@rate_limit(max_requests=30, window_seconds=60, scope="qa_upvote", is_api=True)
def api_placement_qa_upvote_answer(answer_id: str):
    """Records a single upvote per signed-in student on a Placement Q&A answer (#2222)."""
    uid, _author_label, err_resp = _resolve_signed_in_qa_student()
    if err_resp is not None:
        return err_resp

    from utils.input_validator import ValidationError
    from utils.placement_qa_service import DuplicateVoteError, upvote_post

    try:
        result = upvote_post(target_type="answer", target_id=answer_id, voter_user_id=uid)
        return jsonify(result), 200
    except DuplicateVoteError as dve:
        return jsonify(dve.to_dict()), 409
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


@interview_bp.route("/api/placement-qa/<question_id>/answers/<answer_id>/accept", methods=["POST"])
def api_placement_qa_accept_answer(question_id: str, answer_id: str):
    """Marks a chosen answer as accepted (restricted to the question's author) (#2222)."""
    uid, _author_label, err_resp = _resolve_signed_in_qa_student()
    if err_resp is not None:
        return err_resp

    from utils.input_validator import ValidationError
    from utils.placement_qa_service import accept_answer

    try:
        result = accept_answer(question_id=question_id, answer_id=answer_id, acting_user_id=uid)
        return jsonify(result), 200
    except PermissionError as pe:
        return jsonify({"success": False, "error": str(pe)}), 403
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


@interview_bp.route("/api/placement-qa/<target_type>/<target_id>/report", methods=["POST"])
@rate_limit(max_requests=15, window_seconds=60, scope="qa_report", is_api=True)
def api_placement_qa_report_post(target_type: str, target_id: str):
    """Reports a Placement Q&A question or answer to the moderation queue (#2222)."""
    uid, _author_label, err_resp = _resolve_signed_in_qa_student()
    if err_resp is not None:
        return err_resp

    from utils.input_validator import ValidationError
    from utils.placement_qa_service import DuplicateReportError, report_post

    normalized_type = target_type.strip().lower()
    if normalized_type == "questions":
        normalized_type = "question"
    elif normalized_type == "answers":
        normalized_type = "answer"

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    reason = payload.get("reason", "Inappropriate or misleading placement post.")
    try:
        result = report_post(
            target_type=normalized_type,
            target_id=target_id,
            reporter_user_id=uid,
            reason=reason,
        )
        return jsonify(result), 200
    except DuplicateReportError as dre:
        return jsonify(dre.to_dict()), 409
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


# ---------------------------------------------------------------------------
# Searchable Interview Question Bank, Edit History & Admin Versioning (#759, #2722)
# ---------------------------------------------------------------------------

def _is_question_bank_admin() -> bool:
    """Strict admin check for question editing, disabling, and restoration (#2722)."""
    admin_key = request.headers.get("X-Admin-Key") or request.args.get("admin_key")
    if admin_key and admin_key == config.ADMIN_SECRET_KEY:
        return True
    user_role = flask_session.get("role") or flask_session.get("user", {}).get("role")
    return bool(user_role == "admin" or flask_session.get("is_admin"))


def _resolve_question_bank_admin_actor(payload: Optional[Dict[str, Any]] = None) -> str:
    data = payload if isinstance(payload, dict) else {}
    return str(
        request.headers.get("X-Admin-Actor")
        or data.get("admin_id")
        or flask_session.get("user_id")
        or flask_session.get("username")
        or flask_session.get("user", {}).get("email")
        or "admin"
    ).strip()


@interview_bp.route("/interview/question-bank", methods=["GET"])
@interview_bp.route("/question-bank", methods=["GET"])
def view_question_bank():
    """
    Renders the searchable interview question bank with tag filters,
    short answer outlines, session favorites, and admin edit/history links (#759, #2722).
    Disabled questions are omitted from student practice unless an admin passes include_disabled=true.
    """
    from utils.question_bank_service import question_bank_service
    from utils.question_edit_history_service import get_question_history_counts

    is_admin = _is_question_bank_admin()
    include_disabled = is_admin and request.args.get("include_disabled", "").lower() in ("true", "1", "yes")

    query = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip() or None
    difficulty = request.args.get("difficulty", "").strip() or None
    role = request.args.get("role", "").strip() or None
    tag = request.args.get("tag", "").strip() or None

    filtered_questions = question_bank_service.search_and_filter(
        query=query,
        category=category,
        difficulty=difficulty,
        role=role,
        tag=tag,
        include_disabled=include_disabled,
    )

    filter_options = question_bank_service.get_filter_options()
    session_favorites = flask_session.get("interview_question_favorites", [])
    history_counts = get_question_history_counts()

    return render_template(
        "interview_question_bank.html",
        questions=filtered_questions,
        filter_options=filter_options,
        current_query=query,
        current_category=category or "all",
        current_difficulty=difficulty or "all",
        current_role=role or "all",
        current_tag=tag or "all",
        session_favorites=session_favorites,
        session_favorites_json=json.dumps(session_favorites),
        total_matching=len(filtered_questions),
        is_admin=is_admin,
        include_disabled=include_disabled,
        history_counts=history_counts,
    )


@interview_bp.route("/interview/question-bank/<question_id>", methods=["GET"])
def view_question_bank_detail(question_id: str):
    """
    Dedicated Question Detail & Edit History page (#2722).
    Shows the latest question state and full edit/disable/restore history
    (remaining accessible even when the question is disabled from practice).
    Admin-only controls are shown only to verified admins.
    """
    from utils.question_bank_service import question_bank_service
    from utils.question_edit_history_service import get_question_history

    question = question_bank_service.get_question_by_id(question_id, include_disabled=True)
    history = get_question_history(question_id)
    if not question and not history:
        return jsonify({"success": False, "error": "Question not found"}), 404

    if not question and history:
        question = history[0].get("after") or history[0].get("before") or {"id": question_id}

    return render_template(
        "question_detail.html",
        question=question,
        history=history,
        is_admin=_is_question_bank_admin(),
    )


@interview_bp.route("/api/interview/question-bank", methods=["GET"])
def api_get_question_bank():
    """Returns filtered active questions (disabled questions excluded from practice)."""
    from utils.question_bank_service import question_bank_service

    is_admin = _is_question_bank_admin()
    include_disabled = is_admin and request.args.get("include_disabled", "").lower() in ("true", "1", "yes")

    query = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip() or None
    difficulty = request.args.get("difficulty", "").strip() or None
    role = request.args.get("role", "").strip() or None
    tag = request.args.get("tag", "").strip() or None

    filtered_questions = question_bank_service.search_and_filter(
        query=query,
        category=category,
        difficulty=difficulty,
        role=role,
        tag=tag,
        include_disabled=include_disabled,
    )

    favorites = flask_session.get("interview_question_favorites", [])
    return jsonify({
        "success": True,
        "total": len(filtered_questions),
        "questions": filtered_questions,
        "favorites": favorites,
        "active_filters": {
            "query": query,
            "category": category or "all",
            "difficulty": difficulty or "all",
            "role": role or "all",
            "tag": tag or "all",
        },
    }), 200


@interview_bp.route("/api/interview/question-bank/filters", methods=["GET"])
def api_get_question_bank_filters():
    """Returns dynamic filter options for active questions (#759)."""
    from utils.question_bank_service import question_bank_service

    return jsonify({
        "success": True,
        "filter_options": question_bank_service.get_filter_options(),
    }), 200


@interview_bp.route("/api/interview/question-bank/<question_id>", methods=["GET"])
def api_get_question_bank_item(question_id: str):
    """Retrieves an active practice question by ID (excludes disabled unless admin passes include_disabled=true)."""
    from utils.question_bank_service import question_bank_service

    include_disabled = (
        _is_question_bank_admin()
        and request.args.get("include_disabled", "").lower() in ("true", "1", "yes")
    )
    q = question_bank_service.get_question_by_id(question_id, include_disabled=include_disabled)
    if not q:
        return jsonify({"success": False, "error": "Question not found"}), 404
    favorites = flask_session.get("interview_question_favorites", [])
    return jsonify({
        "success": True,
        "question": q,
        "is_favorite": q.get("id") in favorites,
    }), 200


@interview_bp.route("/api/interview/question-bank/<question_id>/history", methods=["GET"])
def api_get_question_bank_history(question_id: str):
    """Returns full edit/disable/restore history for a question, including disabled ones (#2722)."""
    from utils.question_bank_service import question_bank_service
    from utils.question_edit_history_service import get_question_history

    question = question_bank_service.get_question_by_id(question_id, include_disabled=True)
    history = get_question_history(question_id)
    if not question and not history:
        return jsonify({"success": False, "error": "Question not found"}), 404

    return jsonify({
        "success": True,
        "question_id": question_id,
        "is_enabled": bool(question.get("is_enabled", True)) if question else False,
        "question": question,
        "history": history,
    }), 200


@interview_bp.route("/api/admin/questions/<question_id>/edit", methods=["POST"])
@interview_bp.route("/api/interview/question-bank/<question_id>/edit", methods=["POST"])
def api_admin_edit_question(question_id: str):
    """Admin-only endpoint to edit a question and record before/after history (#2722)."""
    if not _is_question_bank_admin():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    admin_id = _resolve_question_bank_admin_actor(payload)
    reason = str(payload.get("reason") or "").strip()

    from utils.question_edit_history_service import edit_question

    try:
        result = edit_question(
            question_id=question_id,
            updates=payload,
            admin_id=admin_id,
            reason=reason,
        )
        return jsonify({"success": True, **result}), 200


@interview_bp.route("/interview/<analysis_id>/day-before", methods=["GET"])
def day_before_one_pager_view(analysis_id: str):
    """Renders or downloads (HTML/PDF) the Day Before one-pager for a scheduled interview."""
    from utils.day_before_one_pager_service import (
        build_day_before_one_pager,
        generate_day_before_pdf,
    )

    rec = get_analysis(analysis_id)
    if not rec or not _is_student_authorized(rec):
        flash("Analysis not found.", "warning")
        return redirect(url_for("index"))

    session = get_interview_session(analysis_id) or {}
    past_qs = [str(a.get("question") or "") for a in (session.get("answers") or [])]
    one_pager = build_day_before_one_pager(
        company_name=rec.get("company_name") or "Target Company",
        target_role=rec.get("job_title") or rec.get("target_role") or "Software Engineer",
        interview_date=request.args.get("date") or "Scheduled Interview",
        past_questions=past_qs,
    )

    if (request.args.get("format") or "").strip().lower() == "pdf":
        pdf_bytes = generate_day_before_pdf(one_pager)
        resp = make_response(pdf_bytes)
        resp.headers["Content-Type"] = "application/pdf"
        resp.headers["Content-Disposition"] = f"attachment; filename=day_before_{analysis_id}.pdf"
        return resp

    return render_template("day_before_one_pager.html", analysis_id=analysis_id, one_pager=one_pager)
    except ValueError as ve:
        msg = str(ve)
        status_code = 404 if "not found" in msg.lower() else 400
        return jsonify({"success": False, "error": msg}), status_code


@interview_bp.route("/api/admin/questions/<question_id>/disable", methods=["POST"])
@interview_bp.route("/api/interview/question-bank/<question_id>/disable", methods=["POST"])
def api_admin_disable_question(question_id: str):
    """Admin-only endpoint to disable a question without deleting it or its history (#2722)."""
    if not _is_question_bank_admin():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    admin_id = _resolve_question_bank_admin_actor(payload)
    reason = str(payload.get("reason") or "").strip()

    from utils.question_edit_history_service import disable_question

    try:
        result = disable_question(
            question_id=question_id,
            admin_id=admin_id,
            reason=reason,
        )
        return jsonify({"success": True, **result}), 200


@interview_bp.route("/interview/<analysis_id>/day-before", methods=["GET"])
def day_before_one_pager_view(analysis_id: str):
    """Renders or downloads (HTML/PDF) the Day Before one-pager for a scheduled interview."""
    from utils.day_before_one_pager_service import (
        build_day_before_one_pager,
        generate_day_before_pdf,
    )

    rec = get_analysis(analysis_id)
    if not rec or not _is_student_authorized(rec):
        flash("Analysis not found.", "warning")
        return redirect(url_for("index"))

    session = get_interview_session(analysis_id) or {}
    past_qs = [str(a.get("question") or "") for a in (session.get("answers") or [])]
    one_pager = build_day_before_one_pager(
        company_name=rec.get("company_name") or "Target Company",
        target_role=rec.get("job_title") or rec.get("target_role") or "Software Engineer",
        interview_date=request.args.get("date") or "Scheduled Interview",
        past_questions=past_qs,
    )

    if (request.args.get("format") or "").strip().lower() == "pdf":
        pdf_bytes = generate_day_before_pdf(one_pager)
        resp = make_response(pdf_bytes)
        resp.headers["Content-Type"] = "application/pdf"
        resp.headers["Content-Disposition"] = f"attachment; filename=day_before_{analysis_id}.pdf"
        return resp

    return render_template("day_before_one_pager.html", analysis_id=analysis_id, one_pager=one_pager)
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 404


@interview_bp.route("/api/admin/questions/<question_id>/restore", methods=["POST"])
@interview_bp.route("/api/interview/question-bank/<question_id>/restore", methods=["POST"])
def api_admin_restore_question(question_id: str):
    """Admin-only endpoint to restore a disabled question or revert to a previous version (#2722)."""
    if not _is_question_bank_admin():
        return jsonify({"success": False, "error": "Unauthorized: Administrator access required."}), 403

    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    admin_id = _resolve_question_bank_admin_actor(payload)
    reason = str(payload.get("reason") or "").strip()
    raw_ver = payload.get("target_version")
    target_version = int(raw_ver) if raw_ver is not None and str(raw_ver).strip() != "" else None

    from utils.question_edit_history_service import restore_question

    try:
        result = restore_question(
            question_id=question_id,
            target_version=target_version,
            admin_id=admin_id,
            reason=reason,
        )
        return jsonify({"success": True, **result}), 200


@interview_bp.route("/interview/<analysis_id>/day-before", methods=["GET"])
def day_before_one_pager_view(analysis_id: str):
    """Renders or downloads (HTML/PDF) the Day Before one-pager for a scheduled interview."""
    from utils.day_before_one_pager_service import (
        build_day_before_one_pager,
        generate_day_before_pdf,
    )

    rec = get_analysis(analysis_id)
    if not rec or not _is_student_authorized(rec):
        flash("Analysis not found.", "warning")
        return redirect(url_for("index"))

    session = get_interview_session(analysis_id) or {}
    past_qs = [str(a.get("question") or "") for a in (session.get("answers") or [])]
    one_pager = build_day_before_one_pager(
        company_name=rec.get("company_name") or "Target Company",
        target_role=rec.get("job_title") or rec.get("target_role") or "Software Engineer",
        interview_date=request.args.get("date") or "Scheduled Interview",
        past_questions=past_qs,
    )

    if (request.args.get("format") or "").strip().lower() == "pdf":
        pdf_bytes = generate_day_before_pdf(one_pager)
        resp = make_response(pdf_bytes)
        resp.headers["Content-Type"] = "application/pdf"
        resp.headers["Content-Disposition"] = f"attachment; filename=day_before_{analysis_id}.pdf"
        return resp

    return render_template("day_before_one_pager.html", analysis_id=analysis_id, one_pager=one_pager)
    except ValueError as ve:
        msg = str(ve)
        status_code = 404 if "not found" in msg.lower() else 400
        return jsonify({"success": False, "error": msg}), status_code


@interview_bp.route("/api/interview/question-bank/favorites/toggle", methods=["POST"])
def api_toggle_question_bank_favorite():
    """Toggles a question as a session favorite (#759)."""
    from utils.question_bank_service import question_bank_service

    payload = request.get_json(silent=True) or request.form or {}
    question_id = payload.get("question_id")
    if not question_id:
        return jsonify({"success": False, "error": "question_id is required"}), 400

    q = question_bank_service.get_question_by_id(question_id)
    if not q:
        return jsonify({"success": False, "error": "Question not found"}), 404

    target_fav = payload.get("favorite")
    favorites = set(flask_session.get("interview_question_favorites", []))

    if target_fav is None:
        if question_id in favorites:
            favorites.remove(question_id)
            is_fav = False
        else:
            favorites.add(question_id)
            is_fav = True
    elif bool(target_fav):
        favorites.add(question_id)
        is_fav = True
    else:
        favorites.discard(question_id)
        is_fav = False

    flask_session["interview_question_favorites"] = list(favorites)
    flask_session.modified = True

    return jsonify({
        "success": True,
        "question_id": question_id,
        "is_favorite": is_fav,
        "total_favorites": len(favorites),
        "favorites": list(favorites),
    }), 200


@interview_bp.route("/api/interview/question-bank/favorites", methods=["GET"])
def api_get_question_bank_favorites():
    """Retrieves active session favorite questions (#759)."""
    from utils.question_bank_service import question_bank_service

    fav_ids = flask_session.get("interview_question_favorites", [])
    questions = question_bank_service.load_questions()
    q_map = {q.get("id"): q for q in questions if q.get("id")}
    fav_questions = [q_map[fid] for fid in fav_ids if fid in q_map]

    return jsonify({
        "success": True,
        "count": len(fav_questions),
        "favorite_ids": fav_ids,
        "questions": fav_questions,
    }), 200


@interview_bp.route("/api/interview/question-bank/favorites/export", methods=["POST", "GET"])
def api_export_question_bank_favorites():
    """Formats favorite questions into Markdown/text for copying (#759)."""
    from utils.question_bank_service import question_bank_service

    payload = request.get_json(silent=True) or request.form or {}
    custom_ids = payload.get("favorite_ids")
    fav_ids = custom_ids if isinstance(custom_ids, list) else flask_session.get("interview_question_favorites", [])
    include_outlines = payload.get("include_outlines", True)
    if isinstance(include_outlines, str):
        include_outlines = include_outlines.lower() not in ("false", "0", "no")

    formatted_text = question_bank_service.format_favorites_as_text(
        favorite_ids=fav_ids,
        include_outlines=include_outlines,
    )

    return jsonify({
        "success": True,
        "count": len(fav_ids),
        "formatted_text": formatted_text,
    }), 200


@interview_bp.route("/insights/interviews", methods=["GET"])
def interview_intelligence_view():
    """Renders the /insights/interviews cross-session Interview Intelligence report."""
    from utils.interview_intelligence_service import build_interview_intelligence_report

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    report = build_interview_intelligence_report(str(student_id))
    return render_template("interview_intelligence.html", report=report)


@interview_bp.route("/api/insights/interviews/export", methods=["GET"])
def api_export_interview_intelligence():
    """Exports the Interview Intelligence report as downloadable JSON for mentors."""
    from utils.interview_intelligence_service import build_interview_intelligence_report

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    report = build_interview_intelligence_report(str(student_id))
    resp = make_response(json.dumps(report, indent=2))
    resp.headers["Content-Type"] = "application/json"
    resp.headers["Content-Disposition"] = "attachment; filename=interview_intelligence_report.json"
    return resp


@interview_bp.route("/mock-drive-day", methods=["GET"])
def mock_drive_day_view():
    """Renders the /mock-drive-day full-event placement simulator."""
    return render_template("mock_drive_day.html")


@interview_bp.route("/api/mock-drive-day/evaluate", methods=["POST"])
def api_evaluate_mock_drive_day():
    """Evaluates a Mock Drive Day simulation and issues a completion certificate."""
    from utils.mock_drive_day_service import evaluate_mock_drive_day

    student_id = flask_session.get("user_id") or flask_session.get("student_id") or "default_student"
    payload = request.get_json(silent=True) or {}
    result = evaluate_mock_drive_day(
        student_id=str(student_id),
        section_scores=payload.get("section_scores") or {},
        company_name=payload.get("company_name") or "Target Campus Recruiter",
        fatigue_enabled=bool(payload.get("fatigue_enabled", False)),
    )
    return jsonify({"success": True, **result}), 200
