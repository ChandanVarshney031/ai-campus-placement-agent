"""Visa-interview mock question bank for study and work visas."""
from __future__ import annotations

from typing import Dict, List


VISA_QUESTIONS: Dict[str, List[str]] = {
    "study": [
        "Why did you choose this university and program?",
        "How are you funding your tuition and living expenses?",
        "What are your plans after completing the degree?",
    ],
    "work": [
        "What is your role and who is your sponsoring employer?",
        "How does your background qualify you for this position?",
        "Where will you be working and residing?",
    ],
}


def get_visa_mock_questions(visa_type: str = "study") -> List[str]:
    return list(VISA_QUESTIONS.get(visa_type.strip().lower(), VISA_QUESTIONS["study"]))
