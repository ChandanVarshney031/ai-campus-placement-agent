"""Exit-interview prep checklist for interns and first-job transitions."""
from __future__ import annotations

from typing import Dict, List


def build_exit_interview_prep(role_type: str = "intern") -> Dict[str, object]:
    is_intern = role_type.strip().lower() == "intern"
    prompts: List[str] = [
        "What were your proudest deliverables during this tenure?",
        "Which parts of onboarding helped you ramp up fastest?",
        "What one process improvement would help the next cohort?",
        "Would you like to stay connected for full-time or referral opportunities?" if is_intern else "What feedback do you have on career growth and mentorship?",
    ]
    return {
        "role_type": "intern" if is_intern else "full_time",
        "prompts": prompts,
        "reminders": [
            "Keep feedback constructive and specific.",
            "Document handoff notes before the final day.",
            "Confirm alumni/referral contact details.",
        ],
    }
