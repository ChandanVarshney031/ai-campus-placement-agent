"""Static portfolio website generator from student profile and resume data.

Supports template selection, content auto-fill, safe HTML rendering, publish
slug generation, and lightweight view-count analytics.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import html
import re
from typing import Any, Dict, List


SUPPORTED_TEMPLATES: Dict[str, Dict[str, str]] = {
    "minimal": {"label": "Minimal Developer", "accent": "#111827", "layout": "single-column"},
    "modern": {"label": "Modern Card Grid", "accent": "#2563EB", "layout": "two-column"},
    "academic": {"label": "Academic / Research", "accent": "#0F766E", "layout": "classic"},
}


@dataclass(frozen=True)
class PortfolioProject:
    """Single project entry rendered on a student's portfolio website."""

    title: str
    description: str
    tech_stack: List[str] = field(default_factory=list)
    repo_url: str = ""
    live_url: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PortfolioProfile:
    """Structured data used to generate a student's static portfolio site."""

    full_name: str
    headline: str
    bio: str
    email: str = ""
    github_url: str = ""
    linkedin_url: str = ""
    skills: List[str] = field(default_factory=list)
    projects: List[PortfolioProject] = field(default_factory=list)
    certifications: List[str] = field(default_factory=list)
    template_id: str = "modern"
    custom_domain: str = ""
    view_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_portfolio_slug(full_name: str) -> str:
    """Generate a URL-safe subdomain/path slug from a student's full name."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", full_name.strip().lower()).strip("-")
    return cleaned or "student-portfolio"


def resolve_publish_url(profile: PortfolioProfile, base_domain: str = "placements.app") -> str:
    """Return the published URL using custom domain if provided, else subdomain."""
    if profile.custom_domain and "." in profile.custom_domain.strip():
        return f"https://{profile.custom_domain.strip().lower()}"
    slug = build_portfolio_slug(profile.full_name)
    return f"https://{slug}.{base_domain.strip().lower()}"


def render_portfolio_html(profile: PortfolioProfile) -> str:
    """Render an escaped, self-contained HTML portfolio page from profile data."""
    tpl_key = profile.template_id if profile.template_id in SUPPORTED_TEMPLATES else "modern"
    accent = SUPPORTED_TEMPLATES[tpl_key]["accent"]

    name = html.escape(profile.full_name)
    headline = html.escape(profile.headline)
    bio = html.escape(profile.bio)

    skill_badges = "".join(
        f'<span class="badge">{html.escape(skill)}</span>'
        for skill in profile.skills
        if skill.strip()
    )

    project_cards: List[str] = []
    for proj in profile.projects:
        stack = html.escape(", ".join(proj.tech_stack))
        links = ""
        if proj.repo_url:
            links += f'<a href="{html.escape(proj.repo_url)}">Source</a> '
        if proj.live_url:
            links += f'<a href="{html.escape(proj.live_url)}">Live Demo</a>'
        project_cards.append(
            f'<article class="card"><h3>{html.escape(proj.title)}</h3>'
            f'<p>{html.escape(proj.description)}</p>'
            f'<p class="stack">{stack}</p>{links}</article>'
        )

    certs_html = "".join(
        f"<li>{html.escape(cert)}</li>"
        for cert in profile.certifications
        if cert.strip()
    )

    return (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{name} — Portfolio</title>"
        f"<style>body{{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1f2937}}"
        f"h1{{color:{accent}}}.badge{{display:inline-block;padding:.2rem .6rem;margin:.2rem;border-radius:999px;"
        f"background:#eef2ff;font-size:.85rem}}.card{{border:1px solid #e5e7eb;border-radius:8px;padding:1rem;margin:1rem 0}}"
        f".stack{{font-size:.85rem;color:#4b5563}}</style></head>"
        f"<body><header><h1>{name}</h1><p><strong>{headline}</strong></p><p>{bio}</p></header>"
        f"<section><h2>Skills</h2><div>{skill_badges}</div></section>"
        f"<section><h2>Projects</h2>{''.join(project_cards)}</section>"
        f"<section><h2>Certifications</h2><ul>{certs_html}</ul></section></body></html>"
    )
