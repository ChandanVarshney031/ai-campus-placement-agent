import re
from flask import Blueprint, Response, jsonify, render_template, request

from utils.jd_gap_analyzer_engine import (
    MAX_INPUT_CHARS,
    JdGapAnalyzerError,
    analyze_jd_resume_gap,
)

jd_gap_analyzer_bp = Blueprint("jd_gap_analyzer", __name__)


@jd_gap_analyzer_bp.route("/jd-gap-analyzer", methods=["GET"])
def jd_gap_analyzer_page():
    """Render the interactive JD vs. Resume ATS skill-gap analyzer page."""
    return render_template("jd_gap_analyzer.html", max_input_chars=MAX_INPUT_CHARS)


@jd_gap_analyzer_bp.route("/api/jd-gap/analyze", methods=["POST"])
def api_analyze_jd_gap():
    """Analyze pasted job description and resume text for ATS keyword gaps."""
    payload = request.get_json(silent=True) or {}
    try:
        report = analyze_jd_resume_gap(payload)
        return jsonify({"success": True, "report": report}), 200
    except JdGapAnalyzerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@jd_gap_analyzer_bp.route("/api/jd-gap/export.md", methods=["POST"])
def api_export_jd_gap_markdown():
    """Export the JD vs. Resume ATS skill-gap audit as a Markdown document."""
    payload = request.get_json(silent=True) or {}
    try:
        report = analyze_jd_resume_gap(payload)
        slug = (
            re.sub(r"[^A-Za-z0-9_-]+", "_", report["target_role"]).strip("_")
            or "JD_Resume_Gap_Report"
        )
        return Response(
            report["markdown_export"],
            mimetype="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{slug}_Gap_Report.md"'
            },
        )
    except JdGapAnalyzerError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code