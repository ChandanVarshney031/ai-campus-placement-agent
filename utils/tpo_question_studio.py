"""TPO question-authoring studio models, paper blueprint builder, and item analysis.

Supports MCQ, numeric, and coding questions with difficulty tagging,
auto-paper generation from section blueprints, and difficulty/discrimination indices.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import random
from typing import Any, Dict, List, Optional


class QuestionType(str, Enum):
    MCQ = "mcq"
    NUMERIC = "numeric"
    CODE = "code"


class Difficulty(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


@dataclass(frozen=True)
class AuthoredQuestion:
    """Single screening-test question authored by a TPO or faculty member."""

    question_id: str
    prompt: str
    question_type: QuestionType
    difficulty: Difficulty
    marks: float = 1.0
    topic: str = "general"
    options: List[str] = field(default_factory=list)
    answer_key: str = ""

    def validate(self) -> List[str]:
        """Validate question completeness before publishing to a paper."""
        errors: List[str] = []
        if not self.prompt.strip():
            errors.append("Question prompt cannot be empty.")
        if self.marks <= 0:
            errors.append("Marks must be greater than zero.")
        if self.question_type == QuestionType.MCQ and len(self.options) < 2:
            errors.append("MCQ questions require at least 2 options.")
        return errors

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["question_type"] = self.question_type.value
        payload["difficulty"] = self.difficulty.value
        return payload


@dataclass(frozen=True)
class PaperSectionSpec:
    """Blueprint specification for one section of a screening test paper."""

    name: str
    question_type: QuestionType
    difficulty: Difficulty
    count: int
    duration_minutes: int


def assemble_paper_from_blueprint(
    bank: List[AuthoredQuestion],
    sections: List[PaperSectionSpec],
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    """Randomly select questions matching each blueprint section."""
    rng = random.Random(seed)
    assembled: List[Dict[str, Any]] = []
    shortfalls: List[str] = []
    total_marks = 0.0
    total_minutes = 0

    for sec in sections:
        pool = [
            q
            for q in bank
            if q.question_type == sec.question_type and q.difficulty == sec.difficulty
        ]
        rng.shuffle(pool)
        selected = pool[: max(0, sec.count)]
        if len(selected) < sec.count:
            shortfalls.append(
                f"{sec.name}: requested {sec.count}, found {len(selected)} "
                f"({sec.question_type.value}/{sec.difficulty.value})."
            )
        sec_marks = sum(q.marks for q in selected)
        total_marks += sec_marks
        total_minutes += max(0, sec.duration_minutes)
        assembled.append(
            {
                "section": sec.name,
                "duration_minutes": sec.duration_minutes,
                "section_marks": round(sec_marks, 2),
                "questions": [q.to_dict() for q in selected],
            }
        )

    return {
        "sections": assembled,
        "total_marks": round(total_marks, 2),
        "total_minutes": total_minutes,
        "shortfalls": shortfalls,
        "complete": len(shortfalls) == 0,
    }


def compute_item_analysis(
    total_attempts: int,
    correct_attempts: int,
    upper_group_correct_rate: float,
    lower_group_correct_rate: float,
) -> Dict[str, Any]:
    """Compute classical item-analysis difficulty (p-value) and discrimination index."""
    n = max(1, int(total_attempts))
    p_value = min(1.0, max(0.0, int(correct_attempts) / n))
    discrimination = round(float(upper_group_correct_rate) - float(lower_group_correct_rate), 3)
    if p_value >= 0.75:
        label = "easy"
    elif p_value >= 0.35:
        label = "moderate"
    else:
        label = "hard"
    return {
        "difficulty_index": round(p_value, 3),
        "difficulty_label": label,
        "discrimination_index": discrimination,
        "good_discriminator": discrimination >= 0.20,
    }
