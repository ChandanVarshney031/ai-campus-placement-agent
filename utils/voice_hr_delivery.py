"""Voice-first HR/GD practice delivery scoring helpers (WPM, fillers, pauses).

Evaluates spoken transcripts from STT pipelines with browser fallback hints.
"""

from __future__ import annotations

from typing import Any, Dict


FILLER_LIST = ("um", "uh", "like", "actually", "basically", "you know")


def score_voice_delivery(transcript: str, duration_seconds: float) -> Dict[str, Any]:
    """Compute delivery metrics (WPM, fillers, score) for a spoken HR/GD answer."""
    dur = max(1.0, float(duration_seconds))
    words = [w for w in (transcript or "").split() if w.strip()]
    wpm = len(words) / (dur / 60.0)
    lower = (transcript or "").lower()
    fillers = sum(lower.count(f) for f in FILLER_LIST)
    pacing_penalty = 0 if 110 <= wpm <= 165 else 15
    filler_penalty = min(30, fillers * 4)
    score = max(0, 100 - pacing_penalty - filler_penalty)
    return {
        "word_count": len(words),
        "wpm": round(wpm, 1),
        "filler_count": fillers,
        "delivery_score": score,
    }
