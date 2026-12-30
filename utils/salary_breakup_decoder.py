from typing import Any, Dict, List


COMPONENT_TOOLTIPS: Dict[str, str] = {
    "basic": "Core fixed pay (usually 40-50% of CTC). Fully taxable and used to calculate EPF and Gratuity.",
    "hra": "House Rent Allowance. Can be partially tax-exempt under the Old Tax Regime if you pay rent.",
    "special_allowance": "Balancing fixed component to reach your gross salary. 100% taxable.",
    "employer_pf": "Employer's 12% EPF contribution (or Rs 1,800/mo if capped). Part of CTC, not paid in monthly in-hand.",
    "employee_pf": "Your 12% EPF contribution deducted from gross salary into your retirement PF account.",
    "gratuity": "4.81% of Basic under the Payment of Gratuity Act. Typically payable only after 5 years of continuous service.",
    "standard_deduction": "Flat tax deduction on salary income (Rs 75,000 in New Regime, Rs 50,000 in Old Regime).",
    "professional_tax": "State-level employment tax (typically Rs 200/month or Rs 2,400/year in most Indian states).",
    "variable_bonus": "Performance-linked pay. Not guaranteed every month; depends on company and individual ratings.",
    "joining_bonus": "One-time payout in Year 1. Usually carries a 12-24 month clawback clause if you leave early.",
}


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        num = float(val)
        return max(0.0, num)
    except (TypeError, ValueError):
        return default


def _estimate_annual_income_tax_new_regime(taxable_income: float) -> float:
    """Simplified India New Tax Regime slab estimate (with Rs 75,000 standard deduction applied)."""
    if taxable_income <= 700000:
        return 0.0
    slabs = [
        (300000, 0.0),
        (700000, 0.05),
        (1000000, 0.10),
        (1200000, 0.15),
        (1500000, 0.20),
        (float("inf"), 0.30),
    ]
    tax = 0.0
    prev = 0.0
    for limit, rate in slabs:
        if taxable_income <= prev:
            break
        band = min(taxable_income, limit) - prev
        tax += band * rate
        prev = limit
    return round(tax * 1.04, 2)  # 4% Health & Education Cess


def decode_salary_breakup(offer: Dict[str, Any]) -> Dict[str, Any]:
    """Decode an Indian CTC offer into component-by-component annual & monthly breakdown."""
    company = str(offer.get("company_name") or "Offer").strip()
    role = str(offer.get("role_title") or "Software Engineer").strip()
    ctc = _to_float(offer.get("ctc_annual"), 1200000.0)
    basic_pct = _to_float(offer.get("basic_pct"), 40.0)
    if basic_pct <= 0 or basic_pct > 80:
        basic_pct = 40.0
    variable_annual = _to_float(offer.get("variable_annual"), 0.0)
    joining_bonus = _to_float(offer.get("joining_bonus"), 0.0)
    pf_capped = bool(offer.get("pf_capped", False))
    include_gratuity = bool(offer.get("include_gratuity", True))
    regime = str(offer.get("tax_regime") or "new").strip().lower()
    if regime not in ("new", "old"):
        regime = "new"

    fixed_ctc = max(0.0, ctc - variable_annual - joining_bonus)
    basic_annual = round(fixed_ctc * (basic_pct / 100.0), 2)
    employer_pf_annual = 21600.0 if pf_capped else round(basic_annual * 0.12, 2)
    employee_pf_annual = employer_pf_annual
    gratuity_annual = round(basic_annual * 0.0481, 2) if include_gratuity else 0.0

    gross_fixed_annual = max(0.0, fixed_ctc - employer_pf_annual - gratuity_annual)
    hra_annual = round(basic_annual * 0.40, 2)
    special_allowance_annual = max(0.0, round(gross_fixed_annual - basic_annual - hra_annual, 2))

    standard_deduction = 75000.0 if regime == "new" else 50000.0
    professional_tax = 2400.0
    taxable_income = max(0.0, gross_fixed_annual - standard_deduction - professional_tax)
    annual_tax = _estimate_annual_income_tax_new_regime(taxable_income)

    annual_in_hand_fixed = max(
        0.0,
        round(gross_fixed_annual - employee_pf_annual - professional_tax - annual_tax, 2),
    )
    monthly_in_hand_fixed = round(annual_in_hand_fixed / 12.0, 2)
    take_home_pct = round((annual_in_hand_fixed / ctc) * 100.0, 1) if ctc > 0 else 0.0

    components: List[Dict[str, Any]] = [
        {
            "key": "basic",
            "label": f"Basic Salary ({basic_pct:.0f}% of Fixed CTC)",
            "annual": basic_annual,
            "monthly": round(basic_annual / 12.0, 2),
            "category": "Cash (Taxable)",
            "tooltip": COMPONENT_TOOLTIPS["basic"],
        },
        {
            "key": "hra",
            "label": "House Rent Allowance (HRA)",
            "annual": hra_annual,
            "monthly": round(hra_annual / 12.0, 2),
            "category": "Cash (Conditional Exemption)",
            "tooltip": COMPONENT_TOOLTIPS["hra"],
        },
        {
            "key": "special_allowance",
            "label": "Special / Flexible Allowance",
            "annual": special_allowance_annual,
            "monthly": round(special_allowance_annual / 12.0, 2),
            "category": "Cash (Taxable)",
            "tooltip": COMPONENT_TOOLTIPS["special_allowance"],
        },
        {
            "key": "employer_pf",
            "label": "Employer EPF Contribution",
            "annual": employer_pf_annual,
            "monthly": round(employer_pf_annual / 12.0, 2),
            "category": "Retiral (Not in Monthly In-Hand)",
            "tooltip": COMPONENT_TOOLTIPS["employer_pf"],
        },
        {
            "key": "employee_pf",
            "label": "Employee EPF Deduction",
            "annual": -employee_pf_annual,
            "monthly": -round(employee_pf_annual / 12.0, 2),
            "category": "Deduction (Retirement)",
            "tooltip": COMPONENT_TOOLTIPS["employee_pf"],
        },
        {
            "key": "gratuity",
            "label": "Gratuity (4.81% of Basic)",
            "annual": gratuity_annual,
            "monthly": round(gratuity_annual / 12.0, 2),
            "category": "Retiral (5-Year Vesting)",
            "tooltip": COMPONENT_TOOLTIPS["gratuity"],
        },
        {
            "key": "standard_deduction",
            "label": f"Standard Deduction ({regime.title()} Regime)",
            "annual": standard_deduction,
            "monthly": round(standard_deduction / 12.0, 2),
            "category": "Tax Shield",
            "tooltip": COMPONENT_TOOLTIPS["standard_deduction"],
        },
        {
            "key": "professional_tax",
            "label": "Professional Tax",
            "annual": -professional_tax,
            "monthly": -round(professional_tax / 12.0, 2),
            "category": "Statutory Deduction",
            "tooltip": COMPONENT_TOOLTIPS["professional_tax"],
        },
        {
            "key": "variable_bonus",
            "label": "Variable / Performance Bonus",
            "annual": variable_annual,
            "monthly": round(variable_annual / 12.0, 2),
            "category": "Variable (Performance-Linked)",
            "tooltip": COMPONENT_TOOLTIPS["variable_bonus"],
        },
        {
            "key": "joining_bonus",
            "label": "One-Time Joining Bonus",
            "annual": joining_bonus,
            "monthly": 0.0,
            "category": "One-Time (Year 1 Only)",
            "tooltip": COMPONENT_TOOLTIPS["joining_bonus"],
        },
    ]

    result = {
        "company_name": company,
        "role_title": role,
        "ctc_annual": ctc,
        "fixed_ctc_annual": fixed_ctc,
        "gross_fixed_annual": gross_fixed_annual,
        "annual_tax_estimate": annual_tax,
        "annual_in_hand_fixed": annual_in_hand_fixed,
        "monthly_in_hand_fixed": monthly_in_hand_fixed,
        "take_home_pct": take_home_pct,
        "tax_regime": regime,
        "pf_capped": pf_capped,
        "include_gratuity": include_gratuity,
        "variable_annual": variable_annual,
        "joining_bonus": joining_bonus,
        "components": components,
    }
    result["hr_questions"] = generate_hr_questions(result)
    return result


def generate_hr_questions(decoded: Dict[str, Any]) -> List[str]:
    """Generate targeted questions to ask HR based on the decoded offer."""
    questions: List[str] = []
    if decoded.get("pf_capped"):
        questions.append(
            "Is EPF capped at Rs 1,800/month, and can I opt for 12% of Basic if I prefer higher tax-free retirement savings?"
        )
    else:
        questions.append(
            "Is both employer and employee EPF calculated at 12% of Basic, or is there an option to cap it at Rs 1,800/month for higher in-hand pay?"
        )

    if decoded.get("variable_annual", 0) > 0:
        questions.append(
            "What was the average percentage of the variable/performance bonus paid out to freshers over the last 2 years, and is it paid quarterly or annually?"
        )

    if decoded.get("joining_bonus", 0) > 0:
        questions.append(
            "What is the clawback period on the one-time joining bonus, and is it pro-rated if I leave before the lock-in ends?"
        )

    if decoded.get("include_gratuity"):
        questions.append(
            "Since Gratuity is included in CTC, is it payable only after 5 years of continuous service as per the Gratuity Act?"
        )

    questions.append(
        "Are medical insurance premiums and relocation/meal allowances over and above the stated CTC, or deducted from it?"
    )
    return questions


def compare_salary_offers(offers: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Decode and compare multiple offers side by side."""
    decoded_list = [decode_salary_breakup(o) for o in (offers or [])]
    if not decoded_list:
        return {"offers": [], "best_monthly_in_hand": None, "best_ctc": None}

    best_in_hand = max(decoded_list, key=lambda x: x["monthly_in_hand_fixed"])
    best_ctc = max(decoded_list, key=lambda x: x["ctc_annual"])
    return {
        "offers": decoded_list,
        "best_monthly_in_hand": best_in_hand["company_name"],
        "best_ctc": best_ctc["company_name"],
    }
