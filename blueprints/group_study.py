import uuid
from flask import Blueprint, Response, jsonify, render_template, request, session

from utils.group_study_matcher import (
    AVAILABILITY_SLOTS,
    PREP_TRACKS,
    REPORT_CATEGORIES,
    SKILL_LEVELS,
    STUDY_STYLES,
    GroupStudyError,
    accept_safety_guidelines,
    block_user,
    create_study_room,
    export_session_ics,
    find_compatible_partners,
    get_partner_profile,
    get_reputation_summary,
    get_study_room,
    join_study_room,
    list_study_rooms,
    list_study_sessions,
    moderate_room_member,
    schedule_study_session,
    submit_partner_feedback,
    submit_safety_report,
    update_room_notes,
    upsert_partner_profile,
)

group_study_bp = Blueprint("group_study", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@group_study_bp.route("/group-study", methods=["GET"])
def group_study_page():
    user_id = _resolve_user_id()
    profile = get_partner_profile(user_id)
    reputation = get_reputation_summary(user_id)
    matches = find_compatible_partners(user_id)
    rooms = list_study_rooms()
    sessions = list_study_sessions()
    return render_template(
        "group_study.html",
        user_id=user_id,
        profile=profile,
        reputation=reputation,
        matches=matches,
        rooms=rooms,
        sessions=sessions,
        prep_tracks=PREP_TRACKS,
        skill_levels=SKILL_LEVELS,
        study_styles=STUDY_STYLES,
        availability_slots=AVAILABILITY_SLOTS,
        report_categories=REPORT_CATEGORIES,
    )


@group_study_bp.route("/api/group-study/profile", methods=["GET", "POST"])
def api_partner_profile():
    user_id = _resolve_user_id()
    if request.method == "GET":
        profile = get_partner_profile(user_id)
        reputation = get_reputation_summary(user_id)
        return jsonify({"success": True, "profile": profile, "reputation": reputation}), 200

    payload = request.get_json(silent=True) or {}
    try:
        profile = upsert_partner_profile(user_id, payload)
        return jsonify({"success": True, "profile": profile}), 200
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/matches", methods=["GET"])
def api_find_matches():
    user_id = _resolve_user_id()
    filters = {
        "track": request.args.get("track", ""),
        "skill_level": request.args.get("skill_level", ""),
        "study_style": request.args.get("study_style", ""),
        "availability": request.args.get("availability", ""),
        "min_reputation": request.args.get("min_reputation", 0),
    }
    try:
        matches = find_compatible_partners(user_id, filters=filters)
        return jsonify({"success": True, "matches": matches}), 200
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/rooms", methods=["GET", "POST"])
def api_study_rooms():
    user_id = _resolve_user_id()
    if request.method == "GET":
        track = request.args.get("track")
        rooms = list_study_rooms(track=track)
        return jsonify({"success": True, "rooms": rooms}), 200

    payload = request.get_json(silent=True) or {}
    try:
        room = create_study_room(user_id, payload)
        return jsonify({"success": True, "room": room}), 201
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/rooms/<room_id>", methods=["GET"])
def api_get_room(room_id: str):
    try:
        room = get_study_room(room_id)
        return jsonify({"success": True, "room": room}), 200
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/rooms/<room_id>/join", methods=["POST"])
def api_join_room(room_id: str):
    user_id = _resolve_user_id()
    try:
        room = join_study_room(room_id, user_id)
        return jsonify({"success": True, "room": room}), 200
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/rooms/<room_id>/notes", methods=["PATCH"])
def api_update_room_notes(room_id: str):
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    notes = str(payload.get("notes") or "")
    try:
        room = update_room_notes(room_id, user_id, notes)
        return jsonify({"success": True, "room": room}), 200
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/rooms/<room_id>/moderate", methods=["POST"])
def api_moderate_room(room_id: str):
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    target_user_id = str(payload.get("target_user_id") or "").strip()
    action = str(payload.get("action") or "").strip().lower()
    try:
        room = moderate_room_member(room_id, user_id, target_user_id, action)
        return jsonify({"success": True, "room": room}), 200
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/sessions", methods=["GET", "POST"])
def api_study_sessions():
    user_id = _resolve_user_id()
    if request.method == "GET":
        room_id = request.args.get("room_id")
        sessions = list_study_sessions(room_id=room_id)
        return jsonify({"success": True, "sessions": sessions}), 200

    payload = request.get_json(silent=True) or {}
    try:
        sess = schedule_study_session(user_id, payload)
        return jsonify({"success": True, "session": sess}), 201
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/sessions/<session_id>/ics", methods=["GET"])
def api_export_session_ics(session_id: str):
    try:
        ics_content = export_session_ics(session_id)
        return Response(
            ics_content,
            mimetype="text/calendar; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="study_session_{session_id}.ics"'
            },
        )
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/safety/accept", methods=["POST"])
def api_accept_safety():
    user_id = _resolve_user_id()
    try:
        profile = accept_safety_guidelines(user_id)
        return jsonify({"success": True, "profile": profile}), 200
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/safety/report", methods=["POST"])
def api_submit_report():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        report = submit_safety_report(user_id, payload)
        return jsonify({"success": True, "report": report}), 201
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/safety/block", methods=["POST"])
def api_block_user():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    blocked_user_id = str(payload.get("blocked_user_id") or "").strip()
    try:
        result = block_user(user_id, blocked_user_id)
        return jsonify({"success": True, "result": result}), 200
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/feedback", methods=["POST"])
def api_submit_feedback():
    user_id = _resolve_user_id()
    payload = request.get_json(silent=True) or {}
    try:
        result = submit_partner_feedback(user_id, payload)
        return jsonify({"success": True, "result": result}), 201
    except GroupStudyError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@group_study_bp.route("/api/group-study/reputation/<target_user_id>", methods=["GET"])
def api_get_reputation(target_user_id: str):
    rep = get_reputation_summary(target_user_id)
    return jsonify({"success": True, "reputation": rep}), 200
