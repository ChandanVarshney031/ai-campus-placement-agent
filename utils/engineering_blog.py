"""Engineering blog post registry, SEO metadata, and RSS feed builder.

Supports static markdown-driven posts covering architecture decisions, ADRs,
and monthly release notes with RSS 2.0 XML generation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import html
from typing import Any, Dict, List


@dataclass(frozen=True)
class BlogPost:
    """Single engineering blog post entry."""

    slug: str
    title: str
    author: str
    published_date: str  # YYYY-MM-DD
    summary: str
    body_markdown: str = ""
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_blog_seo_meta(
    post: BlogPost,
    base_url: str = "https://ai-campus-placement-agent.vercel.app",
) -> Dict[str, str]:
    """Generate canonical URL and Open Graph metadata for a blog post."""
    url = f"{base_url.rstrip('/')}/blog/{post.slug.strip('/')}"
    return {
        "title": f"{post.title} | Engineering Blog",
        "description": post.summary.strip()[:160],
        "canonical": url,
        "og:title": post.title,
        "og:description": post.summary.strip()[:160],
        "og:type": "article",
        "og:url": url,
    }


def render_rss_feed(
    posts: List[BlogPost],
    base_url: str = "https://ai-campus-placement-agent.vercel.app",
) -> str:
    """Render an RSS 2.0 XML feed for engineering blog posts."""
    root = base_url.rstrip("/")
    items_xml: List[str] = []
    for post in sorted(posts, key=lambda p: p.published_date, reverse=True):
        link = f"{root}/blog/{post.slug.strip('/')}"
        items_xml.append(
            "<item>"
            f"<title>{html.escape(post.title)}</title>"
            f"<link>{html.escape(link)}</link>"
            f"<description>{html.escape(post.summary)}</description>"
            f"<author>{html.escape(post.author)}</author>"
            f"<pubDate>{html.escape(post.published_date)}</pubDate>"
            "</item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel>'
        "<title>AI Campus Placement Agent — Engineering Blog</title>"
        f"<link>{html.escape(root)}/blog</link>"
        "<description>Architecture notes, ADRs, and release updates.</description>"
        f"{''.join(items_xml)}"
        "</channel></rss>"
    )
