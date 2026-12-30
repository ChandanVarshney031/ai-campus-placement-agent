"""Project deep-dive defense trainer generating escalating technical probes.

Helps students rehearse explaining architecture decisions, trade-offs, testing,
and personal contributions for projects listed on their resume.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


PROBE_TEMPLATES: List[Dict[str, str]] = [
    {
        "depth": "1_overview",
        "dimension": "ownership",
        "question": "In '{title}', what specific part did you personally design and implement end-to-end?",
    },
    {
        "depth": "2_architecture",
        "dimension": "architecture",
        "question": "Why did you choose {stack_text} for '{title}' instead of an alternative stack?",
    },
    {
        "depth": "3_tradeoffs",
        "dimension": "tradeoffs",
        "question": "What was the hardest technical trade-off or bottleneck you hit in '{title}'?",
    },
    {
        "depth": "4_scale_reliability",
        "dimension": "scalability",
        "question": "If usage of '{title}' grew 100x tomorrow, which component would fail first and how would you fix it?",
    },
    {
        "depth": "5_retrospective",
        "dimension": "testing",
        "question": "How did you verify correctness in '{title}', and what would you redesign if starting over?",
    },
]


@dataclass(frozen=True)
class ProjectDefenseSession:
    """Generated deep-dive probe sequence for a single student project."""

    project_title: str
    tech_stack: List[str]
    probes: List[Dict[str, str]]
    weak_dimensions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def generate_project_probes(
    project_title: str,
    tech_stack: List[str] | None = None,
) -> ProjectDefenseSession:
    """Generate an escalating 5-question defense sequence for a resume project."""
    title = project_title.strip() or "your project"
    stack = [s.strip() for s in (tech_stack or []) if s.strip()]
    stack_text = ", ".join(stack) if stack else "this tech stack"

    probes = [
        {
            "depth": tpl["depth"],
            "dimension": tpl["dimension"],
            "question": tpl["question"].format(title=title, stack_text=stack_text),
        }
        for tpl in PROBE_TEMPLATES
    ]
    return ProjectDefenseSession(project_title=title, tech_stack=stack, probes=probes)


def score_defense_responses(
    dimension_scores: Dict[str, float],
    weak_threshold: float = 3.0,
) -> Dict[str, Any]:
    """Summarize defense session scores (1-5 scale) and highlight knowledge gaps."""
    if not dimension_scores:
        return {"overall_score": 0.0, "weak_dimensions": [], "strong_dimensions": []}

    clamped = {k: round(min(5.0, max(1.0, float(v))), 2) for k, v in dimension_scores.items()}
    overall = round(sum(clamped.values()) / len(clamped), 2)
    weak = sorted(k for k, v in clamped.items() if v < weak_threshold)
    strong = sorted(k for k, v in clamped.items() if v >= 4.0)
    return {
        "overall_score": overall,
        "dimension_scores": clamped,
        "weak_dimensions": weak,
        "strong_dimensions": strong,
    }
