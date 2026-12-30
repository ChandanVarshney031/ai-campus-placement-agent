"""
"Day Before" One-Pager Generator Service.
=========================================
Generates a concise HTML + PDF pre-interview one-pager per scheduled interview,
deduplicating warm-up questions against past interview sessions.
"""

import io
import re
from typing import Any, Dict, List, Optional, Set

DEFAULT_WARMUP_QUESTIONS = [
    "Walk me through your most impactful project and the hardest trade-off you made.",
    "Tell me about a time you resolved a disagreement or blocker in a team.",
    "How would you design a rate limiter or caching layer for a high-traffic API?",
    "Explain how database indexing works and when an index can hurt write performance.",
    "What is a technical mistake you made recently and what did you change afterward?",
]


def _normalize_q(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def build_day_before_one_pager(
    company_name: str,
    target_role: str,
    interview_date: str = "",
    past_questions: Optional[List[str]] = None,
    candidate_questions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Builds a 'Day Before' one-pager with questions deduplicated against past sessions.
    """
    seen: Set[str] = {_normalize_q(q) for q in (past_questions or []) if q}
    pool = list(candidate_questions or []) + list(DEFAULT_WARMUP_QUESTIONS)
    deduped_questions: List[str] = []

    for q in pool:
        norm = _normalize_q(q)
        if norm and norm not in seen:
            seen.add(norm)
            deduped_questions.append(q.strip())
        if len(deduped_questions) >= 5:
            break

    return {
        "company_name": (company_name or "Target Company").strip(),
        "target_role": (target_role or "Software Engineer").strip(),
        "interview_date": (interview_date or "Scheduled Interview").strip(),
        "warmup_questions": deduped_questions,
        "checklist": [
            "Review 2 STAR stories with measurable outcomes.",
            "Re-read your resume projects and key metrics.",
            "Prepare 2 thoughtful questions for the interviewer.",
            "Test audio, video, and quiet environment 15 minutes early.",
        ],
    }


def generate_day_before_pdf(one_pager: Dict[str, Any]) -> bytes:
    """Generates a clean PDF byte payload for the Day Before one-pager."""
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    y = 750
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, f"Day Before One-Pager: {one_pager.get('company_name')}")
    y -= 22
    c.setFont("Helvetica", 11)
    c.drawString(50, y, f"Role: {one_pager.get('target_role')}  |  Date: {one_pager.get('interview_date')}")
    y -= 30

    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "Fresh Warm-Up Questions (Deduped vs. Past Sessions):")
    y -= 18
    c.setFont("Helvetica", 10)
    for idx, q in enumerate(one_pager.get("warmup_questions") or [], start=1):
        c.drawString(60, y, f"{idx}. {q[:95]}")
        y -= 16

    y -= 14
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "Day-Before Checklist:")
    y -= 18
    c.setFont("Helvetica", 10)
    for item in one_pager.get("checklist") or []:
        c.drawString(60, y, f"- {item}")
        y -= 16

    c.showPage()
    c.save()
    return buf.getvalue()
