from flask import Blueprint, jsonify, render_template, request, session

from utils.eligibility_rules_store import (
    ALLOWED_BRANCHES,
    EligibilityRuleError,
    create_company_rule,
    delete_company_rule,
    evaluate_student_eligibility,
    list_company_rules,
    resolve_guest_user_id,
    seed_default_rules_if_empty,
)

eligibility_checker_bp = Blueprint("eligibility_checker", __name__)


@eligibility_checker_bp.route("/eligibility-checker", methods=["GET"])
def eligibility_checker_page():
    """Render the campus company eligibility checker workbench."""
    user_id = resolve_guest_user_id(session)
    seed_default_rules_if_empty(user_id)
    selectable_branches = [b for b in ALLOWED_BRANCHES if b != "ALL"]
    return render_template(
        "eligibility_checker.html",
        branches=selectable_branches,
        all_branch_options=ALLOWED_BRANCHES,
    )


@eligibility_checker_bp.route("/api/eligibility/rules", methods=["GET"])
def api_list_eligibility_rules():
    """List saved company eligibility cutoff rules for the current session."""
    user_id = resolve_guest_user_id(session)
    seed_default_rules_if_empty(user_id)
    rules = list_company_rules(user_id)
    return jsonify({"success": True, "count": len(rules), "rules": rules}), 200


@eligibility_checker_bp.route("/api/eligibility/rules", methods=["POST"])
def api_create_eligibility_rule():
    """Create a new company eligibility cutoff rule in SQLite."""
    user_id = resolve_guest_user_id(session)
    payload = request.get_json(silent=True) or {}
    try:
        rule = create_company_rule(user_id, payload)
        return jsonify({"success": True, "rule": rule}), 201
    except EligibilityRuleError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@eligibility_checker_bp.route("/api/eligibility/rules/<int:rule_id>", methods=["DELETE"])
def api_delete_eligibility_rule(rule_id: int):
    """Delete a saved company eligibility rule owned by the current session."""
    user_id = resolve_guest_user_id(session)
    deleted = delete_company_rule(user_id, rule_id)
    if not deleted:
        return jsonify({"success": False, "message": "Rule not found."}), 404
    return jsonify({"success": True, "deleted_id": rule_id}), 200


@eligibility_checker_bp.route("/api/eligibility/evaluate", methods=["POST"])
def api_evaluate_eligibility():
    """Evaluate a student profile against all saved company cutoffs."""
    user_id = resolve_guest_user_id(session)
    seed_default_rules_if_empty(user_id)
    payload = request.get_json(silent=True) or {}
    try:
        report = evaluate_student_eligibility(user_id, payload)
        return jsonify({"success": True, "report": report}), 200
    except EligibilityRuleError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code