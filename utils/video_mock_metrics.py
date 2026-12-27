"""Video mock-interview speech pacing and filler-word analysis helpers.

Computes words-per-minute (WPM) and filler-word counts from transcripts
without uploading raw video.
"""

from __future__ import annotations

from typing import Dict


FILLER_WORDS = ("um", "uh", "like", "basically", "actually", "literally", "you know")


def analyze_delivery_metrics(transcript: str, duration_seconds: float) -> Dict[str, object]:
    """Compute speech rate (WPM) and filler-word count from a practice transcript."""
    words = [w.strip(".,!?;:").lower() for w in transcript.split() if w.strip()]
    word_count = len(words)
    minutes = max(1.0 / 60.0, float(duration_seconds) / 60.0)
    wpm = word_count / minutes

    lower_text = transcript.lower()
    filler_count = sum(lower_text.count(f) for f in FILLER_WORDS)
    pacing_status = "good" if 110 <= wpm <= 165 else ("too_fast" if wpm > 165 else "too_slow")

    return {
        "word_count": word_count,
        "wpm": round(wpm, 1),
        "pacing_status": pacing_status,
        "filler_count": filler_count,
    }
