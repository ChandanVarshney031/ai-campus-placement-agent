from flask import Blueprint, jsonify, render_template, request

from utils.offer_extension_service import (
    OfferExtensionError,
    generate_offer_extension_draft,
    get_offer_extension_guidance,
)

offer_extension_bp = Blueprint("offer_extension", __name__)


@offer_extension_bp.route("/offer-extension", methods=["GET"])
def offer_extension_page():
    """Render the Offer Decision Deadline Extension generator and guidance page (#2712)."""
    guidance = get_offer_extension_guidance()
    return render_template(
        "offer_extension.html",
        extension_tips=guidance["extension_tips"],
        what_not_to_say=guidance["what_not_to_say"],
        do_checklist=guidance["do_checklist"],
        reason_options=guidance["reason_options"],
        tones=guidance["tones"],
        comparison_links=guidance["comparison_links"],
    )


@offer_extension_bp.route("/api/offer-extension/guidance", methods=["GET"])
def api_offer_extension_guidance():
    """Return curated tips, do/don't rules, and offer comparison links."""
    return jsonify({"success": True, **get_offer_extension_guidance()}), 200


@offer_extension_bp.route("/api/offer-extension/generate", methods=["POST"])
def api_generate_offer_extension_draft():
    """Generate a non-committal offer deadline extension email draft."""
    payload = request.get_json(silent=True) or {}
    try:
        draft = generate_offer_extension_draft(payload)
        return jsonify({"success": True, "draft": draft}), 200
    except OfferExtensionError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
