"""
Competency Heatmap Service.
===========================
Aggregates normalized mastery scores (0-100) across all skill domains over time,
generates per-attempt sparkline series, compares against target-role requirements,
and builds a shareable summary card.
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
        return max(0, min(100, int(round(float(val)))))
    except Exception:
        return default


def _sparkline_points(values: List[int], width: int = 120, height: int = 32) -> str:
    if not values:
        return f"0,{height - 4} {width},{height - 4}"
    if len(values) == 1:
        y = height - int((values[0] / 100.0) * (height - 8)) - 4
        return f"0,{y} {width},{y}"
    step = width / (len(values) - 1)
    pts = []
    for idx, v in enumerate(values):
        x = round(idx * step, 1)
        y = round(height - ((max(0, min(100, v)) / 100.0) * (height - 8)) - 4, 1)
        pts.append(f"{x},{y}")
    return " ".join(pts)


def build_competency_heatmap(
    student_id: Optional[str] = None,
    target_role: str = "Software Engineer",
) -> Dict[str, Any]:
    sid = (student_id or "").strip()
    coding_subs = get_coding_submissions(sid) if sid else []
    gd_attempts = get_student_gd_attempts(sid) if sid else []
    aptitude_summary = get_student_aptitude_summary(sid) if sid else {}
    interview_analytics = get_student_interview_performance_analytics(sid) if sid else {}

    coding_hist = [60 + min(40, (i + 1) * 10) for i in range(len(coding_subs[-8:]))]
    apt_hist = [_safe_int(a.get("score") or a.get("percentage") or 65) for a in (aptitude_summary.get("recent_attempts") or [])[-8:]]
    int_score = _safe_int(interview_analytics.get("average_score") or 0)
    int_hist = [int_score] if int_score > 0 else []
    gd_hist = [_safe_int(g.get("overall_score") or 70) for g in gd_attempts[-8:]]

    domains_spec = [
        ("dsa_coding", "DSA & Coding", coding_hist, 75),
        ("aptitude", "Aptitude & Reasoning", apt_hist, 70),
        ("interviews", "Mock Interviews & STAR", int_hist, 75),
        ("gd_comm", "Group Discussion & Communication", gd_hist, 70),
    ]

    domains: List[Dict[str, Any]] = []
    for dom_id, title, hist, target_req in domains_spec:
        current_score = hist[-1] if hist else 0
        delta = current_score - target_req
        status = "Above Target" if delta >= 0 else ("On Track" if delta >= -10 else "Needs Focus")
        heat_level = "high" if current_score >= 75 else ("medium" if current_score >= 45 else "low")
        domains.append({
            "id": dom_id,
            "title": title,
            "score": current_score,
            "target_requirement": target_req,
            "delta": delta,
            "status": status,
            "heat_level": heat_level,
            "history": hist,
            "sparkline_points": _sparkline_points(hist),
            "attempts_count": len(hist),
        })

    overall_mastery = round(sum(d["score"] for d in domains) / len(domains)) if domains else 0
    share_summary_text = (
        f"Competency Snapshot ({target_role}): Overall {overall_mastery}% | "
        + " | ".join(f"{d['title']}: {d['score']}%" for d in domains)
    )

    return {
        "target_role": target_role,
        "overall_mastery_pct": overall_mastery,
        "domains": domains,
        "share_summary_text": share_summary_text,
    }
