"""Shape-matched skeleton loader HTML/CSS builders with reduced-motion support.

Generates accessible placeholder skeletons matching report cards, score rings,
and table rows to prevent layout shifts during async fetches.
"""

from __future__ import annotations

from typing import Dict


SKELETON_PRESETS: Dict[str, str] = {
    "card": "skeleton-card",
    "score_ring": "skeleton-ring",
    "table_row": "skeleton-row",
    "text_line": "skeleton-line",
}


def render_skeleton_block(preset: str = "card", count: int = 1) -> str:
    """Return accessible HTML placeholder markup for a given skeleton preset."""
    css_class = SKELETON_PRESETS.get(preset.strip().lower(), "skeleton-card")
    n = max(1, min(20, int(count)))
    blocks = "".join(
        f'<div class="skeleton {css_class}" aria-hidden="true"></div>'
        for _ in range(n)
    )
    return f'<div class="skeleton-group" role="status" aria-busy="true" aria-label="Loading content">{blocks}</div>'


def get_skeleton_css() -> str:
    """Return lightweight shimmer CSS respecting prefers-reduced-motion."""
    return (
        ".skeleton{background:#e5e7eb;border-radius:6px;min-height:1rem;margin:.5rem 0;}"
        ".skeleton-card{min-height:120px;}"
        ".skeleton-ring{width:96px;height:96px;border-radius:999px;}"
        ".skeleton-row{min-height:36px;}"
        "@media (prefers-reduced-motion:no-preference){"
        ".skeleton{background:linear-gradient(90deg,#e5e7eb 25%,#f3f4f6 50%,#e5e7eb 75%);"
        "background-size:200% 100%;animation:skeleton-shimmer 1.4s ease-in-out infinite;}}"
        "@keyframes skeleton-shimmer{0%{background-position:200% 0}100%{background-position:-200% 0}}"
    )
