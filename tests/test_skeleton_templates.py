"""Tests for reusable Jinja skeleton partials and CSS/template wiring."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = REPO_ROOT / "templates"
SKELETONS_DIR = TEMPLATES_DIR / "components" / "skeletons"

env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)

PARTIALS = [
    ("components/skeletons/dashboard.html", {"skeleton_stat_count": 6}),
    ("components/skeletons/resume_analysis.html", {"skeleton_rows": 3}),
    ("components/skeletons/job_listing.html", {"skeleton_count": 4, "skeleton_layout": "card"}),
    ("components/skeletons/job_listing.html", {"skeleton_count": 2, "skeleton_layout": "list"}),
    ("components/skeletons/mock_interview.html", {"skeleton_include_input": True}),
    ("components/skeletons/skill_gap.html", {"skeleton_rows": 5}),
    ("components/skeletons/table.html", {"skeleton_rows": 4, "skeleton_cols": 7}),
    ("components/skeletons/card.html", {"skeleton_count": 3}),
    ("components/skeletons/stats.html", {"skeleton_count": 4}),
    ("components/skeletons/list.html", {"skeleton_rows": 3}),
    ("components/skeletons/profile.html", {"skeleton_rows": 3}),
]


@pytest.mark.parametrize("template_path,context", PARTIALS)
def test_skeleton_partial_renders_accessible_markup(template_path, context):
    """Every skeleton partial renders cleanly with proper ARIA and shimmer hooks."""
    rendered = env.get_template(template_path).render(**context)
    assert 'data-skeleton-root="true"' in rendered
    assert 'aria-busy="true"' in rendered
    assert 'role="status"' in rendered
    assert 'aria-hidden="true"' in rendered
    assert "skeleton-shimmer" in rendered


def test_table_skeleton_partial_respects_rows_and_cols():
    rendered = env.get_template("components/skeletons/table.html").render(
        skeleton_rows=3, skeleton_cols=5
    )
    assert rendered.count("skeleton-table-row") == 3
    assert rendered.count("skeleton-table-cell") == 15


def test_job_listing_skeleton_supports_list_and_grid_layouts():
    grid_html = env.get_template("components/skeletons/job_listing.html").render(
        skeleton_count=4, skeleton_layout="card"
    )
    list_html = env.get_template("components/skeletons/job_listing.html").render(
        skeleton_count=2, skeleton_layout="list"
    )
    assert "skeleton-job-grid" in grid_html
    assert "skeleton-job-list" in list_html


def test_skeleton_css_defines_tokens_dark_mode_and_reduced_motion():
    css = (REPO_ROOT / "static" / "css" / "components" / "skeleton.css").read_text(
        encoding="utf-8"
    )
    for token in (
        "--skeleton-base",
        "--skeleton-highlight",
        "--skeleton-radius",
        "--skeleton-animation-duration",
    ):
        assert token in css
    assert '[data-bs-theme="dark"]' in css
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_templates_include_skeleton_stylesheet_and_partials():
    for rel in (
        "templates/base.html",
        "templates/dashboard.html",
        "templates/index.html",
        "templates/interview.html",
        "templates/interview_experiences.html",
        "templates/applications.html",
    ):
        content = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "css/components/skeleton.css" in content

    dash_html = (TEMPLATES_DIR / "dashboard.html").read_text(encoding="utf-8")
    assert "components/skeletons/skill_gap.html" in dash_html
    assert "components/skeletons/resume_analysis.html" in dash_html


def test_all_skeleton_partials_exist():
    expected = {
        "_macros.html",
        "dashboard.html",
        "resume_analysis.html",
        "job_listing.html",
        "mock_interview.html",
        "skill_gap.html",
        "table.html",
        "card.html",
        "stats.html",
        "list.html",
        "profile.html",
    }
    actual = {p.name for p in SKELETONS_DIR.glob("*.html")}
    assert expected.issubset(actual)
