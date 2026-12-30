"""Internship Relevance Score & Skill Gap Analysis Blueprint.

Provides decision-support pages and versioned JSON APIs comparing internships
against a student's selected resume analysis, declared skills, or career role.
Never hides low-score internships or blocks applications.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

from flask import (
    Blueprint,
    current_app,
    jsonify,
    make_response,
    render_template,
    request,
    session as flask_session,
)

from utils.api_error_schema import (
    build_api_error,
    internal_server_error,
    not_found_error,
    unauthorized_error,
    validation_error,
)
from utils.demo_mode import is_demo_session
from utils.internship_relevance_service import (
    DISCLAIMER_TEXT,
    calculate_internship_relevance,
    compare_internships,
    get_internship_listings,
    list_student_analyses,
    resolve_student_skill_profile,
    save_recommendations_to_roadmap,
    score_internships_for_student,
)
from utils.rate_limiter import rate_limit

logger = logging.getLogger(__name__)

internship_relevance_bp = Blueprint("internship_relevance", __name__)


def _no_store(response: Any) -> Any:
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


def _resolve_db_path() -> Optional[str]:
    if current_app.config.get("USE_APP_DB_PATH") and current_app.config.get("DATABASE_PATH"):
        return str(current_app.config["DATABASE_PATH"])
    return None


def _resolve_session_student() -> Tuple[Optional[str], bool]:
    if is_demo_session(flask_session):
        return "demo_visitor", True
    user_obj = flask_session.get("user")
    if isinstance(user_obj, dict) and user_obj.get("id"):
        return str(user_obj["id"]).strip() or None, False
    raw_uid = flask_session.get("user_id")
    if raw_uid and str(raw_uid).strip():
        return str(raw_uid).strip(), False
    return None, False


def _parse_skills_param(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(s).strip() for s in raw if str(s).strip()]
    if isinstance(raw, str):
        return [s.strip() for s in raw.split(",") if s.strip()]
    return []


def _build_profile_from_request(student_id: Optional[str], payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    src = payload if isinstance(payload, dict) else {}
    analysis_id = str(src.get("analysis_id") or request.args.get("analysis_id") or "").strip() or None
    role = str(src.get("role") or request.args.get("role") or "").strip() or None
    declared = _parse_skills_param(src.get("skills") if "skills" in src else request.args.get("skills", ""))

    return resolve_student_skill_profile(
        student_id=student_id or "",
        analysis_id=analysis_id if student_id else None,
        declared_skills=declared,
        selected_role=role,
        db_path=_resolve_db_path(),
    )


@internship_relevance_bp.route("/internship-match", methods=["GET"])
def internship_match_dashboard():
    """Dedicated Internship Relevance & Skill Gap comparison dashboard."""
    student_id, _is_demo = _resolve_session_student()
    analyses = list_student_analyses(student_id, db_path=_resolve_db_path()) if student_id else []
    return _no_store(
        make_response(
            render_template(
                "internship_match.html",
                is_authenticated=bool(student_id),
                analyses=analyses,
                initial_analysis_id=request.args.get("analysis_id", ""),
                initial_skills=request.args.get("skills", ""),
                initial_role=request.args.get("role", ""),
                disclaimer=DISCLAIMER_TEXT,
            )
        )
    )


@internship_relevance_bp.route("/internship-match/<internship_id>", methods=["GET"])
def internship_match_detail(internship_id: str):
    """Detailed relevance breakdown and skill-gap roadmap for one internship."""
    student_id, _is_demo = _resolve_session_student()
    listings = {str(item.get("id")): item for item in get_internship_listings()}
    listing = listings.get(str(internship_id))
    if not listing:
        return make_response(jsonify(not_found_error("Internship")[0]), 404)

    try:
        profile = _build_profile_from_request(student_id)
    except PermissionError:
        return make_response(jsonify(build_api_error("forbidden", "Access denied.", 403)[0]), 403)

    analysis = calculate_internship_relevance(profile, listing)
    analyses = list_student_analyses(student_id, db_path=_resolve_db_path()) if student_id else []

    return _no_store(
        make_response(
            render_template(
                "internship_match_detail.html",
                analysis=analysis,
                analyses=analyses,
                is_authenticated=bool(student_id),
                initial_analysis_id=request.args.get("analysis_id", ""),
                initial_skills=request.args.get("skills", ""),
                initial_role=request.args.get("role", ""),
            )
        )
    )


@internship_relevance_bp.route("/api/v1/internships/profile", methods=["GET"])
@rate_limit(max_requests=60, window_seconds=60, scope="intern_rel_profile", is_api=True)
def api_student_skill_profile():
    student_id, _is_demo = _resolve_session_student()
    if not student_id:
        err, status = unauthorized_error("Sign in to access saved resume profiles.")
        return _no_store(make_response(jsonify(err), status))
    try:
        profile = _build_profile_from_request(student_id)
        analyses = list_student_analyses(student_id, db_path=_resolve_db_path())
        return _no_store(make_response(jsonify({"ok": True, "profile": profile, "analyses": analyses}), 200))
    except PermissionError as exc:
        err, status = build_api_error("forbidden", str(exc), 403)
        return _no_store(make_response(jsonify(err), status))
    except Exception:
        logger.exception("Error resolving student skill profile")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@internship_relevance_bp.route("/api/v1/internships/relevance", methods=["GET"])
@rate_limit(max_requests=60, window_seconds=60, scope="intern_rel_list", is_api=True)
def api_internships_with_relevance():
    student_id, _is_demo = _resolve_session_student()
    req_sid = (request.args.get("student_id") or "").strip()
    if req_sid and student_id and req_sid != student_id:
        err, status = build_api_error("forbidden", "You may only score your own profile.", 403)
        return _no_store(make_response(jsonify(err), status))
    try:
        profile = _build_profile_from_request(student_id)
        items = score_internships_for_student(
            profile,
            role_filter=request.args.get("role_filter"),
            location_filter=request.args.get("location"),
            sort_by=request.args.get("sort", "relevance"),
        )
        return _no_store(
            make_response(
                jsonify(
                    {
                        "ok": True,
                        "total": len(items),
                        "disclaimer": DISCLAIMER_TEXT,
                        "profile_summary": {
                            "analysis_id": profile["analysis_id"],
                            "selected_role": profile["selected_role"],
                            "total_skills": len(profile["skills"]),
                        },
                        "internships": items,
                    }
                ),
                200,
            )
        )
    except PermissionError as exc:
        err, status = build_api_error("forbidden", str(exc), 403)
        return _no_store(make_response(jsonify(err), status))
    except Exception:
        logger.exception("Error scoring internship listings")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@internship_relevance_bp.route("/api/v1/internships/<internship_id>/analysis", methods=["GET"])
@rate_limit(max_requests=60, window_seconds=60, scope="intern_rel_detail", is_api=True)
def api_internship_skill_analysis(internship_id: str):
    student_id, _is_demo = _resolve_session_student()
    listings = {str(item.get("id")): item for item in get_internship_listings()}
    listing = listings.get(str(internship_id))
    if not listing:
        err, status = not_found_error("Internship")
        return _no_store(make_response(jsonify(err), status))
    try:
        profile = _build_profile_from_request(student_id)
        analysis = calculate_internship_relevance(profile, listing)
        return _no_store(make_response(jsonify({"ok": True, "analysis": analysis}), 200))
    except PermissionError as exc:
        err, status = build_api_error("forbidden", str(exc), 403)
        return _no_store(make_response(jsonify(err), status))
    except Exception:
        logger.exception("Error analyzing internship relevance")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@internship_relevance_bp.route("/api/v1/internships/relevance/calculate", methods=["POST"])
@rate_limit(max_requests=40, window_seconds=60, scope="intern_rel_calc", is_api=True)
def api_calculate_custom_relevance():
    student_id, _is_demo = _resolve_session_student()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        err, status = validation_error("JSON request body is required.")
        return _no_store(make_response(jsonify(err), status))

    listing = {
        "id": str(payload.get("internship_id") or "custom-internship")[:64],
        "title": str(payload.get("title") or "Internship Opportunity")[:160],
        "company": str(payload.get("company") or "Company")[:120],
        "location": str(payload.get("location") or "Not specified")[:100],
        "work_mode": str(payload.get("work_mode") or "Not specified")[:50],
        "duration": str(payload.get("duration") or "Not specified")[:60],
        "batch_eligibility": str(payload.get("batch_eligibility") or "Not specified")[:80],
        "deadline": str(payload.get("deadline") or "Not confirmed")[:80],
        "experience_level": str(payload.get("experience_level") or "Student / Fresher")[:80],
        "description": str(payload.get("description") or "")[:6000],
        "required_skills": _parse_skills_param(payload.get("required_skills", [])),
        "preferred_skills": _parse_skills_param(payload.get("preferred_skills", [])),
        "apply_url": str(payload.get("apply_url") or "#")[:500],
    }

    try:
        profile = _build_profile_from_request(student_id, payload)
        analysis = calculate_internship_relevance(profile, listing, use_cache=False)
        return _no_store(make_response(jsonify({"ok": True, "analysis": analysis}), 200))
    except PermissionError as exc:
        err, status = build_api_error("forbidden", str(exc), 403)
        return _no_store(make_response(jsonify(err), status))
    except Exception:
        logger.exception("Error calculating custom internship relevance")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@internship_relevance_bp.route("/api/v1/internships/compare", methods=["POST"])
@rate_limit(max_requests=40, window_seconds=60, scope="intern_rel_compare", is_api=True)
def api_compare_internships():
    student_id, _is_demo = _resolve_session_student()
    payload = request.get_json(silent=True) or {}
    ids = payload.get("internship_ids")
    if not isinstance(ids, list) or len(ids) < 2:
        err, status = validation_error("Provide at least 2 internship_ids to compare.")
        return _no_store(make_response(jsonify(err), status))
    try:
        profile = _build_profile_from_request(student_id, payload)
        results = compare_internships(profile, [str(i) for i in ids])
        return _no_store(
            make_response(
                jsonify({"ok": True, "disclaimer": DISCLAIMER_TEXT, "comparisons": results}),
                200,
            )
        )
    except PermissionError as exc:
        err, status = build_api_error("forbidden", str(exc), 403)
        return _no_store(make_response(jsonify(err), status))
    except Exception:
        logger.exception("Error comparing internships")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))


@internship_relevance_bp.route("/api/v1/internships/<internship_id>/save-roadmap", methods=["POST"])
@rate_limit(max_requests=20, window_seconds=60, scope="intern_rel_save", is_api=True)
def api_save_internship_roadmap(internship_id: str):
    student_id, is_demo = _resolve_session_student()
    if is_demo or not student_id:
        err, status = unauthorized_error("Sign in with a student account to save roadmap tasks.")
        return _no_store(make_response(jsonify(err), status))

    payload = request.get_json(silent=True) or {}
    analysis_id = str(payload.get("analysis_id") or "").strip()
    tasks = payload.get("tasks")
    if not analysis_id or not isinstance(tasks, list) or not tasks:
        err, status = validation_error("analysis_id and non-empty tasks list are required.")
        return _no_store(make_response(jsonify(err), status))

    try:
        res = save_recommendations_to_roadmap(
            student_id=student_id,
            analysis_id=analysis_id,
            internship_id=internship_id,
            tasks=[str(t) for t in tasks],
            db_path=_resolve_db_path(),
        )
        return _no_store(make_response(jsonify({"ok": True, **res}), 201))
    except PermissionError as exc:
        err, status = build_api_error("forbidden", str(exc), 403)
        return _no_store(make_response(jsonify(err), status))
    except KeyError as exc:
        err, status = not_found_error(str(exc))
        return _no_store(make_response(jsonify(err), status))
    except Exception:
        logger.exception("Error saving internship recommendations to roadmap")
        err, status = internal_server_error()
        return _no_store(make_response(jsonify(err), status))
