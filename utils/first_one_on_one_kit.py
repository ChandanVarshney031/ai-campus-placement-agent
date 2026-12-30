"""First 1:1 with manager prep kit generator."""
from __future__ import annotations

from typing import Dict, List


def generate_first_1on1_agenda(role: str, team_name: str = "Engineering") -> Dict[str, object]:
    questions: List[str] = [
        f"What does success look like in my first 30/60/90 days as {role}?",
        f"How does the {team_name} team prefer to communicate status and blockers?",
        "What are the most important docs, repos, or metrics to review first?",
        "How often should we adjust goals and feedback cadence?",
    ]
    return {
        "role": role,
        "team": team_name,
        "duration_minutes": 30,
        "agenda": [
            "Background & working style (5 min)",
            "Role expectations & 30-60-90 goals (10 min)",
            "Team rituals & questions (10 min)",
            "Next steps & action items (5 min)",
        ],
        "questions": questions,
    }
