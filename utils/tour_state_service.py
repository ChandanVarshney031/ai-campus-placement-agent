"""Onboarding tour state machine (seen/dismissed/completed) with replay support.

Prevents annoying tour retriggers across logins while letting students replay
any feature walkthrough from the Help menu.
"""

from __future__ import annotations

from typing import Dict


VALID_TOUR_STATES = ("unseen", "in_progress", "dismissed", "completed")


def should_auto_show_tour(state: str = "unseen") -> bool:
    """Return True only when the user has not yet seen, dismissed, or completed the tour."""
    return (state or "unseen").strip().lower() == "unseen"


def update_tour_state(
    tour_states: Dict[str, str],
    tour_id: str,
    new_state: str,
) -> Dict[str, str]:
    """Return a copy of tour_states with tour_id updated to a valid state."""
    norm_state = new_state.strip().lower()
    if norm_state not in VALID_TOUR_STATES:
        raise ValueError(f"Invalid tour state: {new_state}")
    updated = dict(tour_states)
    updated[tour_id.strip().lower()] = norm_state
    return updated
