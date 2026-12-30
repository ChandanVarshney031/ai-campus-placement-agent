"""Storytelling-structure trainer (STAR and Problem-Action-Result) helpers."""
from __future__ import annotations

from typing import Dict


def format_star_story(situation: str, task: str, action: str, result: str) -> Dict[str, object]:
    complete = all(s.strip() for s in (situation, task, action, result))
    return {
        "complete": complete,
        "story": (
            f"Situation: {situation.strip()}\n"
            f"Task: {task.strip()}\n"
            f"Action: {action.strip()}\n"
            f"Result: {result.strip()}"
        ),
    }
