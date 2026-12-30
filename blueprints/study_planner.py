import uuid
from flask import Blueprint, Response, jsonify, render_template, request, session

from utils.study_planner_engine import (
    PREP_TRACKS,
    StudyPlannerError,
    export_weekly_study_timetable,
    generate_weekly_study_plan,
    get_weekly_study_timetable,
    toggle_study_block_completion,
)

study_planner_bp = Blueprint("study_planner", __name__)


def _resolve_planner_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@study_planner_bp.route("/study-planner", methods=["GET"])
def study_planner_page():
    user_id = _resolve_planner_user_id()
    timetable = get_weekly_study_timetable(user_id=user_id)
    if timetable["summary"]["total_blocks"] == 0:
        timetable = generate_weekly_study_plan(
            user_id=user_id,
            payload={
                "weekday_hours_per_day": 2.0,
                "weekend_hours_per_day": 4.0,
                "block_minutes": 60,
            },
        )
    return render_template(
        "study_planner.html",
        tracks=PREP_TRACKS,
        timetable=timetable,
    )


@study_planner_bp.route("/api/study-planner/blocks", methods=["GET"])
def api_get_weekly_study_blocks():
    from utils.pagination_helper import paginated_json_response, parse_list_limit_params

    user_id = _resolve_planner_user_id()
    params = parse_list_limit_params(request.args)
    timetable = get_weekly_study_timetable(user_id=user_id)
    if isinstance(timetable, dict) and isinstance(timetable.get("blocks"), list):
        blocks = timetable["blocks"]
        timetable = {
            **timetable,
            "blocks": blocks[params.offset : params.offset + params.limit],
        }
    return paginated_json_response({"success": True, "timetable": timetable})


@study_planner_bp.route("/api/study-planner/generate", methods=["POST"])
def api_generate_weekly_study_plan():
    user_id = _resolve_planner_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        timetable = generate_weekly_study_plan(user_id=user_id, payload=payload)
        return jsonify({"success": True, "timetable": timetable}), 200
    except StudyPlannerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@study_planner_bp.route("/api/study-planner/blocks/<block_id>", methods=["PATCH"])
def api_toggle_study_block(block_id: str):
    user_id = _resolve_planner_user_id()
    payload = request.get_json(silent=True) or {}
    completed = payload.get("completed") if "completed" in payload else None
    try:
        block = toggle_study_block_completion(
            user_id=user_id,
            block_id=block_id,
            completed=bool(completed) if completed is not None else None,
        )
        timetable = get_weekly_study_timetable(user_id=user_id)
        return jsonify({"success": True, "block": block, "timetable": timetable}), 200
    except StudyPlannerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@study_planner_bp.route("/api/study-planner/export", methods=["GET"])
def api_export_weekly_study_plan():
    user_id = _resolve_planner_user_id()
    fmt = request.args.get("format", "markdown")
    try:
        timetable = get_weekly_study_timetable(user_id=user_id)
        content, mimetype, filename = export_weekly_study_timetable(
            timetable=timetable, export_format=fmt
        )
        return Response(
            content,
            mimetype=mimetype,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"'
            },
        )
    except StudyPlannerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
