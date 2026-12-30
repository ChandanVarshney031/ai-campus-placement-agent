"""Company visit and pre-placement talk (PPT) tracker helpers.

Structures PPT session records, note templates, eligibility hints, and
prep-mode deep links for upcoming campus visits.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List
from urllib.parse import urlencode


@dataclass
class PPTVisitRecord:
    """Tracks a company's campus visit / pre-placement talk session."""

    visit_id: str
    company: str
    visit_date: str  # YYYY-MM-DD
    venue: str = "Auditorium"
    role_summary: str = ""
    eligibility_hints: List[str] = field(default_factory=list)
    notes: str = ""
    questions_to_ask: List[str] = field(default_factory=list)

    def build_prep_links(self, base_url: str = "") -> Dict[str, str]:
        root = base_url.rstrip("/")
        q = urlencode({"q": self.company})
        return {
            "company_prep": f"{root}/companies?{q}",
            "mock_interview": f"{root}/interview?{q}",
            "coding_practice": f"{root}/coding-practice",
        }

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["prep_links"] = self.build_prep_links()
        return payload


def build_ppt_note_template(company: str) -> str:
    """Return a structured Markdown note-taking template for a company PPT."""
    name = company.strip() or "Company"
    return (
        f"# {name} — Pre-Placement Talk Notes\n\n"
        "## Roles & Tech Stack\n- \n\n"
        "## Eligibility & Bond Terms\n- \n\n"
        "## Selection Process & Timeline\n- \n\n"
        "## Questions to Ask Recruiters\n- \n"
    )
