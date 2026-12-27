"""Programmatic SEO metadata and canonical URL helpers.

Generates clean slugged URLs, meta descriptions, and canonical paths for
company, role, and college preparation landing pages.
"""

from __future__ import annotations

import re
from typing import Dict


def slugify(value: str) -> str:
    """Convert free text into a URL-safe lowercase slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.strip().lower())
    return cleaned.strip("-")


def build_seo_meta(
    kind: str,
    title: str,
    base_url: str = "https://ai-campus-placement-agent.vercel.app",
) -> Dict[str, str]:
    """Build canonical URL, page title, and meta description for an SEO page."""
    slug = slugify(title)
    section = slugify(kind) or "companies"
    canonical = f"{base_url.rstrip('/')}/{section}/{slug}"
    return {
        "slug": slug,
        "canonical_url": canonical,
        "meta_title": f"{title} Placement Preparation | AI Campus Placement Agent",
        "meta_description": f"Prepare for {title} with curated interview questions, eligibility criteria, and practice plans.",
    }
