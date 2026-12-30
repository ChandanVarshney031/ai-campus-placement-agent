"""Freemium entitlement engine checking plan tier access to features.

Provides a single source of truth mapping plans (free/pro/institution) to
allowed features with clear upgrade hints when access is gated.
"""

from __future__ import annotations

from typing import Any, Dict, Set


PLAN_HIERARCHY: Dict[str, int] = {
    "free": 0,
    "pro": 1,
    "institution": 2,
}

FEATURE_MIN_PLAN: Dict[str, str] = {
    "resume_analysis": "free",
    "basic_aptitude": "free",
    "mock_interviews": "pro",
    "ai_roadmaps": "pro",
    "certificates": "pro",
    "cohort_analytics": "institution",
    "tpo_studio": "institution",
}


def check_entitlement(user_plan: str, feature_key: str) -> Dict[str, Any]:
    """Check whether a user's plan grants access to the requested feature."""
    plan = (user_plan or "free").strip().lower()
    required = FEATURE_MIN_PLAN.get(feature_key.strip().lower(), "free")
    allowed = PLAN_HIERARCHY.get(plan, 0) >= PLAN_HIERARCHY.get(required, 0)
    return {
        "feature": feature_key,
        "user_plan": plan,
        "required_plan": required,
        "allowed": allowed,
        "upgrade_cta": f"Upgrade to {required.title()}" if not allowed else "",
    }
