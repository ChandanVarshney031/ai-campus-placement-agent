from flask import Blueprint, jsonify, render_template, request

from utils.regex_sandbox_engine import (
    FLAG_MAP,
    MAX_INPUT_CHARS,
    MAX_PATTERN_CHARS,
    PLACEMENT_REGEX_PRESETS,
    RegexSandboxError,
    test_regex_pattern,
)

regex_sandbox_bp = Blueprint("regex_sandbox", __name__)


@regex_sandbox_bp.route("/regex-sandbox", methods=["GET"])
def regex_sandbox_page():
    """Render the interactive bounded-input regex sandbox workbench."""
    return render_template(
        "regex_sandbox.html",
        presets=PLACEMENT_REGEX_PRESETS,
        available_flags=sorted(FLAG_MAP.keys()),
        max_input_chars=MAX_INPUT_CHARS,
        max_pattern_chars=MAX_PATTERN_CHARS,
    )


@regex_sandbox_bp.route("/api/regex-sandbox/presets", methods=["GET"])
def api_get_regex_presets():
    """Return curated placement regex pattern presets with sample inputs."""
    return (
        jsonify(
            {
                "success": True,
                "count": len(PLACEMENT_REGEX_PRESETS),
                "presets": list(PLACEMENT_REGEX_PRESETS),
            }
        ),
        200,
    )


@regex_sandbox_bp.route("/api/regex-sandbox/test", methods=["POST"])
def api_test_regex_pattern():
    """Execute a bounded regex pattern match and return capture-group details."""
    payload = request.get_json(silent=True) or {}
    try:
        report = test_regex_pattern(payload)
        return jsonify({"success": True, "report": report}), 200
    except RegexSandboxError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code