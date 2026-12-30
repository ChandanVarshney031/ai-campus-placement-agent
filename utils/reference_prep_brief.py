"""Reference-prep briefing generator for professional references."""
from __future__ import annotations

from typing import Dict, List


def build_reference_brief(
    candidate_name: str,
    target_role: str,
    company: str,
    highlights: List[str],
) -> Dict[str, object]:
    bullet_text = "\n".join(f"- {h.strip()}" for h in highlights if h.strip())
    message = (
        f"Hi! Thanks again for agreeing to be a reference for my {target_role} application at {company}.\n\n"
        f"Key projects/strengths that are most relevant:\n{bullet_text or '- (Add 2-3 highlights)'}\n\n"
        f"Happy to answer any questions beforehand. Thanks for your support, {candidate_name}!"
    )
    return {
        "candidate": candidate_name,
        "target_role": target_role,
        "company": company,
        "brief_message": message,
    }
