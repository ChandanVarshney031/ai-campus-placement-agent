"""
Internship Stipend vs. Living Cost Guide & Calculator Service (#2713).

Loads approximate stipend ranges, college-rule reminders, reasonable asks, and
editable message templates from `data/internship_stipend_guide.json`, and
computes net monthly gain or loss from stipend, travel, relocation, and living costs.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FILE_PATH = PROJECT_ROOT / "data" / "internship_stipend_guide.json"


class InternshipStipendDataError(ValueError):
    """Raised when `data/internship_stipend_guide.json` is missing or invalid."""


def load_internship_stipend_guide(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Loads and validates curated internship stipend ranges and templates."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.exists():
        raise InternshipStipendDataError(f"Stipend guide data file not found at {target}")

    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        raise InternshipStipendDataError(f"Invalid JSON in {target}: {exc}") from exc

    if not isinstance(payload, dict):
        raise InternshipStipendDataError("Stipend guide data must be a JSON object.")

    if not str(payload.get("last_reviewed") or "").strip():
        raise InternshipStipendDataError("Missing 'last_reviewed' date in stipend guide.")
    if "approximate" not in str(payload.get("approximate_label") or "").lower():
        raise InternshipStipendDataError("Ranges must be explicitly labelled approximate.")
    if "college" not in str(payload.get("college_rules_note") or "").lower():
        raise InternshipStipendDataError("Guide must mention checking college rules on internships.")

    ranges = payload.get("stipend_ranges") or []
    templates = payload.get("message_templates") or []
    if not ranges or not templates:
        raise InternshipStipendDataError("Stipend guide must include stipend_ranges and message_templates.")

    return copy.deepcopy(payload)


def _to_non_negative_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    return max(0.0, num)


def calculate_stipend_net_balance(
    *,
    monthly_stipend: Any = 0,
    monthly_reimbursement: Any = 0,
    monthly_living_cost: Any = 0,
    monthly_travel_cost: Any = 0,
    one_time_relocation_cost: Any = 0,
    other_monthly_cost: Any = 0,
    duration_months: Any = 2,
) -> Dict[str, Any]:
    """
    Calculates net monthly gain or loss for an internship after accounting for
    monthly living, daily travel, amortized relocation, and other costs.
    """
    stipend = _to_non_negative_float(monthly_stipend)
    reimbursement = _to_non_negative_float(monthly_reimbursement)
    living = _to_non_negative_float(monthly_living_cost)
    travel = _to_non_negative_float(monthly_travel_cost)
    relocation = _to_non_negative_float(one_time_relocation_cost)
    other = _to_non_negative_float(other_monthly_cost)

    try:
        months = max(1, min(24, int(round(float(duration_months or 2)))))
    except (TypeError, ValueError):
        months = 2

    monthly_relocation_amortized = round(relocation / months, 2)
    total_monthly_inflow = round(stipend + reimbursement, 2)
    total_monthly_cost = round(living + travel + monthly_relocation_amortized + other, 2)
    net_monthly_balance = round(total_monthly_inflow - total_monthly_cost, 2)
    total_duration_net = round(net_monthly_balance * months, 2)

    if net_monthly_balance > 0:
        outcome = "gain"
        outcome_label = "Net Monthly Gain"
    elif net_monthly_balance < 0:
        outcome = "loss"
        outcome_label = "Net Monthly Loss"
    else:
        outcome = "break_even"
        outcome_label = "Break-Even"

    return {
        "duration_months": months,
        "monthly_stipend": round(stipend, 2),
        "monthly_reimbursement": round(reimbursement, 2),
        "total_monthly_inflow": total_monthly_inflow,
        "monthly_living_cost": round(living, 2),
        "monthly_travel_cost": round(travel, 2),
        "one_time_relocation_cost": round(relocation, 2),
        "monthly_relocation_amortized": monthly_relocation_amortized,
        "other_monthly_cost": round(other, 2),
        "total_monthly_cost": total_monthly_cost,
        "net_monthly_balance": net_monthly_balance,
        "total_duration_net": total_duration_net,
        "outcome": outcome,
        "outcome_label": outcome_label,
    }
