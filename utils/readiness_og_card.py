"""Public shareable readiness score card OG metadata builder.

Produces anonymized Open Graph tags for WhatsApp/LinkedIn sharing.
"""

from __future__ import annotations

from typing import Dict


def build_score_card_og(
    score: float,
    track: str = "CS",
    share_url: str = "",
) -> Dict[str, str]:
    """Build anonymized Open Graph metadata for a shareable readiness score card."""
    rounded = int(round(min(100.0, max(0.0, float(score)))))
    return {
        "og:title": f"My Placement Readiness Score: {rounded}/100 ({track})",
        "og:description": "Benchmarked with AI Campus Placement Agent — try the free sample analysis.",
        "og:url": share_url.strip(),
        "og:type": "website",
    }
