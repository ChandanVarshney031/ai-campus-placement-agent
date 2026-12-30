"""
SEO, Open Graph, Twitter Card, robots.txt, and sitemap.xml helpers (#1240).

Kept framework-agnostic so unit tests can exercise XML generation, robots.txt
rendering, canonical URL resolution, and private-route detection without
requiring Flask app initialization, while Flask blueprints and Jinja
templates consume these helpers directly.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit
from xml.sax.saxutils import escape as xml_escape


DEFAULT_PRODUCT_NAME = "AI Campus Placement Agent"
DEFAULT_SEO_TITLE = "AI Campus Placement Agent — Virtual Placement Mentor"
DEFAULT_SEO_DESCRIPTION = (
    "AI-powered resume analysis, ATS keyword matching, mock interviews, "
    "aptitude practice, and campus placement readiness preparation."
)
DEFAULT_OG_IMAGE_PATH = "/static/images/og-preview.png"
DEFAULT_OG_IMAGE_ALT = "AI Campus Placement Agent — Virtual Placement Mentor"
DEFAULT_TWITTER_CARD = "summary_large_image"
INDEX_ROBOTS_CONTENT = "index, follow"
NOINDEX_ROBOTS_CONTENT = "noindex, nofollow, noarchive"
SITEMAP_XML_NAMESPACE = "http://www.sitemaps.org/schemas/sitemap/0.9"


@dataclass(frozen=True)
class SitemapEntry:
    path: str
    changefreq: str
    priority: str
    title: str
    description: str


# Curated list of strictly public, unauthenticated indexable pages.
# Excludes /login, /register, /dashboard, /admin, /profile, and /api routes.
PUBLIC_SITEMAP_PAGES: Tuple[SitemapEntry, ...] = (
    SitemapEntry(
        path="/",
        changefreq="weekly",
        priority="1.0",
        title="AI Campus Placement Agent — Virtual Placement Mentor",
        description=(
            "Upload your resume for ATS scoring, job description skill-gap "
            "analysis, mock interviews, and personalized placement roadmaps."
        ),
    ),
    SitemapEntry(
        path="/aptitude",
        changefreq="weekly",
        priority="0.8",
        title="Timed Aptitude Practice | AI Campus Placement Agent",
        description=(
            "Practice timed Quantitative Aptitude, Logical Reasoning, and Verbal "
            "Ability placement tests with topic diagnostics."
        ),
    ),
    SitemapEntry(
        path="/resume/templates",
        changefreq="monthly",
        priority="0.7",
        title="ATS-Friendly Resume Templates | AI Campus Placement Agent",
        description=(
            "Browse and download ATS-compatible campus placement resume "
            "templates crafted for engineering and technical roles."
        ),
    ),
    SitemapEntry(
        path="/contributors",
        changefreq="monthly",
        priority="0.5",
        title="Contributors | AI Campus Placement Agent",
        description=(
            "Meet the open-source contributors behind AI Campus Placement Agent."
        ),
    ),
    SitemapEntry(
        path="/status",
        changefreq="daily",
        priority="0.4",
        title="System Status | AI Campus Placement Agent",
        description=(
            "Operational availability and service health status for AI Campus "
            "Placement Agent."
        ),
    ),
    SitemapEntry(
        path="/privacy",
        changefreq="monthly",
        priority="0.4",
        title="Privacy Notice | AI Campus Placement Agent",
        description=(
            "Plain-language privacy notice explaining resume handling, AI "
            "processing, local storage, retention, and data deletion."
        ),
    ),
    SitemapEntry(
        path="/terms",
        changefreq="monthly",
        priority="0.4",
        title="Terms of Service | AI Campus Placement Agent",
        description=(
            "Terms of service, acceptable use, and AI-generated content "
            "guidelines for AI Campus Placement Agent."
        ),
    ),
)

# Private / authenticated / API path prefixes disallowed in robots.txt and marked noindex.
PRIVATE_PATH_PREFIXES: Tuple[str, ...] = (
    "/account",
    "/admin",
    "/analyze",
    "/api",
    "/applications",
    "/auth",
    "/batch-analytics",
    "/batch-compare",
    "/calendar",
    "/change-email",
    "/coding-submissions",
    "/compare",
    "/cover-letter",
    "/csv-export",
    "/dashboard",
    "/delete-account",
    "/dev",
    "/email-preview",
    "/forgot-password",
    "/history",
    "/interview",
    "/login",
    "/logout",
    "/notes",
    "/notification-preferences",
    "/offer",
    "/placement-cell",
    "/placement-progress",
    "/portfolio/preview",
    "/portfolio/settings",
    "/profile",
    "/reflections",
    "/register",
    "/resend-verification",
    "/reset-password",
    "/resume/review",
    "/search",
    "/security-activity",
    "/settings",
    "/shared",
    "/share",
    "/terms/accept",
    "/tracker",
    "/uploads",
    "/verify-email",
    "/verify-email-change",
    "/watchlist",
    "/weak-topics",
)

ROBOTS_DISALLOW_PATHS: Tuple[str, ...] = (
    "/admin",
    "/api/",
    "/applications",
    "/auth/",
    "/dashboard",
    "/forgot-password",
    "/history",
    "/login",
    "/logout",
    "/notes",
    "/portfolio/preview",
    "/portfolio/settings",
    "/profile",
    "/register",
    "/reset-password",
    "/settings",
    "/tracker",
    "/uploads/",
)

# Public page metadata defaults keyed by URL path for template rendering.
PUBLIC_PAGE_METADATA: Dict[str, Dict[str, str]] = {
    entry.path: {
        "title": entry.title,
        "description": entry.description,
    }
    for entry in PUBLIC_SITEMAP_PAGES
}
PUBLIC_PAGE_METADATA.update(
    {
        "/companies": {
            "title": "Company Hiring Profiles & Search | AI Campus Placement Agent",
            "description": (
                "Explore company hiring criteria, placement eligibility rules, "
                "compensation ranges, and preparation checklists."
            ),
        },
        "/coding-practice": {
            "title": "Personalized Coding Practice | AI Campus Placement Agent",
            "description": (
                "Practice coding and data-structure problems aligned with campus "
                "placement interviews and online assessments."
            ),
        },
    }
)


def normalize_base_url(base_url: Optional[str]) -> str:
    """Return a clean base URL without a trailing slash."""
    raw = (base_url or "").strip()
    if not raw:
        return "http://localhost:5000"
    parsed = urlsplit(raw)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"
    return raw.rstrip("/")


def normalize_path(path: Optional[str]) -> str:
    """Normalize a URL path so it always starts with '/' and omits trailing slashes (except root)."""
    raw = (path or "/").strip()
    if "?" in raw:
        raw = raw.split("?", 1)[0]
    if "#" in raw:
        raw = raw.split("#", 1)[0]
    if not raw.startswith("/"):
        raw = "/" + raw
    if len(raw) > 1:
        raw = raw.rstrip("/")
    return raw or "/"


def is_private_path(path: Optional[str]) -> bool:
    """
    Return True if `path` belongs to private, authenticated, admin, or API routes
    that must be excluded from search engine indexing and the XML sitemap.
    """
    norm = normalize_path(path)
    for prefix in PRIVATE_PATH_PREFIXES:
        if norm == prefix or norm.startswith(prefix + "/"):
            return True
    return False


def resolve_canonical_url(base_url: Optional[str], path: Optional[str]) -> str:
    """Build an absolute canonical URL from `base_url` and `path`."""
    clean_base = normalize_base_url(base_url)
    clean_path = normalize_path(path)
    if clean_path == "/":
        return f"{clean_base}/"
    return f"{clean_base}{clean_path}"


def resolve_absolute_asset_url(base_url: Optional[str], asset_path: Optional[str]) -> str:
    """Build an absolute URL for a static asset (such as the OG preview image)."""
    raw = (asset_path or DEFAULT_OG_IMAGE_PATH).strip()
    if raw.startswith("http://") or raw.startswith("https://"):
        return raw
    clean_base = normalize_base_url(base_url)
    if not raw.startswith("/"):
        raw = "/" + raw
    return f"{clean_base}{raw}"


def build_seo_metadata(
    *,
    path: str = "/",
    base_url: Optional[str] = None,
    title: Optional[str] = None,
    description: Optional[str] = None,
    image_path: Optional[str] = None,
    product_name: Optional[str] = None,
    og_type: str = "website",
    noindex: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Compute complete SEO, Open Graph, Twitter Card, and robots metadata for a page.
    """
    norm_path = normalize_path(path)
    inferred_private = is_private_path(norm_path)
    effective_noindex = bool(noindex) if noindex is not None else inferred_private

    page_defaults = PUBLIC_PAGE_METADATA.get(norm_path, {})
    site_name = (product_name or DEFAULT_PRODUCT_NAME).strip()
    resolved_title = (title or page_defaults.get("title") or DEFAULT_SEO_TITLE).strip()
    resolved_description = (
        description or page_defaults.get("description") or DEFAULT_SEO_DESCRIPTION
    ).strip()

    canonical_url = resolve_canonical_url(base_url, norm_path)
    og_image_url = resolve_absolute_asset_url(base_url, image_path or DEFAULT_OG_IMAGE_PATH)

    return {
        "title": resolved_title,
        "description": resolved_description,
        "canonical_url": canonical_url,
        "robots": NOINDEX_ROBOTS_CONTENT if effective_noindex else INDEX_ROBOTS_CONTENT,
        "noindex": effective_noindex,
        "site_name": site_name,
        "og_type": og_type,
        "og_title": resolved_title,
        "og_description": resolved_description,
        "og_url": canonical_url,
        "og_image": og_image_url,
        "og_image_alt": DEFAULT_OG_IMAGE_ALT,
        "twitter_card": DEFAULT_TWITTER_CARD,
        "twitter_title": resolved_title,
        "twitter_description": resolved_description,
        "twitter_image": og_image_url,
    }


def build_robots_txt(base_url: Optional[str]) -> str:
    """
    Render the /robots.txt response allowing public pages, blocking private/API routes,
    and pointing crawlers to /sitemap.xml.
    """
    sitemap_url = resolve_canonical_url(base_url, "/sitemap.xml")
    lines = [
        "User-agent: *",
        "Allow: /",
        "Allow: /static/",
    ]
    for disallowed in ROBOTS_DISALLOW_PATHS:
        lines.append(f"Disallow: {disallowed}")
    lines.append(f"Sitemap: {sitemap_url}")
    return "\n".join(lines) + "\n"


def build_sitemap_xml(
    base_url: Optional[str],
    entries: Sequence[SitemapEntry] = PUBLIC_SITEMAP_PAGES,
    lastmod: Optional[str] = None,
) -> str:
    """
    Render a valid XML sitemap (sitemaps.org 0.9) listing only public non-private URLs.
    """
    effective_lastmod = lastmod or date.today().isoformat()
    chunks: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<urlset xmlns="{SITEMAP_XML_NAMESPACE}">',
    ]
    for entry in entries:
        if is_private_path(entry.path):
            continue
        loc = xml_escape(resolve_canonical_url(base_url, entry.path))
        chunks.extend(
            [
                "  <url>",
                f"    <loc>{loc}</loc>",
                f"    <lastmod>{xml_escape(effective_lastmod)}</lastmod>",
                f"    <changefreq>{xml_escape(entry.changefreq)}</changefreq>",
                f"    <priority>{xml_escape(entry.priority)}</priority>",
                "  </url>",
            ]
        )
    chunks.append("</urlset>")
    return "\n".join(chunks) + "\n"
