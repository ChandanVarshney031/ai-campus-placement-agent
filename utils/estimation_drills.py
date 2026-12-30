"""Back-of-the-envelope estimation and planning drill helpers."""
from __future__ import annotations

from typing import Dict


def estimate_qps(daily_active_users: int, requests_per_user_per_day: float, peak_factor: float = 3.0) -> Dict[str, float]:
    total_daily = max(0.0, daily_active_users * requests_per_user_per_day)
    avg_qps = total_daily / 86400.0
    peak_qps = avg_qps * max(1.0, peak_factor)
    return {
        "total_daily_requests": round(total_daily, 2),
        "avg_qps": round(avg_qps, 2),
        "peak_qps": round(peak_qps, 2),
    }
