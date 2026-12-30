"""Personalized 'Tell me about yourself' elevator-pitch builder."""
from __future__ import annotations

from typing import Dict


def build_self_intro(
    name: str,
    current_status: str,
    top_skills: list[str],
    highlight_project: str,
    target_role: str,
) -> Dict[str, str]:
    skills_str = ", ".join(s.strip() for s in top_skills if s.strip()) or "software development"
    pitch = (
        f"Hi, I'm {name.strip()}, currently {current_status.strip()}. "
        f"I focus on {skills_str}, and recently built {highlight_project.strip()}. "
        f"I'm excited to bring this experience to a {target_role.strip()} role."
    )
    return {"target_role": target_role.strip(), "pitch": pitch}
