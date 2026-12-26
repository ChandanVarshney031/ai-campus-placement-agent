from flask import Blueprint, jsonify, render_template, request

from utils.rejection_feedback_service import (
    RejectionFeedbackError,
    generate_rejection_feedback_drafts,
    get_rejection_feedback_guidance,
)

rejection_feedback_bp = Blueprint("rejection_feedback", __name__)


@rejection_feedback_bp.route("/rejection-feedback", methods=["GET"])
def rejection_feedback_page():
    """Render the Post-Rejection Feedback Request Generator & Guide page (#2711)."""
    guidance = get_rejection_feedback_guidance()
    return render_template(
        "rejection_feedback.html",
        reply_not_guaranteed=guidance["reply_not_guaranteed"],
        when_to_send=guidance["when_to_send"],
        tone_guidance=guidance["tone_guidance"],
        round_options=guidance["round_options"],
        tones=guidance["tones"],
    )


@rejection_feedback_bp.route("/api/rejection-feedback/guidance", methods=["GET"])
def api_rejection_feedback_guidance():
    """Return tone, timing, and reply-expectation guidance."""
    return jsonify({"success": True, **get_rejection_feedback_guidance()}), 200


@rejection_feedback_bp.route("/api/rejection-feedback/generate", methods=["POST"])
def api_generate_rejection_feedback():
    """Generate both recruiter and interviewer post-rejection feedback request emails."""
    payload = request.get_json(silent=True) or {}
    try:
        drafts = generate_rejection_feedback_drafts(payload)
        return jsonify({"success": True, "drafts": drafts}), 200
    except RejectionFeedbackError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
