"""
Interview Intelligence Service.
===============================
Computes cross-session mock interview trends, per-rubric-dimension averages,
question-repeat detection, weakest-dimension spotlight with targeted practice links,
and exportable mentor reports.
"""

from typing import Any, Dict, List, Optional
from utils.database import get_student_interview_performance_analytics


def build_interview_intelligence_report(student_id: Optional[str]) -> Dict[str, Any]:
    sid = (student_id or "default_student").strip()
    analytics = get_student_interview_performance_analytics(sid) or {}
    sessions = analytics.get("sessions") or analytics.get("recent_sessions") or []

    timeline: List[Dict[str, Any]] = []
    tech_scores: List[float] = []
    comm_scores: List[float] = []
    conf_scores: List[float] = []
    seen_questions: Dict[str, int] = {}

    for s in sessions:
        tech = float(s.get("technical_score") or s.get("average_score") or 0)
        comm = float(s.get("communication_score") or s.get("hr_score") or s.get("average_score") or 0)
        conf = float(s.get("confidence_score") or s.get("average_score") or 0)
        tech_scores.append(tech)
        comm_scores.append(comm)
        conf_scores.append(conf)
        timeline.append({
            "session_id": s.get("session_id") or s.get("id") or "",
            "company_name": s.get("company_name") or "General",
            "date": s.get("date") or "",
            "average_score": round(float(s.get("average_score") or 0), 1),
            "technical": round(tech, 1),
            "communication": round(comm, 1),
            "confidence": round(conf, 1),
        })
        for q in s.get("questions") or []:
            q_text = str(q.get("question") if isinstance(q, dict) else q).strip()
            if q_text:
                seen_questions[q_text] = seen_questions.get(q_text, 0) + 1

    repeated_questions = [
        {"question": q, "count": cnt}
        for q, cnt in seen_questions.items()
        if cnt > 1
    ]

    def _avg(vals: List[float]) -> float:
        return round(sum(vals) / len(vals), 1) if vals else 0.0

    dimension_averages = {
        "Technical Accuracy": _avg(tech_scores),
        "Communication Clarity": _avg(comm_scores),
        "Confidence & Delivery": _avg(conf_scores),
    }

    weakest_dim = min(dimension_averages.items(), key=lambda kv: kv[1])
    practice_links = {
        "Technical Accuracy": "/coding-practice",
        "Communication Clarity": "/group-discussion",
        "Confidence & Delivery": "/intro-builder",
    }

    return {
        "student_id": sid,
        "total_sessions": len(timeline),
        "timeline": timeline,
        "dimension_averages": dimension_averages,
        "repeated_questions": repeated_questions,
        "weakest_dimension": {
            "name": weakest_dim[0],
            "average_score": weakest_dim[1],
            "practice_url": practice_links.get(weakest_dim[0], "/practice"),
        },
    }
