"""Visual regression test matrix generator for pages, themes, and viewports.

Builds deterministic page x theme x viewport combinations for Playwright or
screenshot diff pipelines.
"""

from __future__ import annotations

from itertools import product
from typing import Dict, List


def build_visual_matrix(
    pages: List[str],
    themes: List[str] = ("light", "dark"),
    viewports: List[str] = ("desktop", "mobile"),
) -> List[Dict[str, str]]:
    """Generate the Cartesian product of pages, themes, and viewports."""
    return [
        {"page": page, "theme": theme, "viewport": viewport}
        for page, theme, viewport in product(pages, themes, viewports)
    ]
