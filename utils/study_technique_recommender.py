"""Study-technique recommender matched to task type and learning goals.

Maps task categories (memorization, problem_solving, reading, coding) to
evidence-backed study techniques with concise rationales.
"""

from __future__ import annotations

from typing import Dict


TECHNIQUE_MAP: Dict[str, Dict[str, str]] = {
    "memorization": {
        "technique": "Spaced Repetition + Active Recall",
        "rationale": "Retrieving facts at expanding intervals strengthens long-term retention.",
    },
    "problem_solving": {
        "technique": "Interleaved Timed Practice",
        "rationale": "Mixing problem types trains pattern recognition under exam conditions.",
    },
    "reading": {
        "technique": "SQ3R (Survey, Question, Read, Recite, Review)",
        "rationale": "Turning headings into questions keeps comprehension active.",
    },
    "coding": {
        "technique": "Deliberate Implementation + Dry Run",
        "rationale": "Tracing edge cases by hand before running code builds interview accuracy.",
    },
}


def recommend_study_technique(task_type: str) -> Dict[str, str]:
    """Return the recommended study technique and rationale for a task type."""
    key = (task_type or "").strip().lower()
    spec = TECHNIQUE_MAP.get(key, TECHNIQUE_MAP["problem_solving"])
    return {"task_type": key or "problem_solving", **spec}
