"""Habit-stacking engine linking new placement habits to existing routines."""
from __future__ import annotations

from typing import Dict


def build_habit_stack(existing_routine: str, new_habit: str, duration_minutes: int = 10) -> Dict[str, object]:
    mins = max(1, duration_minutes)
    cue = f"After I {existing_routine.strip()}, I will {new_habit.strip()} for {mins} minute(s)."
    return {
        "existing_routine": existing_routine.strip(),
        "new_habit": new_habit.strip(),
        "duration_minutes": mins,
        "stack_cue": cue,
    }
