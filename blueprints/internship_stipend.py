"""
Internship Stipend Guide & Net Cost Calculator Blueprint (#2713)
================================================================
Serves approximate internship stipend ranges, college-rule guidance, a monthly
net gain/loss calculator (comparing stipend + reimbursements against relocation,
travel, and living expenses), and editable outreach message templates.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from utils.internship_stipend_service import (
    calculate_stipend_net_balance,
    load_internship_stipend_guide,
)

internship_stipend_bp = Blueprint("internship_stipend", __name__)


@internship_stipend_bp.route("/internship-stipend", methods=["GET"])
def internship_stipend_page():
    """Render the Internship Stipend Guide, Net Cost Calculator, and Message Templates."""
    guide = load_internship_stipend_guide()
    sample_calc = calculate_stipend_net_balance(
        monthly_stipend=25000,
        monthly_reimbursement=0,
        monthly_living_cost=14000,
        monthly_travel_cost=2500,
        one_time_relocation_cost=6000,
        duration_months=2,
    )
    return render_template(
        "internship_stipend.html",
        guide=guide,
        initial_calc=sample_calc,
    )


@internship_stipend_bp.route("/api/internship-stipend/guide", methods=["GET"])
def api_internship_stipend_guide():
    """Return approximate stipend ranges, college rule reminder, and message templates."""
    guide = load_internship_stipend_guide()
    return jsonify({"success": True, **guide}), 200


@internship_stipend_bp.route("/api/internship-stipend/calculate", methods=["POST"])
def api_calculate_internship_stipend():
    """Calculate net monthly gain or loss from stipend and expense inputs."""
    payload = request.get_json(silent=True) or request.form.to_dict() or {}
    result = calculate_stipend_net_balance(
        monthly_stipend=payload.get("monthly_stipend", 0),
        monthly_reimbursement=payload.get("monthly_reimbursement", 0),
        monthly_living_cost=payload.get("monthly_living_cost", 0),
        monthly_travel_cost=payload.get("monthly_travel_cost", 0),
        one_time_relocation_cost=payload.get("one_time_relocation_cost", 0),
        other_monthly_cost=payload.get("other_monthly_cost", 0),
        duration_months=payload.get("duration_months", 2),
    )
    return jsonify({"success": True, "calculation": result}), 200
