"""Questions-to-ask-interviewer generator tailored by role and interview stage."""
from __future__ import annotations

from typing import Dict, List


STAGE_QUESTIONS: Dict[str, List[str]] = {
    "recruiter": [
        "What does the remaining interview loop and timeline look like?",
        "Is this a newly created role or a backfill?",
    ],
    "technical": [
        "What is the most challenging engineering problem your team solved recently?",
        "How do code reviews and on-call responsibilities work on this team?",
    ],
    "hiring_manager": [
        "What would make a new hire clearly successful in their first 90 days?",
        "How does the team prioritize between product roadmap and reliability work?",
    ],
}


def generate_interviewer_questions(stage: str = "technical", role: str = "Software Engineer") -> Dict[str, object]:
    key = stage.strip().lower()
    questions = list(STAGE_QUESTIONS.get(key, STAGE_QUESTIONS["technical"]))
    return {"stage": key, "role": role, "questions": questions}
