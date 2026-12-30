"""Learning-style classifier (visual, auditory, kinesthetic) with content suggestions."""
from __future__ import annotations

from typing import Dict


CONTENT_FORMATS: Dict[str, str] = {
    "visual": "Diagrams, flowcharts, and annotated mind maps",
    "auditory": "Voice walkthroughs, podcasts, and mock verbal drills",
    "kinesthetic": "Hands-on coding exercises and interactive simulations",
}


def classify_learning_style(visual_score: int, auditory_score: int, kinesthetic_score: int) -> Dict[str, object]:
    scores = {
        "visual": max(0, visual_score),
        "auditory": max(0, auditory_score),
        "kinesthetic": max(0, kinesthetic_score),
    }
    dominant = max(scores, key=lambda k: scores[k])
    return {"style": dominant, "scores": scores, "recommended_format": CONTENT_FORMATS[dominant]}
