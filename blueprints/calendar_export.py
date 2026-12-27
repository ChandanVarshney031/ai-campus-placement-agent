from datetime import date, timedelta
from flask import Blueprint, Response, jsonify, render_template, request

from utils.ics_builder import (
    ICSBuilderError,
    build_schedule_events,
    generate_ics_calendar,
)

calendar_export_bp = Blueprint("calendar_export", __name__)


@calendar_export_bp.route("/calendar-export", methods=["GET"])
def calendar_export_page():
    today = date.today()
    default_start = today.isoformat()
    default_drive_date = (today + timedelta(days=7)).isoformat()
    return render_template(
        "calendar_export.html",
        default_start_date=default_start,
        default_drive_date=default_drive_date,
    )


@calendar_export_bp.route("/api/calendar/preview", methods=["POST"])
def api_preview_calendar_schedule():
    payload = request.get_json(silent=True) or {}
    try:
        events = build_schedule_events(payload)
        serialized = [
            {
                "uid": ev["uid"],
                "category": ev["category"],
                "summary": ev["summary"],
                "start": ev["start_dt"].strftime("%Y-%m-%d %H:%M"),
                "end": ev["end_dt"].strftime("%Y-%m-%d %H:%M"),
                "location": ev["location"],
                "status": ev.get("status", "CONFIRMED"),
                "sequence": ev.get("sequence", 0),
                "reminder_minutes": ev["reminder_minutes"],
            }
            for ev in events
        ]
        drive_count = sum(1 for e in events if e["category"] == "COMPANY_DRIVE")
        study_count = sum(1 for e in events if e["category"] == "STUDY_BLOCK")
        return (
            jsonify(
                {
                    "success": True,
                    "total_events": len(serialized),
                    "drive_events_count": drive_count,
                    "study_events_count": study_count,
                    "events": serialized,
                }
            ),
            200,
        )
    except ICSBuilderError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@calendar_export_bp.route("/api/calendar/export-ics", methods=["POST"])
def api_export_ics_bundle():
    payload = request.get_json(silent=True) or {}
    try:
        ics_content = generate_ics_calendar(payload)
        return Response(
            ics_content,
            mimetype="text/calendar; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="campus_placement_schedule.ics"'
            },
        )
    except ICSBuilderError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
