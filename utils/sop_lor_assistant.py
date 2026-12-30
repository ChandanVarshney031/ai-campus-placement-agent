"""SOP and LoR outline drafting assistant for MS/MBA applications."""
from __future__ import annotations

from typing import Dict, List


def build_sop_outline(target_program: str, university: str, research_interest: str) -> Dict[str, object]:
    sections: List[str] = [
        f"Hook & motivation for {target_program}",
        "Academic foundation and key coursework",
        f"Relevant projects/research in {research_interest}",
        f"Why {university} is the right fit",
        "Short-term and long-term career goals",
    ]
    return {"program": target_program, "university": university, "sections": sections}
