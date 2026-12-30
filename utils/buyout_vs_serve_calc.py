"""Buyout-vs-serve notice-period financial comparison calculator."""
from __future__ import annotations

from typing import Dict


def compare_buyout_vs_serve(
    monthly_current_gross: float,
    monthly_new_gross: float,
    notice_days: int,
    buyout_days: int | None = None,
) -> Dict[str, object]:
    days_to_buy = notice_days if buyout_days is None else max(0, min(buyout_days, notice_days))
    buyout_cost = round((monthly_current_gross / 30.0) * days_to_buy, 2)
    extra_earned = round(((monthly_new_gross - monthly_current_gross) / 30.0) * days_to_buy, 2)
    net_impact = round(extra_earned - buyout_cost, 2)
    return {
        "notice_days": notice_days,
        "buyout_days": days_to_buy,
        "buyout_cost": buyout_cost,
        "incremental_new_pay": extra_earned,
        "net_impact": net_impact,
        "recommendation": "consider_buyout" if net_impact >= 0 else "serve_notice",
    }
