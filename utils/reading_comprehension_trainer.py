"""Reading-comprehension and speed-reading trainer for verbal aptitude prep.

Provides passage models, WPM tracking, question-type accuracy analytics
(inference, tone, summary, detail), and passage difficulty recommendations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass(frozen=True)
class RCQuestion:
    """Single reading-comprehension question tagged by reasoning type."""

    question_id: str
    question_type: str  # "inference", "tone", "summary", "detail"
    prompt: str
    correct_option: str


@dataclass(frozen=True)
class RCPassage:
    """Passage entry in the reading-comprehension library."""

    passage_id: str
    title: str
    difficulty: str  # "easy", "medium", "hard"
    text: str
    questions: List[RCQuestion] = field(default_factory=list)

    @property
    def word_count(self) -> int:
        return len([w for w in self.text.split() if w.strip()])

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["word_count"] = self.word_count
        return payload


def compute_reading_wpm(word_count: int, elapsed_seconds: float) -> float:
    """Compute reading speed in words per minute (WPM)."""
    minutes = max(1.0 / 60.0, float(elapsed_seconds) / 60.0)
    return round(max(0, int(word_count)) / minutes, 1)


def score_passage_attempt(
    passage: RCPassage,
    answers: Dict[str, str],
    reading_seconds: float,
) -> Dict[str, Any]:
    """Evaluate a timed reading-comprehension attempt and question-type weaknesses."""
    wpm = compute_reading_wpm(passage.word_count, reading_seconds)
    by_type: Dict[str, Dict[str, int]] = {}
    correct_total = 0

    for q in passage.questions:
        qt = q.question_type.strip().lower()
        if qt not in by_type:
            by_type[qt] = {"total": 0, "correct": 0}
        by_type[qt]["total"] += 1
        submitted = str(answers.get(q.question_id, "")).strip().lower()
        if submitted and submitted == q.correct_option.strip().lower():
            by_type[qt]["correct"] += 1
            correct_total += 1

    q_count = len(passage.questions)
    accuracy = round((correct_total / q_count) * 100.0, 1) if q_count else 0.0

    type_breakdown: Dict[str, float] = {
        qt: round((st["correct"] / st["total"]) * 100.0, 1)
        for qt, st in by_type.items()
        if st["total"] > 0
    }
    weakest_type = (
        min(type_breakdown.items(), key=lambda kv: kv[1])[0]
        if type_breakdown
        else None
    )

    if accuracy >= 80.0 and wpm >= 200.0:
        next_level = "hard"
    elif accuracy >= 60.0:
        next_level = "medium"
    else:
        next_level = "easy"

    return {
        "passage_id": passage.passage_id,
        "word_count": passage.word_count,
        "wpm": wpm,
        "correct": correct_total,
        "total_questions": q_count,
        "accuracy_pct": accuracy,
        "accuracy_by_type": type_breakdown,
        "weakest_question_type": weakest_type,
        "recommended_next_difficulty": next_level,
    }
