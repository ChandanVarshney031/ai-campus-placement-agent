"""Reverse-interview question bank for evaluating engineering roles and teams."""
from __future__ import annotations

from typing import Dict, List


QUESTION_BANK: Dict[str, List[str]] = {
    "role": [
        "What problem will occupy most of my first 90 days?",
        "How is success measured for this role after 6 months?",
    ],
    "team": [
        "How do you balance shipping velocity with code quality and tech debt?",
        "How are architectural decisions debated and documented?",
    ],
    "growth": [
        "What did the last person who grew rapidly on this team do differently?",
        "How often do engineers receive structured feedback and mentorship?",
    ],
}


def get_reverse_interview_questions(categories: List[str] | None = None) -> Dict[str, List[str]]:
    if not categories:
        return {k: list(v) for k, v in QUESTION_BANK.items()}
    return {
        c.lower(): list(QUESTION_BANK[c.lower()])
        for c in categories
        if c.lower() in QUESTION_BANK
    }
