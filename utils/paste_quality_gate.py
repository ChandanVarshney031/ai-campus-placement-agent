"""Paste-input quality gate with character/word counters and mojibake detection.

Prevents submitting overly short, oversized, or corrupted JD/resume pastes to
AI analysis endpoints.
"""

from __future__ import annotations

from typing import Any, Dict, List


MOJIBAKE_MARKERS = ("Ã©", "Ã¨", "â€™", "â€œ", "â€", "\ufffd")


def inspect_pasted_text(
    text: str,
    min_words: int = 15,
    max_chars: int = 40000,
) -> Dict[str, Any]:
    """Return char/word counts, warnings, and ok status for pasted JD/resume text."""
    raw = text or ""
    stripped = raw.strip()
    char_count = len(stripped)
    word_count = len([w for w in stripped.split() if w])
    warnings: List[str] = []

    if word_count < max(1, int(min_words)):
        warnings.append(
            f"Text looks too short ({word_count} words). Add at least {min_words} words for a useful analysis."
        )
    if char_count > max(100, int(max_chars)):
        warnings.append(
            f"Text exceeds {max_chars} characters ({char_count}). Trim unnecessary sections."
        )
    if any(marker in stripped for marker in MOJIBAKE_MARKERS):
        warnings.append("Detected possible encoding corruption (mojibake) characters.")

    return {
        "char_count": char_count,
        "word_count": word_count,
        "ok": len(warnings) == 0,
        "warnings": warnings,
    }
