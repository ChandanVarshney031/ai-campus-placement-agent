"""Media grid aspect-ratio tokens and dimension validation helpers.

Standardizes logo, avatar, thumbnail, and OG card container ratios to avoid
ragged grids and layout shift.
"""

from __future__ import annotations

from typing import Dict


ASPECT_RATIO_TOKENS: Dict[str, str] = {
    "logo": "1 / 1",
    "avatar": "1 / 1",
    "thumbnail": "16 / 9",
    "og_card": "1.91 / 1",
    "square": "1 / 1",
}


def get_aspect_ratio_style(kind: str = "thumbnail", object_fit: str = "cover") -> Dict[str, str]:
    """Return CSS aspect-ratio and object-fit properties for a media container."""
    ratio = ASPECT_RATIO_TOKENS.get(kind.strip().lower(), "16 / 9")
    fit = object_fit.strip().lower() if object_fit.strip().lower() in ("cover", "contain") else "cover"
    return {"aspect-ratio": ratio, "object-fit": fit}
