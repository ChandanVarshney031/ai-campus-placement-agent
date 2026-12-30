"""
Practice feature area routes & endpoints (#2081).
Groups candidate practice history and cross-feature practice hub routes cleanly.
"""

from flask import Blueprint, jsonify, render_template, request, session as flask_session

from utils.topic_practice_service import get_student_practice_history

practice_bp = Blueprint("practice", __name__)


@practice_bp.route("/api/interview/practice/history", methods=["GET"])
def api_practice_history():
    """Retrieves chronological practice session history for the logged-in student."""
    from utils.pagination_helper import paginated_json_response

    student_id = flask_session.get("user_id") or "default_student"
    history = get_student_practice_history(student_id)
    return paginated_json_response({
        "status": "success",
        "student_id": student_id,
        "total_sessions": len(history),
        "history": history,
    }, list_key="history")


@practice_bp.route("/case-practice", methods=["GET"])
def case_practice_view():
    """Renders guided consulting & analytics Case / Guesstimate practice without revealing sample frameworks before submission (#2219)."""
    from utils.case_practice_service import (
        VALID_DIFFICULTIES,
        get_case_practice_summary,
        get_public_cases_list,
    )

    difficulty_filter = (request.args.get("difficulty") or "").strip()
    category_filter = (request.args.get("category") or "").strip()
    cases = get_public_cases_list(
        difficulty=difficulty_filter or None,
        category=category_filter or None,
    )
    summary = get_case_practice_summary()
    return render_template(
        "case_practice.html",
        cases=cases,
        summary=summary,
        difficulty_options=VALID_DIFFICULTIES,
        difficulty_filter=difficulty_filter,
        category_filter=category_filter,
    )


@practice_bp.route("/api/case-practice/cases", methods=["GET"])
def api_case_practice_cases():
    """Returns curated cases with difficulty tags, strictly omitting sample_framework before submission (#2219)."""
    from utils.case_practice_service import get_case_practice_summary, get_public_cases_list

    difficulty = request.args.get("difficulty")
    category = request.args.get("category")
    cases = get_public_cases_list(difficulty=difficulty, category=category)
    return jsonify(
        {
            "success": True,
            "count": len(cases),
            "summary": get_case_practice_summary(),
            "cases": cases,
        }
    ), 200


@practice_bp.route("/api/case-practice/evaluate", methods=["POST"])
def api_case_practice_evaluate():
    """Evaluates clarifying questions, framework structure, and assumptions/arithmetic, revealing sample framework after submit (#2219)."""
    from utils.case_practice_service import evaluate_case_submission
    from utils.input_validator import ValidationError

@practice_bp.route("/extempore", methods=["GET"])
def extempore_practice_view():
    """Renders 1-minute Extempore Speaking Practice with 30s thinking + 60s speaking timers (#2215)."""
    from utils.extempore_practice_service import (
        get_random_extempore_topic,
        get_topics_catalog_summary,
        list_extempore_attempts,
    )

    student_id = flask_session.get("user_id") or "default_student"
    selected_category = (request.args.get("category") or "").strip()
    catalog = get_topics_catalog_summary(category=selected_category or None)
    initial_topic = get_random_extempore_topic(
        category=selected_category or None,
        student_id=str(student_id),
    )
    attempts = list_extempore_attempts(student_id=str(student_id), limit=20)
    return render_template(
        "extempore_practice.html",
        catalog=catalog,
        initial_topic=initial_topic,
        selected_category=selected_category,
        attempts=attempts,
    )


@practice_bp.route("/api/extempore/topics", methods=["GET"])
def api_extempore_topics():
    """Lists extempore topic categories and topics filtered optionally by category (#2215)."""
    from utils.extempore_practice_service import get_topics_catalog_summary

    category = (request.args.get("category") or "").strip() or None
    return jsonify({"success": True, **get_topics_catalog_summary(category=category)}), 200


@practice_bp.route("/api/extempore/topic", methods=["GET"])
def api_extempore_random_topic():
    """Returns a random extempore topic from the selected category (#2215)."""
    from utils.extempore_practice_service import get_random_extempore_topic

    category = (request.args.get("category") or "").strip() or None
    exclude_id = (request.args.get("exclude_id") or "").strip() or None
    student_id = flask_session.get("user_id") or flask_session.get("student_id")
    try:
        topic = get_random_extempore_topic(
            category=category,
            exclude_id=exclude_id,
            student_id=str(student_id) if student_id else None,
        )
        return jsonify({"success": True, "topic": topic}), 200
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


@practice_bp.route("/api/extempore/evaluate", methods=["POST"])
def api_extempore_evaluate():
    """Evaluates spoken or typed extempore response across structure, filler words, and pace (#2215)."""
    from utils.extempore_practice_service import evaluate_extempore_attempt

    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    try:
        result = evaluate_extempore_attempt(
            student_id=str(student_id),
            topic_id=str(payload.get("topic_id") or "").strip(),
            transcript=payload.get("transcript", ""),
            duration_seconds=payload.get("duration_seconds", 60),
            input_mode=str(payload.get("input_mode") or "typed"),
        )
        return jsonify({"success": True, "attempt": result}), 200
    except (KeyError, ValueError) as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@practice_bp.route("/email-practice", methods=["GET"])
def email_writing_practice_view():
    """Renders Workplace & Recruiter Email Writing Practice workspace (#2216)."""
    from utils.email_writing_service import (
        MAX_BODY_LEN,
        MAX_SUBJECT_LEN,
        list_email_attempts,
        load_email_scenarios,
    )

    student_id = flask_session.get("user_id") or "default_student"
    scenarios = load_email_scenarios()
    attempts = list_email_attempts(student_id=str(student_id), limit=20)
    return render_template(
        "email_writing_practice.html",
        scenarios=scenarios,
        attempts=attempts,
        limits={"subject_max": MAX_SUBJECT_LEN, "body_max": MAX_BODY_LEN},
    )


@practice_bp.route("/api/email-practice/scenarios", methods=["GET"])
def api_email_practice_scenarios():
    """Lists curated workplace & recruiter email practice scenarios (#2216)."""
    from utils.email_writing_service import load_email_scenarios
    from utils.pagination_helper import paginated_json_response

    scenarios = load_email_scenarios()
    return paginated_json_response(
        {"success": True, "count": len(scenarios), "scenarios": scenarios},
        list_key="scenarios",
    )


@practice_bp.route("/api/email-practice/evaluate", methods=["POST"])
def api_email_practice_evaluate():
    """Evaluates an email draft across 5 criteria, returns separate suggested revision, and stores attempt (#2216)."""
    from utils.email_writing_service import submit_email_practice_attempt
    from utils.input_validator import ValidationError

    student_id = flask_session.get("user_id") or "default_student"
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = request.form.to_dict() if request.form else {}

    try:
        res = submit_email_practice_attempt(
            student_id=str(student_id),
            scenario_id=str(payload.get("scenario_id") or "").strip(),
            subject=payload.get("subject", ""),
            body=payload.get("body", ""),
        )
        return jsonify({"success": True, **res}), 200
    except ValidationError as ve:
        return jsonify(ve.to_dict()), 400
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404


@practice_bp.route("/api/extempore/attempts", methods=["GET"])
def api_extempore_attempts():
    """Lists saved extempore practice attempts for the current student (#2215)."""
    from utils.extempore_practice_service import list_extempore_attempts
    from utils.pagination_helper import paginated_json_response, parse_list_limit_params

    student_id = flask_session.get("user_id") or "default_student"
    category = (request.args.get("category") or "").strip() or None
    params = parse_list_limit_params(request.args)
    attempts = list_extempore_attempts(student_id=str(student_id), category=category, limit=params.limit)
    return paginated_json_response(
        {"success": True, "count": len(attempts), "attempts": attempts},
        list_key="attempts",
        already_sliced=True,
    )
@practice_bp.route("/api/email-practice/attempts", methods=["GET"])
def api_email_practice_attempts():
    """Lists saved email writing attempts for side-by-side comparison (#2216)."""
    from utils.email_writing_service import list_email_attempts
    from utils.pagination_helper import paginated_json_response, parse_list_limit_params

    student_id = flask_session.get("user_id") or "default_student"
    scenario_id = (request.args.get("scenario_id") or "").strip() or None
    params = parse_list_limit_params(request.args)
    attempts = list_email_attempts(student_id=str(student_id), scenario_id=scenario_id, limit=params.limit)
    return paginated_json_response(
        {"success": True, "count": len(attempts), "attempts": attempts},
        list_key="attempts",
        already_sliced=True,
    )


@practice_bp.route("/api/email-practice/compare", methods=["GET"])
def api_email_practice_compare():
    """Compares two stored email practice attempts across all 5 criteria (#2216)."""
    from utils.email_writing_service import compare_email_attempts

    student_id = flask_session.get("user_id") or "default_student"
    a_id = (request.args.get("attempt_a") or "").strip()
    b_id = (request.args.get("attempt_b") or "").strip()
    if not a_id or not b_id:
        return jsonify({"success": False, "error": "attempt_a and attempt_b query params are required."}), 400

    try:
        comparison = compare_email_attempts(str(student_id), a_id, b_id)
        return jsonify({"success": True, **comparison}), 200
    except KeyError as ke:
        return jsonify({"success": False, "error": str(ke)}), 404
