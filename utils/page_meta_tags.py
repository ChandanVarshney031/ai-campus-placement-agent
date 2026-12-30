"""Per-page SEO title, meta description, Open Graph, and Twitter card builder.

Generates unique, social-ready head metadata for public and shareable pages.
"""

from __future__ import annotations

from typing import Dict


def build_page_meta(
    title: str,
    description: str,
    canonical_url: str,
    og_image_url: str = "",
) -> Dict[str, str]:
    """Build normalized SEO, Open Graph, and Twitter Card meta tags."""
    clean_title = title.strip() or "AI Campus Placement Agent"
    clean_desc = (description or "").strip()[:160]
    meta = {
        "title": clean_title,
        "description": clean_desc,
        "canonical": canonical_url.strip(),
        "og:title": clean_title,
        "og:description": clean_desc,
        "og:url": canonical_url.strip(),
        "og:type": "website",
        "twitter:card": "summary_large_image" if og_image_url else "summary",
        "twitter:title": clean_title,
        "twitter:description": clean_desc,
    }
    if og_image_url.strip():
        meta["og:image"] = og_image_url.strip()
        meta["twitter:image"] = og_image_url.strip()
    return meta
