"""
Personalized "Today" Daily Mission Service.
==========================================
Generates a daily mission card from weak topics, tracker deadlines, and
streak state, with deterministic A/B-testable mission-selection variants
and daily-resurfacing dismissal keys.
"""

from datetime import datetime, timezone
import hashlib
from typing import Any, Dict, Optional
from utils.database import get_job_applications, get_student_streak
from utils.weak_topics_service import get_student_weak_topics


def assign_mission_variant(student_id: str, override: Optional[str] = None) -> str:
    """Deterministically assigns A/B mission-selection variant ('deadline_first' vs 'weak_topic_first')."""
    if override in ("deadline_first", "weak_topic_first"):
        return override
    digest = hashlib.sha256((student_id or "guest").encode("utf-8")).hexdigest()
    return "deadline_first" if int(digest[0], 16) % 2 == 0 else "weak_topic_first"


def build_daily_mission(
    student_id: Optional[str],
    variant_override: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Builds today's personalized mission card for authenticated students."""
    if not student_id:
        return None

    sid = str(student_id).strip()
    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    variant = assign_mission_variant(sid, override=variant_override)

    streak = get_student_streak(sid) or {}
    apps = get_job_applications(sid) or []
    weak_data = get_student_weak_topics(sid, include_resolved=False) or {}
    weak_topics = weak_data.get("topics") or []

    upcoming_deadline_app = next((a for a in apps if a.get("deadline_date")), None)
    top_weak = weak_topics[0] if weak_topics else None

    if variant == "deadline_first" and upcoming_deadline_app:
        mission = {
            "title": f"Prepare for {upcoming_deadline_app.get('company_name', 'Target')} deadline",
            "reason": f"Upcoming deadline on {upcoming_deadline_app.get('deadline_date')} for {upcoming_deadline_app.get('role_title', 'Role')}.",
            "cta_label": "Open Applications Hub",
            "cta_url": "/applications",
        }
    elif top_weak:
        mission = {
            "title": f"Practice weak topic: {top_weak.get('display_name') or top_weak.get('topic_key')}",
            "reason": "Targeted practice on your most frequent weak area boosts interview readiness.",
            "cta_label": "Practice Now",
            "cta_url": "/practice",
        }
    elif not streak.get("active_today"):
        mission = {
            "title": "Keep your preparation streak alive today",
            "reason": f"Current streak: {streak.get('current_streak', 0)} day(s). Complete one quick drill today.",
            "cta_label": "Go to Practice Hub",
            "cta_url": "/practice",
        }
    else:
        mission = {
            "title": "Review your placement readiness",
            "reason": "You're active today! Review your applications or try a mock interview.",
            "cta_label": "Open Practice Hub",
            "cta_url": "/practice",
        }

    return {
        **mission,
        "date": today_iso,
        "variant": variant,
        "dismiss_key": f"daily_mission_dismissed_{today_iso}",
        "current_streak": int(streak.get("current_streak") or 0),
        "active_today": bool(streak.get("active_today")),
    }
