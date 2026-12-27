"""
Practice Hub Service.
=====================
Aggregates all placement drills by skill domain, computes mastery % from
existing attempt data, provides 'Continue where you left off' resume links,
and supports timed/untimed and difficulty filtering.
"""

from typing import Any, Dict, List, Optional
from utils.database import (
    get_coding_submissions,
    get_student_gd_attempts,
    get_student_interview_performance_analytics,
)
from utils.aptitude_service import get_student_aptitude_summary


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(round(float(val)))
    except Exception:
        return default


def build_practice_hub_data(
    student_id: Optional[str] = None,
    mode_filter: str = "all",
    difficulty_filter: str = "all",
) -> Dict[str, Any]:
    """
    Builds domain-grouped practice hub data with mastery %, resume links, and filters.
    """
    sid = (student_id or "").strip()
    mode = (mode_filter or "all").strip().lower()
    diff = (difficulty_filter or "all").strip().lower()

    # Gather existing attempt data safely
    coding_subs = get_coding_submissions(sid) if sid else []
    gd_attempts = get_student_gd_attempts(sid) if sid else []
    aptitude_summary = get_student_aptitude_summary(sid) if sid else {}
    interview_analytics = get_student_interview_performance_analytics(sid) if sid else {}

    coding_mastery = min(100, len(coding_subs) * 15) if coding_subs else 0
    aptitude_mastery = _safe_int(aptitude_summary.get("average_score") or (len(aptitude_summary.get("recent_attempts") or []) * 20), 0)
    interview_mastery = _safe_int(interview_analytics.get("average_score") or 0, 0)
    gd_mastery = min(100, len(gd_attempts) * 20) if gd_attempts else 0

    domains: List[Dict[str, Any]] = [
        {
            "id": "dsa_coding",
            "title": "DSA & Coding",
            "icon": "fa-code",
            "color": "#2563eb",
            "mastery_pct": coding_mastery,
            "attempts_count": len(coding_subs),
            "drills": [
                {"title": "Coding Practice Problems", "url": "/coding-practice", "mode": "untimed", "difficulty": "intermediate"},
                {"title": "Output Prediction Drills", "url": "/output-prediction", "mode": "timed", "difficulty": "beginner"},
                {"title": "Skill Verification Quizzes", "url": "/skill-quizzes", "mode": "timed", "difficulty": "advanced"},
            ],
        },
        {
            "id": "aptitude_reasoning",
            "title": "Aptitude & Reasoning",
            "icon": "fa-brain",
            "color": "#7c3aed",
            "mastery_pct": min(100, aptitude_mastery),
            "attempts_count": len(aptitude_summary.get("recent_attempts") or []),
            "drills": [
                {"title": "Quantitative & Logical Aptitude", "url": "/aptitude-practice", "mode": "timed", "difficulty": "beginner"},
                {"title": "Topic-Wise Practice", "url": "/topic-practice", "mode": "untimed", "difficulty": "intermediate"},
            ],
        },
        {
            "id": "mock_interviews",
            "title": "Mock Interviews & STAR",
            "icon": "fa-comments",
            "color": "#059669",
            "mastery_pct": min(100, interview_mastery),
            "attempts_count": _safe_int(interview_analytics.get("total_sessions") or 0, 0),
            "drills": [
                {"title": "Interview History & Sessions", "url": "/interview-history", "mode": "timed", "difficulty": "advanced"},
                {"title": "Saved Questions Practice", "url": "/interview/saved-practice", "mode": "untimed", "difficulty": "intermediate"},
                {"title": "Preparation Notes", "url": "/notes", "mode": "untimed", "difficulty": "beginner"},
            ],
        },
        {
            "id": "gd_communication",
            "title": "Group Discussion & Communication",
            "icon": "fa-users",
            "color": "#d97706",
            "mastery_pct": gd_mastery,
            "attempts_count": len(gd_attempts),
            "drills": [
                {"title": "Group Discussion Coach", "url": "/group-discussion", "mode": "timed", "difficulty": "intermediate"},
                {"title": "Self-Introduction Builder", "url": "/intro-builder", "mode": "untimed", "difficulty": "beginner"},
            ],
        },
    ]

    # Apply mode and difficulty filters to drills
    for dom in domains:
        filtered_drills = []
        for d in dom["drills"]:
            if mode != "all" and d["mode"] != mode:
                continue
            if diff != "all" and d["difficulty"] != diff:
                continue
            filtered_drills.append(d)
        dom["drills"] = filtered_drills

    # Determine "Continue where you left off" resume link
    resume_target = {"title": "Coding Practice Problems", "url": "/coding-practice", "domain": "DSA & Coding"}
    if gd_attempts:
        resume_target = {"title": "Group Discussion Coach", "url": "/group-discussion", "domain": "Group Discussion & Communication"}
    elif interview_analytics.get("total_sessions"):
        resume_target = {"title": "Interview History & Sessions", "url": "/interview-history", "domain": "Mock Interviews & STAR"}
    elif aptitude_summary.get("recent_attempts"):
        resume_target = {"title": "Quantitative & Logical Aptitude", "url": "/aptitude-practice", "domain": "Aptitude & Reasoning"}

    return {
        "domains": domains,
        "resume_target": resume_target,
        "filters": {"mode": mode, "difficulty": diff},
    }
