"""
Tests for Unified Tools Directory & Blueprint Registry Coverage (#3407).
======================================================================
Verifies:
1. Single source-of-truth registry (`utils/tools_registry.py`) includes category, short
   description, keywords, and URL for every registered blueprint, with each blueprint
   appearing exactly once.
2. Search and category filtering work accurately on backend & client-side DOM.
3. `GET /tools` and `GET /api/tools` serve the rendered directory without duplicated lists.
4. `static/js/tools_directory.js` runs cleanly without JavaScript errors (via Node when available)
   and includes keyboard accessibility (Arrow keys, Home/End, Escape, aria-pressed).
"""

from __future__ import annotations

from collections import Counter
import importlib.util
from pathlib import Path
import shutil
import subprocess
import unittest

from utils.tools_registry import (
    TOOLS_REGISTRY,
    audit_registry_against_blueprints,
    discover_registered_blueprint_names_static,
    filter_tools,
    get_all_tools,
    get_tool_categories,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
HAS_FLASK = importlib.util.find_spec("flask") is not None
HAS_NODE = shutil.which("node") is not None


class TestToolsRegistryAndStaticContract3407(unittest.TestCase):
    """Unit and static coverage tests for the unified tools registry."""

    def test_every_statically_registered_blueprint_appears_exactly_once(self):
        discovered = discover_registered_blueprint_names_static(REPO_ROOT)
        self.assertGreaterEqual(len(discovered), 90)
        self.assertEqual(
            len(discovered),
            len(set(discovered)),
            "routes/__init__.py registered duplicate blueprint names",
        )

        audit = audit_registry_against_blueprints(discovered)
        self.assertTrue(
            audit["valid"],
            (
                f"Registry blueprint mismatch: missing={audit['missing']}, "
                f"duplicates={audit['duplicates']}, extra={audit['extra']}"
            ),
        )
        self.assertEqual(audit["total_blueprints"], audit["total_registry"])

    def test_every_tool_entry_has_category_short_description_keywords_and_url(self):
        id_counts = Counter(entry.id for entry in TOOLS_REGISTRY)
        bp_counts = Counter(entry.blueprint for entry in TOOLS_REGISTRY)
        self.assertEqual([k for k, v in id_counts.items() if v > 1], [])
        self.assertEqual([k for k, v in bp_counts.items() if v > 1], [])

        for entry in TOOLS_REGISTRY:
            self.assertTrue(entry.title.strip(), f"Empty title for {entry.blueprint}")
            self.assertTrue(entry.category.strip(), f"Empty category for {entry.blueprint}")
            self.assertTrue(entry.description.strip(), f"Empty description for {entry.blueprint}")
            self.assertLessEqual(
                len(entry.description),
                180,
                f"Description too long for {entry.blueprint}",
            )
            self.assertGreaterEqual(
                len(entry.keywords),
                2,
                f"Expected >=2 keywords for {entry.blueprint}",
            )
            self.assertTrue(entry.url.startswith("/"), f"Invalid URL for {entry.blueprint}: {entry.url}")

    def test_search_and_category_filtering_from_single_registry(self):
        all_tools = get_all_tools()
        categories = get_tool_categories()
        self.assertGreaterEqual(len(categories), 6)
        self.assertEqual(sum(c["count"] for c in categories), len(all_tools))

        # Keyword search across description/keywords
        cefr_hits = filter_tools(query="cefr")
        self.assertTrue(any(t["blueprint"] == "language_checker" for t in cefr_hits))

        # Category filter
        coding_cat = filter_tools(category="Practice & Coding")
        self.assertTrue(coding_cat)
        self.assertTrue(all(t["category"] == "Practice & Coding" for t in coding_cat))

        # Combined search + category filter
        combined = filter_tools(query="whiteboard", category="Practice & Coding")
        self.assertEqual([t["blueprint"] for t in combined], ["system_design"])

        # Unknown query yields empty list cleanly
        self.assertEqual(filter_tools(query="zzz_no_such_tool_3407"), [])

    def test_template_and_js_consume_registry_without_duplicating_list(self):
        template_src = (REPO_ROOT / "templates" / "tools_directory.html").read_text(encoding="utf-8")
        self.assertIn("{% for tool in tools %}", template_src)
        self.assertIn("{% for cat in categories %}", template_src)
        self.assertIn('role="search"', template_src)
        self.assertIn('aria-live="polite"', template_src)
        self.assertIn("js/tools_directory.js", template_src)

        # Ensure JS filters rendered cards and does not maintain a hardcoded second list
        js_src = (REPO_ROOT / "static" / "js" / "tools_directory.js").read_text(encoding="utf-8")
        self.assertIn("data-tool-card", js_src)
        self.assertIn("ArrowRight", js_src)
        self.assertIn("Escape", js_src)
        self.assertIn("aria-pressed", js_src)
        self.assertNotIn("senior_stories", js_src)
        self.assertNotIn("language_checker", js_src)

        base_src = (REPO_ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('href="/tools"', base_src)

    def test_frontend_filter_script_passes_node_suite_when_available(self):
        if not HAS_NODE:
            return
        res = subprocess.run(
            ["node", "--test", "tests/js/tools_directory.test.mjs"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(res.returncode, 0, f"Node test failed:\n{res.stdout}\n{res.stderr}")


@unittest.skipUnless(HAS_FLASK, "Flask runtime is required for live app blueprint tests")
class TestFlaskToolsDirectory3407(unittest.TestCase):
    """Integration tests checking live Flask blueprints against the Tools Directory."""

    @classmethod
    def setUpClass(cls):
        from routes import create_app

        cls.app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
        cls.client = cls.app.test_client()

    def test_live_flask_every_registered_blueprint_appears_once_in_registry(self):
        audit = audit_registry_against_blueprints(self.app.blueprints.keys())
        self.assertTrue(
            audit["valid"],
            (
                f"Live app blueprint mismatch: missing={audit['missing']}, "
                f"duplicates={audit['duplicates']}, extra={audit['extra']}"
            ),
        )

    def test_tools_page_and_api_render_all_tools_and_support_filters(self):
        resp = self.client.get("/tools")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("All Tools Directory", html)
        self.assertIn("Practice &amp; Coding", html)
        for entry in TOOLS_REGISTRY:
            self.assertIn(f'data-blueprint="{entry.blueprint}"', html)

        # Filtered server-side HTML fallback works even with JS off
        q_resp = self.client.get("/tools?q=cefr&category=Resume+%26+Profile")
        self.assertEqual(q_resp.status_code, 200)
        self.assertIn("language_checker", q_resp.get_data(as_text=True))

        # JSON API check
        api_resp = self.client.get("/api/tools?q=teleprompter")
        self.assertEqual(api_resp.status_code, 200)
        payload = api_resp.get_json()
        self.assertIs(payload["success"], True)
        self.assertEqual(payload["total_count"], len(TOOLS_REGISTRY))
        self.assertTrue(any(item["blueprint"] == "intro_video" for item in payload["tools"]))


if __name__ == "__main__":
    unittest.main()
