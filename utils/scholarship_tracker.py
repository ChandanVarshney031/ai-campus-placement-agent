"""Scholarship and fellowship deadline tracker for higher-studies aspirants.

Supports MEXT, Erasmus+, Fulbright, and institutional aid tracking with
country/program filtering, countdown calculations, document checklists, and
application-status pipelines (researching -> drafted -> submitted -> decision).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from enum import Enum
from typing import Any, Dict, List, Optional


class ApplicationStage(str, Enum):
    """Lifecycle stages for a scholarship or fellowship application."""

    RESEARCHING = "researching"
    DRAFTED = "drafted"
    SUBMITTED = "submitted"
    DECISION = "decision"


@dataclass(frozen=True)
class ScholarshipProgram:
    """Catalog entry describing a scholarship or fellowship program."""

    program_id: str
    name: str
    country: str
    degree_levels: List[str]
    typical_deadline: str  # YYYY-MM-DD
    required_documents: List[str] = field(default_factory=list)
    funding_summary: str = ""
    official_url: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ScholarshipApplication:
    """Student-specific tracking record for a scholarship application."""

    program_id: str
    program_name: str
    country: str
    deadline: str
    stage: ApplicationStage = ApplicationStage.RESEARCHING
    completed_documents: List[str] = field(default_factory=list)
    required_documents: List[str] = field(default_factory=list)
    notes: str = ""

    def progress_pct(self) -> float:
        """Calculate document completion percentage."""
        if not self.required_documents:
            return 100.0
        done = {d.strip().lower() for d in self.completed_documents}
        matched = sum(1 for req in self.required_documents if req.strip().lower() in done)
        return round((matched / len(self.required_documents)) * 100.0, 1)

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["stage"] = self.stage.value
        payload["document_progress_pct"] = self.progress_pct()
        return payload


SCHOLARSHIP_CATALOG: List[ScholarshipProgram] = [
    ScholarshipProgram(
        program_id="mext-japan",
        name="MEXT Scholarship (Japan)",
        country="Japan",
        degree_levels=["Bachelors", "Masters", "PhD"],
        typical_deadline="2027-05-15",
        required_documents=[
            "Application Form",
            "Research Proposal / Study Plan",
            "Academic Transcripts",
            "Recommendation Letter",
            "Health Certificate",
        ],
        funding_summary="Full tuition, monthly stipend, and round-trip airfare.",
    ),
    ScholarshipProgram(
        program_id="erasmus-mundus",
        name="Erasmus Mundus Joint Masters",
        country="EU",
        degree_levels=["Masters"],
        typical_deadline="2027-01-31",
        required_documents=[
            "Statement of Purpose",
            "Europass CV",
            "Academic Transcripts",
            "English Proficiency Score (IELTS/TOEFL)",
            "Two Recommendation Letters",
        ],
        funding_summary="Full tuition waiver, travel allowance, and monthly living stipend.",
    ),
    ScholarshipProgram(
        program_id="fulbright-nehru",
        name="Fulbright-Nehru Master's Fellowship",
        country="US",
        degree_levels=["Masters"],
        typical_deadline="2027-05-20",
        required_documents=[
            "Personal Statement",
            "Study/Research Objective",
            "Academic Transcripts",
            "Three Recommendation Letters",
            "GRE/TOEFL Scores",
        ],
        funding_summary="Tuition support, living stipend, health benefits, and airfare.",
    ),
    ScholarshipProgram(
        program_id="daad-epos",
        name="DAAD EPOS Development-Related Postgraduate Courses",
        country="Germany",
        degree_levels=["Masters", "PhD"],
        typical_deadline="2027-10-15",
        required_documents=[
            "Motivation Letter",
            "CV (tabular format)",
            "Academic Transcripts",
            "Work Experience Proof",
            "Language Certificate",
        ],
        funding_summary="Monthly scholarship, health insurance, and travel allowance.",
    ),
]


def filter_scholarships(
    country: Optional[str] = None,
    degree_level: Optional[str] = None,
) -> List[ScholarshipProgram]:
    """Filter scholarship catalog entries by country and/or degree level."""
    c_filter = country.strip().lower() if country else ""
    d_filter = degree_level.strip().lower() if degree_level else ""
    results: List[ScholarshipProgram] = []
    for prog in SCHOLARSHIP_CATALOG:
        if c_filter and prog.country.lower() != c_filter:
            continue
        if d_filter and d_filter not in {d.lower() for d in prog.degree_levels}:
            continue
        results.append(prog)
    return results


def compute_deadline_countdowns(
    applications: List[ScholarshipApplication],
    today: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """Return tracked applications sorted by deadline with days_left annotations."""
    ref = today or date.today()
    items: List[Dict[str, Any]] = []
    for app in applications:
        try:
            due_dt = date.fromisoformat(app.deadline.strip())
            days_left = (due_dt - ref).days
        except ValueError:
            days_left = -1
        urgency = (
            "closed" if days_left < 0
            else ("critical" if days_left <= 14 else ("upcoming" if days_left <= 45 else "planned"))
        )
        entry = app.to_dict()
        entry["days_left"] = days_left
        entry["urgency"] = urgency
        items.append(entry)
    items.sort(key=lambda row: (row["deadline"], row["program_name"]))
    return items


def advance_stage(application: ScholarshipApplication, new_stage: ApplicationStage) -> ScholarshipApplication:
    """Update the pipeline stage for a scholarship application."""
    application.stage = new_stage
    return application


def build_pipeline_summary(applications: List[ScholarshipApplication]) -> Dict[str, int]:
    """Count tracked applications grouped by pipeline stage."""
    summary: Dict[str, int] = {stage.value: 0 for stage in ApplicationStage}
    for app in applications:
        summary[app.stage.value] = summary.get(app.stage.value, 0) + 1
    return summary
