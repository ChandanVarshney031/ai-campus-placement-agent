"""'Why this company?' answer generator from structured research inputs."""
from __future__ import annotations

from typing import Dict


def build_why_company_answer(
    company: str,
    product_or_mission: str,
    role: str,
    personal_fit: str,
) -> Dict[str, str]:
    answer = (
        f"I'm really excited about {company} because of {product_or_mission.strip()}. "
        f"As a {role}, I'd love to contribute directly using my experience in {personal_fit.strip()}, "
        "while growing with a team solving impactful problems at scale."
    )
    return {"company": company.strip(), "role": role.strip(), "answer": answer}
