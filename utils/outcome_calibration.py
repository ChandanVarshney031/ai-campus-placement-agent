"""Post-interview outcome calibration helpers linking scores to selections.

Computes simple offer/selection rates across score bands for periodic
calibration reports.
"""

from __future__ import annotations

from typing import Dict, List


def compute_calibration_report(outcomes: List[Dict[str, object]]) -> Dict[str, object]:
    """Aggregate offer rates for low (<60), mid (60-79), and high (>=80) score bands."""
    bands: Dict[str, Dict[str, int]] = {
        "low": {"total": 0, "offers": 0},
        "mid": {"total": 0, "offers": 0},
        "high": {"total": 0, "offers": 0},
    }
    for row in outcomes:
        score = float(row.get("score", 0.0))
        status = str(row.get("status", "")).strip().lower()
        key = "high" if score >= 80.0 else ("mid" if score >= 60.0 else "low")
        bands[key]["total"] += 1
        if status == "offer":
            bands[key]["offers"] += 1

    report: Dict[str, Dict[str, object]] = {}
    for band, counts in bands.items():
        total = counts["total"]
        rate = round((counts["offers"] / total) * 100.0, 1) if total > 0 else 0.0
        report[band] = {"total": total, "offers": counts["offers"], "offer_rate_pct": rate}
    return report
