import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

try:
    import jinja2  # type: ignore

    _HAS_JINJA2 = True
except Exception:
    jinja2 = None
    _HAS_JINJA2 = False


class TestAnalysisSectionNav2439(unittest.TestCase):
    def test_partial_and_dashboard_anchors_exist_without_duplicate_ids(self):
        partial_path = REPO_ROOT / "templates" / "_analysis_section_nav.html"
        dashboard_path = REPO_ROOT / "templates" / "dashboard.html"
        self.assertTrue(partial_path.exists())

        partial_html = partial_path.read_text(encoding="utf-8")
        dashboard_html = dashboard_path.read_text(encoding="utf-8")

        self.assertIn('{% include "_analysis_section_nav.html" %}', dashboard_html)
        self.assertIn("js/analysis_section_nav.js", dashboard_html)

        # Mobile dropdown + desktop list both exist with ARIA semantics
        self.assertIn('id="analysisSectionNav"', partial_html)
        self.assertIn('id="analysisSectionDropdownBtn"', partial_html)
        self.assertIn('id="analysisSectionDropdownMenu"', partial_html)
        self.assertIn('id="analysisSectionList"', partial_html)
        self.assertIn('aria-expanded="false"', partial_html)
        self.assertIn('role="menu"', partial_html)
        self.assertIn('d-md-none', partial_html)
        self.assertIn('d-none d-md-flex', partial_html)

        # Every section target referenced by the nav exists in templates/dashboard.html
        targets = set(re.findall(r'data-section-target="([^"]+)"', partial_html))
        self.assertGreaterEqual(len(targets), 6)
        for target_id in targets:
            self.assertIn(
                f'id="{target_id}"',
                dashboard_html,
                f"Anchor target id={target_id!r} not found in templates/dashboard.html",
            )

    def test_css_sticky_mobile_touch_targets_and_reduced_motion_rules(self):
        css_text = (REPO_ROOT / "static" / "css" / "style.css").read_text(encoding="utf-8")
        self.assertEqual(css_text.count("{"), css_text.count("}"))
        self.assertIn(".analysis-section-nav {", css_text)
        self.assertIn("position: sticky;", css_text)
        self.assertIn(".analysis-section-link.is-active", css_text)
        self.assertIn("@media (max-width: 767.98px)", css_text)
        self.assertIn("min-height: 44px;", css_text)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css_text)
        self.assertIn(':root[data-reduced-motion="true"] .analysis-section-link', css_text)

    def test_js_module_exists_handles_reduced_motion_and_fits_prettier_width(self):
        js_path = REPO_ROOT / "static" / "js" / "analysis_section_nav.js"
        self.assertTrue(js_path.exists())
        src = js_path.read_text(encoding="utf-8")
        self.assertIn("prefers-reduced-motion", src)
        self.assertIn("aria-current", src)
        self.assertIn("Escape", src)
        self.assertIn("ArrowDown", src)
        self.assertIn("ArrowRight", src)

        long_lines = [
            (idx + 1, len(line))
            for idx, line in enumerate(src.splitlines())
            if len(line) > 100
        ]
        self.assertEqual(long_lines, [], f"Lines over 100 chars: {long_lines}")

    @unittest.skipUnless(_HAS_JINJA2, "Jinja2 not installed")
    def test_templates_parse_cleanly_in_jinja2(self):
        env = jinja2.Environment()
        for rel in ("templates/_analysis_section_nav.html", "templates/dashboard.html"):
            env.parse((REPO_ROOT / rel).read_text(encoding="utf-8"), filename=rel)


if __name__ == "__main__":
    unittest.main()
