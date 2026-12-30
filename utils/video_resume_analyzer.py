"""Video-resume and async Loom/HireVue answer rubric evaluator.

Scores duration compliance, speaking rate, and filler-word frequency from
submitted video answer metadata and transcripts.
"""

from __future__ import annotations

from typing import Any, Dict


FILLER_TERMS = ("um", "uh", "like", "basically", "actually")


def evaluate_video_resume(
    transcript: str,
    duration_seconds: float,
    target_min_seconds: int = 60,
    target_max_seconds: int = 120,
) -> Dict[str, Any]:
    """Evaluate an async video resume answer against rubric guidelines."""
    dur = max(1.0, float(duration_seconds))
    words = [w for w in (transcript or "").split() if w.strip()]
    wpm = len(words) / (dur / 60.0)
    lower = (transcript or "").lower()
    fillers = sum(lower.count(t) for t in FILLER_TERMS)
    length_ok = target_min_seconds <= dur <= target_max_seconds
    return {
        "duration_seconds": round(dur, 1),
        "length_compliant": length_ok,
        "word_count": len(words),
        "wpm": round(wpm, 1),
        "filler_count": fillers,
        "feedback": (
            "Good length and pacing!"
            if length_ok and 110 <= wpm <= 165
            else "Aim for 60-120 seconds at a steady 110-165 WPM."
        ),
    }
