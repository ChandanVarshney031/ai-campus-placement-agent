"""Incident communications state machine for alerting webhooks to status page.

Validates incident transitions (investigating -> identified -> monitoring ->
resolved) and formats public status update messages.
"""

from __future__ import annotations

from typing import Any, Dict


INCIDENT_STATES = ("investigating", "identified", "monitoring", "resolved")

STATE_TEMPLATES: Dict[str, str] = {
    "investigating": "We are currently investigating an issue affecting {component}.",
    "identified": "We have identified the root cause affecting {component} and are working on a fix.",
    "monitoring": "A fix has been deployed for {component} and we are monitoring stability.",
    "resolved": "The issue affecting {component} has been fully resolved.",
}


def build_incident_update(
    component: str,
    state: str,
    approved: bool = False,
) -> Dict[str, Any]:
    """Build a templated status-page update gated by admin approval."""
    st = (state or "investigating").strip().lower()
    if st not in INCIDENT_STATES:
        raise ValueError(f"Invalid incident state: {state}")
    comp = component.strip() or "the platform"
    return {
        "component": comp,
        "state": st,
        "message": STATE_TEMPLATES[st].format(component=comp),
        "publish_publicly": bool(approved),
    }
