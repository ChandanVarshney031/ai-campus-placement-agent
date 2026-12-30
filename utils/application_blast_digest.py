"""Weekly application blast digest generator with staleness and next actions.

Summarizes tracker funnel counts, flags stale applications needing follow-up,
and suggests concrete next actions per application.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List


def build_application_blast_digest(
    applications: List[Dict[str, Any]],
    today: date | None = None,
    stale_after_days: int = 10,
) -> Dict[str, Any]:
    """Generate a weekly digest summarizing funnel counts and stale items."""
    ref = today or date.today()
    funnel: Dict[str, int] = {}
    stale_items: List[Dict[str, Any]] = []
    upcoming_deadlines: List[Dict[str, Any]] = []

    for app in applications:
        stage = str(app.get("stage", "saved")).strip().lower()
        funnel[stage] = funnel.get(stage, 0) + 1

        company = str(app.get("company", "Unknown")).strip()
        role = str(app.get("role", "")).strip()

        last_updated = str(app.get("last_updated", "")).strip()
        if last_updated and stage not in ("offer", "rejected", "withdrawn"):
            try:
                age = (ref - date.fromisoformat(last_updated)).days
                if age >= stale_after_days:
                    stale_items.append(
                        {
                            "company": company,
                            "role": role,
                            "stage": stage,
                            "days_stale": age,
                            "suggested_action": "Send a polite follow-up email or check portal status.",
                        }
                    )
            except ValueError:
                pass

        deadline = str(app.get("deadline", "")).strip()
        if deadline:
            try:
                days_left = (date.fromisoformat(deadline) - ref).days
                if 0 <= days_left <= 7:
                    upcoming_deadlines.append(
                        {
                            "company": company,
                            "role": role,
                            "deadline": deadline,
                            "days_left": days_left,
                        }
                    )
            except ValueError:
                pass

    upcoming_deadlines.sort(key=lambda item: item["days_left"])
    stale_items.sort(key=lambda item: -item["days_stale"])

    return {
        "total_applications": len(applications),
        "funnel_counts": funnel,
        "stale_count": len(stale_items),
        "stale_applications": stale_items,
        "upcoming_deadlines": upcoming_deadlines,
    }
