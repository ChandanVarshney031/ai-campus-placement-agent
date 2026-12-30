"""Slide-deck review helper checking word density and structure."""
from __future__ import annotations

from typing import Dict, List


def review_slide_words(slides: List[str], max_words_per_slide: int = 55) -> Dict[str, object]:
    flagged = [
        {"slide": idx + 1, "word_count": len(text.split())}
        for idx, text in enumerate(slides)
        if len(text.split()) > max_words_per_slide
    ]
    return {
        "total_slides": len(slides),
        "max_words_per_slide": max_words_per_slide,
        "overcrowded_slides": flagged,
        "passed": len(flagged) == 0,
    }
