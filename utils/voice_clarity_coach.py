"""Voice-modulation and clarity coaching metrics (pace, fillers, pauses).

Focuses on inclusive speaking clarity coaching rather than accent changes.
"""

from __future__ import annotations

from typing import Any, Dict, List


FILLER_WORDS = ("um", "uh", "like", "you know", "basically")


def analyze_clarity_metrics(transcript: str, duration_seconds: float) -> Dict[str, Any]:
    """Compute words-per-minute pacing, filler count, and clarity coaching tips."""
    dur = max(1.0, float(duration_seconds))
    words = [w for w in (transcript or "").split() if w.strip()]
    wpm = len(words) / (dur / 60.0)
    lower = (transcript or "").lower()
    fillers = sum(lower.count(f) for f in FILLER_WORDS)

    tips: List[str] = []
    if wpm > 165:
        tips.append("Slow down slightly and pause between key points.")
    elif wpm < 105:
        tips.append("Try raising energy and speaking slightly brisker.")
    if fillers >= 4:
        tips.append("Replace filler words with a brief silent pause.")
    if not tips:
        tips.append("Clear, steady pacing — great interview delivery!")

    return {
        "word_count": len(words),
        "wpm": round(wpm, 1),
        "filler_count": fillers,
        "tips": tips,
    }
