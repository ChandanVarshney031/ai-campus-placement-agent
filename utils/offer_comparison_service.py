"""
Private Job Offers Comparison Service (#330).

Allows students to record, manage, and privately compare job offers side-by-side:
- Key parameters:
  1. Base Salary & Guaranteed Annual Compensation
  2. Signing Bonus & Performance Bonuses
  3. Equity / Stock Options / RSUs
  4. Work Arrangement (Remote, Hybrid, On-site) & Location
  5. Benefits (Health Insurance, Relocation, Learning Stipend, 401k/PF match)
  6. Response / Offer Acceptance Deadline
  7. Personal Notes & Tradeoffs

Privacy & Multi-Tenancy:
- Strictly private: Offers are tied to student_id and never visible to other candidates or campus recruiters.
- Side-by-side metric comparison, annualized total compensation calculator, and deadline alerts.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import uuid
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

PAY_PERIOD_MULTIPLIERS: Dict[str, float] = {
    "annual": 1.0,
    "yearly": 1.0,
    "monthly": 12.0,
    "weekly": 52.0,
    "hourly": 2080.0,
}


def normalize_to_annual(amount: Any, pay_period: str = "annual") -> Dict[str, Any]:
    """
    Normalizes a compensation component to an annual basis for consistent comparison,
    while preserving the original amount and explicit pay period for display.
    """
    raw_val = _safe_non_negative_float(amount, 0.0)
    period = (pay_period or "annual").strip().lower()
    if period not in PAY_PERIOD_MULTIPLIERS:
        period = "annual"
    canonical_period = "annual" if period == "yearly" else period
    annual_val = round(raw_val * PAY_PERIOD_MULTIPLIERS[period], 2)
    return {
        "original_amount": raw_val,
        "original_period": canonical_period,
        "annual_amount": annual_val,
        "normalized_period": "annual",
        "period_note": f"{canonical_period} (normalized to annual: {annual_val:,.2f})" if canonical_period != "annual" else "annual",
    }


def get_db_connection():
    from utils.database import get_db_connection as _get_db_connection
    return _get_db_connection()


def init_job_offers_table():
    """Initializes the job offers table if missing."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS student_job_offers (
                id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                company_name TEXT NOT NULL,
                role_title TEXT NOT NULL,
                location TEXT,
                work_mode TEXT DEFAULT 'Hybrid',
                base_salary REAL NOT NULL,
                bonus REAL DEFAULT 0,
                equity_annual REAL DEFAULT 0,
                benefits_summary TEXT,
                deadline_date TEXT,
                status TEXT DEFAULT 'Pending Decision',
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def create_job_offer(
    student_id: str,
    company_name: str,
    role_title: str,
    base_salary: float,
    bonus: float = 0.0,
    equity_annual: float = 0.0,
    location: str = "Remote",
    work_mode: str = "Hybrid",
    benefits_summary: str = "",
    deadline_date: Optional[str] = None,
    notes: str = ""
) -> Dict[str, Any]:
    """Creates a new private job offer record."""
    if not student_id:
        raise PermissionError("Authentication required.")
    if not company_name or not role_title:
        raise ValueError("Company name and role title are required.")

    init_job_offers_table()
    offer_id = f"off-{uuid.uuid4().hex[:12]}"
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO student_job_offers (
                id, student_id, company_name, role_title, location, work_mode,
                base_salary, bonus, equity_annual, benefits_summary, deadline_date, notes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                offer_id,
                student_id,
                company_name.strip(),
                role_title.strip(),
                (location or "Remote").strip(),
                (work_mode or "Hybrid").strip(),
                float(base_salary),
                float(bonus),
                float(equity_annual),
                (benefits_summary or "").strip(),
                (deadline_date or "").strip() or None,
                (notes or "").strip()
            )
        )
        conn.commit()
    finally:
        conn.close()

    return {"success": True, "offer_id": offer_id, "message": "Offer saved successfully."}


def get_student_offers(student_id: str) -> List[Dict[str, Any]]:
    """Retrieves all offers owned by the student."""
    init_job_offers_table()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM student_job_offers
            WHERE student_id = ?
            ORDER BY created_at DESC
            """,
            (student_id,)
        )
        rows = cursor.fetchall()
        offers = []
        for r in rows:
            from utils.formatters import format_package

            rec = dict(r)
            total_comp = round(rec["base_salary"] + rec["bonus"] + rec["equity_annual"], 2)
            rec["total_compensation"] = total_comp
            rec["total_compensation_formatted"] = format_package(total_comp, default="₹0 (0 LPA)")
            offers.append(rec)
        return offers
    finally:
        conn.close()


def compare_job_offers(student_id: str, offer_ids: List[str]) -> Dict[str, Any]:
    """
    Generates a side-by-side comparison of selected job offers.
    """
    if not offer_ids or len(offer_ids) < 2:
        raise ValueError("At least two offers are required for comparison.")

    all_offers = get_student_offers(student_id)
    offer_map = {o["id"]: o for o in all_offers}

    selected = []
    for oid in offer_ids:
        if oid in offer_map:
            selected.append(offer_map[oid])
        else:
            raise KeyError(f"Offer '{oid}' not found or access denied.")

    # Calculate metrics
    highest_comp = max(selected, key=lambda x: x["total_compensation"])
    highest_base = max(selected, key=lambda x: x["base_salary"])

    comparison_matrix = {
        "attributes": [
            {"label": "Company", "key": "company_name"},
            {"label": "Role", "key": "role_title"},
            {"label": "Work Mode", "key": "work_mode"},
            {"label": "Location", "key": "location"},
            {"label": "Base Salary", "key": "base_salary", "format": "currency"},
            {"label": "Bonus", "key": "bonus", "format": "currency"},
            {"label": "Equity / RSUs", "key": "equity_annual", "format": "currency"},
            {"label": "Total Compensation", "key": "total_compensation", "format": "currency"},
            {"label": "Decision Deadline", "key": "deadline_date"},
            {"label": "Benefits & Perks", "key": "benefits_summary"},
            {"label": "Notes", "key": "notes"}
        ],
        "offers": selected,
        "insights": {
            "top_total_comp": highest_comp["company_name"],
            "top_base_salary": highest_base["company_name"],
            "count": len(selected)
        }
    }

    return {"success": True, "comparison": comparison_matrix}


OFFER_COMPARISON_DISCLAIMER = (
    "Estimates only (not tax or legal advice): Normalised yearly totals, bond-risk highlights, "
    "and scores are estimates based solely on the values you entered. This tool provides no tax, "
    "legal, or financial advice—please review your official offer letters and consult a qualified advisor."
)

DEFAULT_FACTOR_WEIGHTS = {
    "learning": 25.0,
    "location": 20.0,
    "brand": 25.0,
    "growth": 30.0,
}


def _safe_non_negative_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        parsed = float(val)
        return max(0.0, parsed)
    except (ValueError, TypeError):
        return default


def _safe_non_negative_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        parsed = int(round(float(val)))
        return max(0, parsed)
    except (ValueError, TypeError):
        return default


def _safe_rating(val: Any, default: float = 5.0) -> float:
    if val is None or val == "":
        return default
    try:
        parsed = float(val)
        return max(1.0, min(10.0, parsed))
    except (ValueError, TypeError):
        return default


def _assess_bond_risk(
    bond_months: int,
    bond_penalty: float,
    notice_terms: str,
    fixed_pay: float,
) -> Dict[str, Any]:
    """Classify lock-in and financial penalty risk for a job offer."""
    reasons: List[str] = []
    penalty_pct = round((bond_penalty / fixed_pay) * 100.0, 1) if fixed_pay > 0 and bond_penalty > 0 else 0.0

    if bond_months > 0:
        reasons.append(f"{bond_months}-month service bond lock-in")
    if bond_penalty > 0:
        pct_note = f" ({penalty_pct}% of yearly fixed pay)" if fixed_pay > 0 else ""
        reasons.append(f"exit penalty of {bond_penalty:,.2f}{pct_note}")

    notice_lower = notice_terms.lower()
    mentions_bond_text = (
        "bond" in notice_lower
        and "no bond" not in notice_lower
        and "without bond" not in notice_lower
        and "0 bond" not in notice_lower
        and "zero bond" not in notice_lower
    )
    if bond_months == 0 and bond_penalty == 0 and mentions_bond_text:
        reasons.append("bond clause mentioned in notice/bond terms")

    if bond_months >= 24 or (bond_penalty > 0 and (fixed_pay == 0 or bond_penalty >= 0.25 * fixed_pay)):
        level = "high"
        label = "High Bond Risk"
    elif bond_months >= 12 or bond_penalty >= 50000 or (fixed_pay > 0 and bond_penalty >= 0.10 * fixed_pay):
        level = "moderate"
        label = "Moderate Bond Risk"
    elif bond_months > 0 or bond_penalty > 0:
        level = "low"
        label = "Low Bond Risk"
    elif mentions_bond_text:
        level = "moderate"
        label = "Moderate Bond Risk"
    else:
        level = "none"
        label = "No Bond Risk"

    return {
        "bond_risk_flag": level != "none",
        "bond_risk_level": level,
        "bond_risk_label": label,
        "bond_risk_summary": "; ".join(reasons) if reasons else "No service bond or exit penalty reported",
        "penalty_to_fixed_pct": penalty_pct,
    }


def compare_offer_breakdowns(
    offers: List[Dict[str, Any]],
    factor_weights: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Compares 2 or 3 student-entered job offers side-by-side with normalised yearly
    pay figures, bond risk highlighting, and weighted qualitative scoring.
    Uses only values entered by the student; results are estimates only.
    """
    if not isinstance(offers, list) or len(offers) < 2 or len(offers) > 3:
        raise ValueError("Please provide 2 or 3 offers to compare.")

    weights_in = factor_weights if isinstance(factor_weights, dict) else {}
    weights = {
        k: _safe_non_negative_float(weights_in.get(k), DEFAULT_FACTOR_WEIGHTS[k])
        for k in DEFAULT_FACTOR_WEIGHTS
    }
    total_weight = sum(weights.values())

    normalized_offers: List[Dict[str, Any]] = []
    for idx, raw in enumerate(offers, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"Offer {idx} must be an object.")

        company = str(raw.get("company") or raw.get("company_name") or "").strip()
        role = str(raw.get("role") or raw.get("role_title") or "").strip()
        if not company or not role:
            raise ValueError(f"Offer {idx}: company and role are required.")

        location = str(raw.get("location") or "").strip() or "Not specified"
        fixed_pay = round(_safe_non_negative_float(raw.get("fixed_pay"), 0.0), 2)
        variable_pay = round(_safe_non_negative_float(raw.get("variable_pay"), 0.0), 2)
        raw_bonus = raw.get("bonus") if raw.get("bonus") not in (None, "") else raw.get("joining_bonus")
        bonus = round(_safe_non_negative_float(raw_bonus, 0.0), 2)
        other_benefits = round(_safe_non_negative_float(raw.get("other_benefits"), 0.0), 2)
        bond_months = _safe_non_negative_int(raw.get("bond_months"), 0)
        bond_penalty = round(_safe_non_negative_float(raw.get("bond_penalty"), 0.0), 2)
        notice_terms = str(
            raw.get("notice_terms")
            or raw.get("notice_or_bond_terms")
            or raw.get("notice_bond")
            or ""
        ).strip() or "Not specified"

        guaranteed_pay = fixed_pay
        variable_and_onetime = round(variable_pay + bonus, 2)
        total_entered_ctc = round(fixed_pay + variable_pay + bonus + other_benefits, 2)
        recurring_package = round(fixed_pay + variable_pay + other_benefits, 2)

        # Normalise multi-year bond lock-ins to an annualised basis (minimum 1 year).
        lock_in_years = max(1.0, bond_months / 12.0) if bond_months > 0 else 1.0
        normalised_yearly_bonus = round(bonus / lock_in_years, 2) if bonus > 0 else 0.0
        normalised_yearly_cash = round(fixed_pay + variable_pay + normalised_yearly_bonus, 2)
        normalised_yearly_total = round(normalised_yearly_cash + other_benefits, 2)
        monthly_fixed_gross = round(fixed_pay / 12.0, 2)
        bond_annualised_penalty = round(bond_penalty / lock_in_years, 2) if bond_penalty > 0 else 0.0
        normalised_yearly_after_bond = round(max(0.0, normalised_yearly_total - bond_annualised_penalty), 2)

        bond_assessment = _assess_bond_risk(bond_months, bond_penalty, notice_terms, fixed_pay)

        ratings_in = raw.get("ratings") if isinstance(raw.get("ratings"), dict) else raw
        ratings = {
            "learning": _safe_rating(ratings_in.get("learning"), 5.0),
            "location": _safe_rating(ratings_in.get("location_score", ratings_in.get("location_rating")), 5.0),
            "brand": _safe_rating(ratings_in.get("brand"), 5.0),
            "growth": _safe_rating(ratings_in.get("growth"), 5.0),
        }

        if total_weight > 0:
            weighted_score = round(
                sum(ratings[k] * weights[k] for k in DEFAULT_FACTOR_WEIGHTS) / total_weight,
                2,
            )
        else:
            weighted_score = round(sum(ratings.values()) / len(ratings), 2)

        from utils.formatters import format_inr, format_package

        normalized_offers.append({
            "company": company,
            "role": role,
            "location": location,
            "fixed_pay": fixed_pay,
            "fixed_pay_formatted": format_package(fixed_pay, default="₹0 (0 LPA)"),
            "variable_pay": variable_pay,
            "variable_pay_formatted": format_package(variable_pay, default="₹0 (0 LPA)"),
            "bonus": bonus,
            "bonus_formatted": format_inr(bonus, symbol=True, default="₹0"),
            "joining_bonus": bonus,
            "other_benefits": other_benefits,
            "other_benefits_formatted": format_inr(other_benefits, symbol=True, default="₹0"),
            "bond_months": bond_months,
            "bond_penalty": bond_penalty,
            "bond_penalty_formatted": format_inr(bond_penalty, symbol=True, default="₹0"),
            "notice_terms": notice_terms,
            "notice_or_bond_terms": notice_terms,
            "guaranteed_pay": guaranteed_pay,
            "variable_and_onetime_pay": variable_and_onetime,
            "recurring_package": recurring_package,
            "total_entered_package": total_entered_ctc,
            "normalised_yearly_guaranteed": guaranteed_pay,
            "normalised_yearly_guaranteed_formatted": format_package(guaranteed_pay, default="₹0 (0 LPA)"),
            "normalised_yearly_bonus": normalised_yearly_bonus,
            "normalised_yearly_bonus_formatted": format_inr(normalised_yearly_bonus, symbol=True, default="₹0"),
            "normalised_yearly_cash": normalised_yearly_cash,
            "normalised_yearly_total": normalised_yearly_total,
            "normalised_yearly_total_formatted": format_package(normalised_yearly_total, default="₹0 (0 LPA)"),
            "normalised_yearly_after_bond": normalised_yearly_after_bond,
            "monthly_fixed_gross": monthly_fixed_gross,
            "is_estimate": True,
            **bond_assessment,
            "ratings": ratings,
            "weighted_score": weighted_score,
        })

    best_guaranteed = max(normalized_offers, key=lambda o: o["guaranteed_pay"])
    best_normalised = max(normalized_offers, key=lambda o: o["normalised_yearly_total"])
    best_weighted = max(normalized_offers, key=lambda o: o["weighted_score"])
    bond_risk_companies = [o["company"] for o in normalized_offers if o["bond_risk_flag"]]

    comparison_table = [
        {"key": "location", "label": "Location", "values": [o["location"] for o in normalized_offers]},
        {"key": "normalised_yearly_guaranteed", "label": "Normalised Yearly Fixed Pay (Est.)", "values": [o["normalised_yearly_guaranteed"] for o in normalized_offers]},
        {"key": "variable_pay", "label": "Yearly Variable Pay (Est.)", "values": [o["variable_pay"] for o in normalized_offers]},
        {"key": "normalised_yearly_bonus", "label": "Normalised Yearly Bonus (Est.)", "values": [o["normalised_yearly_bonus"] for o in normalized_offers]},
        {"key": "normalised_yearly_total", "label": "Normalised Yearly Package (Est.)", "values": [o["normalised_yearly_total"] for o in normalized_offers]},
        {"key": "bond_months", "label": "Bond Duration (Months)", "values": [o["bond_months"] for o in normalized_offers]},
        {"key": "bond_penalty", "label": "Bond Exit Penalty (Est.)", "values": [o["bond_penalty"] for o in normalized_offers]},
        {"key": "bond_risk_level", "label": "Bond Risk Highlight", "values": [o["bond_risk_label"] for o in normalized_offers]},
        {"key": "notice_terms", "label": "Notice Terms", "values": [o["notice_terms"] for o in normalized_offers]},
    ]

    return {
        "success": True,
        "offers": normalized_offers,
        "weights": weights,
        "comparison_table": comparison_table,
        "summary": {
            "highest_guaranteed_company": best_guaranteed["company"],
            "highest_normalised_yearly_company": best_normalised["company"],
            "highest_weighted_company": best_weighted["company"],
            "has_bond_risk_offers": bool(bond_risk_companies),
            "bond_risk_companies": bond_risk_companies,
            "is_estimate": True,
            "estimate_label": "Estimates only — not tax or legal advice",
        },
        "disclaimer": OFFER_COMPARISON_DISCLAIMER,
    }
