"""
Tests for Pre-Stylesheet Inline Theme Resolution & FOUC Prevention (#2937).
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
HAS_NODE = shutil.which("node") is not None


class TestTemplateHeadOrderingAndCssFallback(unittest.TestCase):
    def test_all_page_templates_include_inline_theme_head_before_stylesheets(self):
        templates_dir = REPO_ROOT / "templates"
        checked = 0
        missing_partial: list[str] = []
        wrong_order: list[str] = []
        legacy_blocks: list[str] = []

        for html_file in sorted(templates_dir.rglob("*.html")):
            if "email" in html_file.parts or html_file.name.startswith("_"):
                continue
            src = html_file.read_text(encoding="utf-8")
            if "<head>" not in src and "<head " not in src:
                continue
            checked += 1
            rel = html_file.relative_to(REPO_ROOT).as_posix()

            if 'const savedTheme = (sessionStorage.getItem("themePreference")' in src:
                legacy_blocks.append(rel)

            include_pos = src.find('_theme_head.html"')
            if include_pos == -1:
                include_pos = src.find("_theme_head.html'")
            if include_pos == -1:
                missing_partial.append(rel)
                continue

            css_matches = [
                m.start()
                for m in re.finditer(r'<link[^>]+rel=["\']stylesheet["\']|<link[^>]+href=["\'][^"\']*\.css|<style', src, re.IGNORECASE)
            ]
            if css_matches and include_pos > min(css_matches):
                wrong_order.append(rel)

        self.assertGreater(checked, 100)
        self.assertEqual(legacy_blocks, [], f"Legacy post-CSS theme blocks remain in: {legacy_blocks}")
        self.assertEqual(missing_partial, [], f"Templates missing _theme_head.html: {missing_partial}")
        self.assertEqual(wrong_order, [], f"Templates load CSS before _theme_head.html: {wrong_order}")

    def test_theme_head_partial_contains_inline_script_resolving_saved_and_system(self):
        partial = (REPO_ROOT / "templates" / "_theme_head.html").read_text(encoding="utf-8")
        self.assertRegex(partial, r"<script\b[^>]*>")
        self.assertNotIn(" src=", partial)
        self.assertIn("sessionStorage.getItem", partial)
        self.assertIn("localStorage.getItem", partial)
        self.assertIn("prefers-color-scheme: dark", partial)
        self.assertIn('setAttribute("data-bs-theme"', partial)
        self.assertIn('setAttribute("data-theme-preference"', partial)

    def test_disabled_javascript_dark_fallback_in_stylesheet_and_checklist_documented(self):
        css = (REPO_ROOT / "static" / "css" / "style.css").read_text(encoding="utf-8")
        self.assertIn("@media (prefers-color-scheme: dark)", css)
        self.assertIn(":root:not([data-bs-theme])", css)

        checklist = (REPO_ROOT / "docs" / "THEME_FOUC_CHECKLIST.md").read_text(encoding="utf-8")
        for phrase in ("First Visit", "Saved Light", "Saved Dark", "Disabled JavaScript"):
            self.assertIn(phrase, checklist)


@unittest.skipUnless(HAS_NODE, "Node.js required to execute inline <head> theme script directly")
class TestInlineThemeScriptExecutionNode(unittest.TestCase):
    def _run_inline_script(self, *, session_pref=None, local_theme=None, prefers_dark=False) -> dict:
        partial = (REPO_ROOT / "templates" / "_theme_head.html").read_text(encoding="utf-8")
        m = re.search(r"<script\b[^>]*>(.*?)</script>", partial, re.DOTALL)
        assert m is not None
        inline_js = m.group(1)

        harness = f"""
const vm = require("vm");
const attrs = {{}};
const style = {{}};
const ssMap = {json.dumps({"themePreference": session_pref} if session_pref is not None else {})};
const lsMap = {json.dumps({"theme": local_theme} if local_theme is not None else {})};
const ctx = {{
  sessionStorage: {{
    getItem: (k) => (k in ssMap ? ssMap[k] : null),
    setItem: (k, v) => {{ ssMap[k] = String(v); }},
  }},
  localStorage: {{
    getItem: (k) => (k in lsMap ? lsMap[k] : null),
    setItem: (k, v) => {{ lsMap[k] = String(v); }},
  }},
  document: {{
    documentElement: {{
      style,
      setAttribute: (k, v) => {{ attrs[k] = String(v); }},
      getAttribute: (k) => attrs[k] || null,
    }},
  }},
  window: {{
    matchMedia: (q) => ({{ matches: q.includes("dark") ? {json.dumps(prefers_dark)} : false }}),
  }},
}};
vm.runInNewContext({json.dumps(inline_js)}, ctx);
console.log(JSON.stringify({{ attrs, colorScheme: style.colorScheme }}));
"""
        proc = subprocess.run(
            ["node", "-e", harness],
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(proc.stdout.strip())

    def test_first_visit_respects_prefers_color_scheme(self):
        dark_res = self._run_inline_script(prefers_dark=True)
        self.assertEqual(dark_res["attrs"]["data-bs-theme"], "dark")
        self.assertEqual(dark_res["attrs"]["data-theme-preference"], "system")
        self.assertEqual(dark_res["colorScheme"], "dark")

        light_res = self._run_inline_script(prefers_dark=False)
        self.assertEqual(light_res["attrs"]["data-bs-theme"], "light")
        self.assertEqual(light_res["attrs"]["data-theme-preference"], "system")

    def test_saved_light_wins_over_dark_system_preference(self):
        res_ss = self._run_inline_script(session_pref="light", prefers_dark=True)
        self.assertEqual(res_ss["attrs"]["data-bs-theme"], "light")
        res_ls = self._run_inline_script(local_theme="light", prefers_dark=True)
        self.assertEqual(res_ls["attrs"]["data-bs-theme"], "light")

    def test_saved_dark_wins_over_light_system_preference(self):
        res_ss = self._run_inline_script(session_pref="dark", prefers_dark=False)
        self.assertEqual(res_ss["attrs"]["data-bs-theme"], "dark")
        res_ls = self._run_inline_script(local_theme="dark", prefers_dark=False)
        self.assertEqual(res_ls["attrs"]["data-bs-theme"], "dark")

    def test_explicit_system_session_preference_resolves_to_dark_not_literal_system(self):
        res = self._run_inline_script(session_pref="system", local_theme="light", prefers_dark=True)
        self.assertEqual(res["attrs"]["data-bs-theme"], "dark")
        self.assertEqual(res["attrs"]["data-theme-preference"], "system")


if __name__ == "__main__":
    unittest.main()
