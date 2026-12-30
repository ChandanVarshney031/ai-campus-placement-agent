"""Implementation-intention (If-Then) planner for handling study obstacles."""
from __future__ import annotations

from typing import Dict


def create_if_then_plan(trigger: str, response_action: str, fallback: str = "") -> Dict[str, str]:
    statement = f"If {trigger.strip()}, then I will {response_action.strip()}."
    return {
        "trigger": trigger.strip(),
        "action": response_action.strip(),
        "fallback": fallback.strip(),
        "statement": statement,
    }
