import re
from flask import Blueprint, Response, jsonify, render_template, request

from utils.elevator_pitch_engine import (
    DEFAULT_WPM,
    MAX_WPM,
    MIN_WPM,
    TONE_PRESETS,
    ElevatorPitchError,
    build_elevator_pitch,
)

elevator_pitch_bp = Blueprint("elevator_pitch", __name__)


@elevator_pitch_bp.route("/elevator-pitch", methods=["GET"])
def elevator_pitch_page():
    """Render the interactive 45-to-90-second elevator pitch builder."""
    return render_template(
        "elevator_pitch.html",
        tone_presets=TONE_PRESETS,
        default_wpm=DEFAULT_WPM,
        min_wpm=MIN_WPM,
        max_wpm=MAX_WPM,
    )


@elevator_pitch_bp.route("/api/elevator-pitch/build", methods=["POST"])
def api_build_elevator_pitch():
    """Assemble a spoken introduction and return speaking-pace telemetry."""
    payload = request.get_json(silent=True) or {}
    try:
        report = build_elevator_pitch(payload)
        return jsonify({"success": True, "report": report}), 200
    except ElevatorPitchError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@elevator_pitch_bp.route("/api/elevator-pitch/export.md", methods=["POST"])
def api_export_elevator_pitch_markdown():
    """Export the elevator pitch cue sheet as a downloadable Markdown file."""
    payload = request.get_json(silent=True) or {}
    try:
        report = build_elevator_pitch(payload)
        slug = (
            re.sub(r"[^A-Za-z0-9_-]+", "_", report["target_role"]).strip("_")
            or "Elevator_Pitch"
        )
        return Response(
            report["markdown_export"],
            mimetype="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{slug}_Elevator_Pitch.md"'
            },
        )
    except ElevatorPitchError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code