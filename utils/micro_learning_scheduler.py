"""Micro-learning break scheduler for 5-10 minute study windows."""
from __future__ import annotations

from typing import Dict, List


MICRO_TASKS: List[Dict[str, object]] = [
    {"id": "flashcards_5", "title": "Review 5 spaced-repetition flashcards", "minutes": 5},
    {"id": "big_o_drill", "title": "Solve 2 Big-O comparison drills", "minutes": 6},
    {"id": "hr_pitch", "title": "Practice 1 STAR behavioral answer", "minutes": 8},
    {"id": "sql_warmup", "title": "Write 1 SQL join/aggregation query", "minutes": 10},
]


def schedule_micro_tasks(available_minutes: int) -> List[Dict[str, object]]:
    budget = max(0, min(60, available_minutes))
    selected: List[Dict[str, object]] = []
    remaining = budget
    for task in MICRO_TASKS:
        dur = int(task["minutes"])
        if dur <= remaining:
            selected.append(dict(task))
            remaining -= dur
    return selected
