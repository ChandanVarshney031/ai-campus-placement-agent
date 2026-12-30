"""Team-introduction message kit for new joiners."""
from __future__ import annotations

from typing import Dict


def build_team_intro(
    name: str,
    role: str,
    team: str,
    background: str,
    fun_fact: str = "",
) -> Dict[str, str]:
    short_intro = f"Hi everyone! I'm {name}, joining {team} as a {role}. Excited to work with you all!"
    full_lines = [
        f"Hi {team} team!",
        f"I'm {name}, and I'm joining as a {role}.",
        f"A bit about me: {background.strip()}",
    ]
    if fun_fact.strip():
        full_lines.append(f"Fun fact: {fun_fact.strip()}")
    full_lines.append("Looking forward to meeting everyone and learning from the team!")
    return {
        "slack_short": short_intro,
        "email_body": "\n\n".join(full_lines),
    }
