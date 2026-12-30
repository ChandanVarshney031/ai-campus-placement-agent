"""Strength and weakness answer coach with honest-framing guidance."""
from __future__ import annotations

from typing import Dict


def build_weakness_response(weakness: str, action_taken: str, improvement_result: str) -> Dict[str, str]:
    return {
        "framework": "Weakness -> Concrete Action -> Measurable Progress",
        "response": (
            f"An area I've worked hard to improve is {weakness.strip()}. "
            f"To address it, I {action_taken.strip()}. "
            f"As a result, {improvement_result.strip()}."
        ),
    }


def build_strength_response(strength: str, proof_example: str) -> Dict[str, str]:
    return {
        "framework": "Strength -> Evidence -> Role Impact",
        "response": (
            f"One of my core strengths is {strength.strip()}. "
            f"For example, {proof_example.strip()}."
        ),
    }
