"""Account-takeover risk scoring heuristics (new device, geo jump, velocity).

Computes a 0-100 session anomaly risk score and recommends alert/step-up actions.
"""

from __future__ import annotations

from typing import Any, Dict, List


def score_session_risk(
    new_device: bool,
    geo_changed: bool,
    impossible_travel: bool = False,
    sensitive_action: bool = False,
) -> Dict[str, Any]:
    """Compute account-takeover risk score and recommended defense action."""
    score = 0
    signals: List[str] = []
    if new_device:
        score += 25
        signals.append("new_device")
    if geo_changed:
        score += 25
        signals.append("geo_changed")
    if impossible_travel:
        score += 40
        signals.append("impossible_travel")
    if sensitive_action:
        score += 20
        signals.append("sensitive_action")

    score = min(100, score)
    if score >= 60:
        action = "require_step_up_and_alert"
    elif score >= 30:
        action = "send_security_alert"
    else:
        action = "allow"
    return {"risk_score": score, "signals": signals, "recommended_action": action}
