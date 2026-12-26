"""
Offer Announcement Post Generator Blueprint (#2432)
=================================================
Serves a privacy-safe campus-group and LinkedIn offer announcement composer
with an always-visible confidentiality reminder and zero automatic insertion
of CTC/package numbers.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from utils.offer_announcement_service import (
    CONFIDENTIALITY_CHECKLIST,
    CONFIDENTIALITY_REMINDER,
    OfferAnnouncementError,
    generate_offer_announcement_posts,
)

offer_announcement_bp = Blueprint("offer_announcement", __name__)


@offer_announcement_bp.route("/offer-announcement", methods=["GET"])
def offer_announcement_page():
    """Renders the offer announcement composer with confidentiality reminder."""
    prefill_company = (request.args.get("company") or "").strip()[:120]
    prefill_role = (request.args.get("role") or "").strip()[:120]
    return render_template(
        "offer_announcement.html",
        confidentiality_reminder=CONFIDENTIALITY_REMINDER,
        confidentiality_checklist=CONFIDENTIALITY_CHECKLIST,
        prefill_company=prefill_company,
        prefill_role=prefill_role,
    )


@offer_announcement_bp.route("/api/offer-announcement/generate", methods=["POST"])
def api_generate_offer_announcement():
    """Generates editable campus group and LinkedIn offer announcement drafts."""
    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON object payload is required."}), 400

    try:
        result = generate_offer_announcement_posts(payload)
        return jsonify({"success": True, **result}), 200
    except OfferAnnouncementError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
