"""Subscription dunning retry schedule and cancel-flow save-offer helpers.

Defines exponential retry windows after failed payments and suggests
retention options (pause/downgrade) during cancellation flows.
"""

from __future__ import annotations

from typing import Any, Dict, List


DUNNING_RETRY_DAYS = (1, 3, 5, 7)


def get_next_dunning_action(attempt_number: int) -> Dict[str, Any]:
    """Return the next retry delay and user notice tier for a failed payment."""
    idx = max(0, int(attempt_number) - 1)
    if idx >= len(DUNNING_RETRY_DAYS):
        return {"action": "suspend", "retry_in_days": 0, "notice": "Subscription paused due to payment failure."}
    days = DUNNING_RETRY_DAYS[idx]
    return {"action": "retry", "retry_in_days": days, "notice": f"Payment failed — retrying in {days} day(s)."}


def get_cancel_save_offers(plan_name: str) -> List[Dict[str, str]]:
    """Return retention save offers tailored for a cancelling subscriber."""
    return [
        {"offer_id": "pause_1m", "label": f"Pause {plan_name} for 1 month instead of canceling"},
        {"offer_id": "downgrade_free", "label": "Switch to Free plan and keep your saved resumes & history"},
    ]
