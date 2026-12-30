"""Tests for strict CSP without unsafe-inline, per-request nonces, report collection, and template compliance (#3409)."""

from __future__ import annotations

from contextlib import contextmanager
import pathlib
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from jinja2 import Environment, FileSystemLoader

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import config  # noqa: E402
from utils.csp_nonce import (  # noqa: E402
    build_strict_csp_header,
    generate_csp_nonce,
)
from utils.csp_report_service import (  # noqa: E402
    build_csp_report_only_header,
    clear_csp_violation_summaries,
    get_top_csp_violations,
    parse_csp_report_payload,
    record_csp_violations,
)
from utils.csp_template_audit import (  # noqa: E402
    DEFAULT_TEMPLATES_DIR,
    audit_templates_for_csp,
)
from utils.security_headers import build_security_headers  # noqa: E402

try:
    import flask  # noqa: F401
    from app import app as flask_app  # noqa: E402

    HAS_FLASK = True
except (ImportError, SyntaxError):
    flask_app = None
    HAS_FLASK = False


def _parse_csp(header: str) -> dict[str, list[str]]:
    parsed: dict[str, list[str]] = {}
    for chunk in header.split(";"):
        part = chunk.strip()
        if not part:
            continue
        tokens = part.split()
        parsed[tokens[0]] = tokens[1:]
    return parsed


class TestStrictCspHeaderAndRollout(unittest.TestCase):
    """Validates strict CSP headers, staged report-only -> enforce rollout, and top-violation tracking."""

    def test_enforced_csp_excludes_unsafe_inline_and_uses_unique_nonce(self):
        n1 = generate_csp_nonce()
        n2 = generate_csp_nonce()
        self.assertNotEqual(n1, n2)
        self.assertGreaterEqual(len(n1), 16)

        headers = build_security_headers(
            nonce=n1,
            enforcement_stage="enforce",
            report_only_enabled=True,
        )
        enforced = _parse_csp(headers["Content-Security-Policy"])
        self.assertIn("'self'", enforced["script-src"])
        self.assertIn(f"'nonce-{n1}'", enforced["script-src"])
        self.assertNotIn("'unsafe-inline'", enforced["script-src"])
        self.assertNotIn("'unsafe-eval'", enforced["script-src"])
        self.assertIn("/api/csp-report", enforced.get("report-uri", []))

        report_only = _parse_csp(headers["Content-Security-Policy-Report-Only"])
        self.assertIn(f"'nonce-{n1}'", report_only["script-src"])
        self.assertNotIn("'unsafe-inline'", report_only["script-src"])

        strict_direct = build_strict_csp_header(n2)
        self.assertIn(f"'nonce-{n2}'", strict_direct)
        self.assertNotIn("'unsafe-inline'", strict_direct.split("style-src")[0])

    def test_staged_rollout_supports_report_only_before_enforced_cutover(self):
        nonce = "stage-nonce-abc"
        stage1 = build_security_headers(
            nonce=nonce,
            enforcement_stage="report_only",
            report_only_enabled=True,
        )
        stage1_ro = _parse_csp(stage1["Content-Security-Policy-Report-Only"])
        self.assertNotIn("'unsafe-inline'", stage1_ro["script-src"])
        self.assertIn(f"'nonce-{nonce}'", stage1_ro["script-src"])

        stage2 = build_security_headers(
            nonce=nonce,
            enforcement_stage="enforce",
            report_only_enabled=True,
        )
        stage2_enforced = _parse_csp(stage2["Content-Security-Policy"])
        self.assertNotIn("'unsafe-inline'", stage2_enforced["script-src"])
        self.assertNotIn("'unsafe-eval'", stage2_enforced["script-src"])
        self.assertIn(f"'nonce-{nonce}'", stage2_enforced["script-src"])

    def test_report_collection_tracks_and_ranks_top_violations_before_enforcement(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(pathlib.Path(tmpdir) / "csp_top.db")

            @contextmanager
            def _tmp_conn():
                conn = sqlite3.connect(db_path)
                conn.row_factory = sqlite3.Row
                try:
                    yield conn
                    conn.commit()
                finally:
                    conn.close()

            @contextmanager
            def _tmp_tx():
                conn = sqlite3.connect(db_path)
                conn.row_factory = sqlite3.Row
                try:
                    cur = conn.cursor()
                    yield cur
                    conn.commit()
                finally:
                    conn.close()

            import utils.csp_report_service as crs

            with (
                patch.object(config, "DATABASE_PATH", db_path),
                patch.object(crs, "_get_connection", _tmp_conn),
                patch.object(crs, "_transaction", _tmp_tx),
            ):
                clear_csp_violation_summaries()

                reports = [
                    b'{"csp-report": {"violated-directive": "script-src-attr", "blocked-uri": "inline"}}',
                    b'{"csp-report": {"violated-directive": "script-src-attr", "blocked-uri": "inline"}}',
                    b'{"csp-report": {"violated-directive": "script-src-elem", "blocked-uri": "inline"}}',
                    b'[{"type": "csp-violation", "body": {"effectiveDirective": "script-src", "blockedURL": "https://cdn.example.invalid/app.js?token=secret"}}]',
                ]
                for raw in reports:
                    items = parse_csp_report_payload(raw)
                    record_csp_violations(items)

                top = get_top_csp_violations(limit=5)
                self.assertEqual(len(top), 3)
                self.assertEqual(top[0]["directive"], "script-src-attr")
                self.assertEqual(top[0]["blocked_host"], "inline")
                self.assertEqual(top[0]["hit_count"], 2)
                self.assertEqual(top[-1]["blocked_host"], "cdn.example.invalid")

    def test_report_only_header_builder_also_supports_per_request_nonce(self):
        header = build_csp_report_only_header(nonce="ro-nonce-123")
        parsed = _parse_csp(header)
        self.assertIn("'nonce-ro-nonce-123'", parsed["script-src"])
        self.assertNotIn("'unsafe-inline'", parsed["script-src"])


class TestTemplatesContainNoUnauthorizedInlineScripts(unittest.TestCase):
    """Static and rendered checks preventing un-nonced scripts or inline on* handlers."""

    def test_repository_templates_have_zero_inline_handlers_or_unnonced_scripts(self):
        report = audit_templates_for_csp(DEFAULT_TEMPLATES_DIR)
        self.assertGreater(report.templates_checked, 200)
        self.assertTrue(report.ok, msg=f"CSP violations found in templates:\n{report.format_failures()}")

    def test_audit_detects_unauthorized_inline_script_and_inline_handler(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_dir = pathlib.Path(tmpdir)
            (tpl_dir / "bad_inline.html").write_text(
                "<html><body><button onclick=\"alert(1)\">Go</button><script>alert(2)</script></body></html>",
                encoding="utf-8",
            )
            (tpl_dir / "good.html").write_text(
                '<html><body><button data-csp-action="reload">Ok</button><script nonce="{{ csp_nonce() }}">console.log(1)</script></body></html>',
                encoding="utf-8",
            )

            report = audit_templates_for_csp(tpl_dir)
            self.assertFalse(report.ok)
            self.assertEqual(len(report.inline_handlers), 1)
            self.assertEqual(len(report.unauthorized_inline_scripts), 1)
            self.assertEqual(report.inline_handlers[0].template, "bad_inline.html")
            self.assertEqual(report.unauthorized_inline_scripts[0].template, "bad_inline.html")

    def test_static_event_handler_script_exists_and_rendered_scripts_carry_nonce(self):
        handler_js = REPO_ROOT / "static" / "js" / "csp_event_handlers.js"
        self.assertTrue(handler_js.is_file())
        js_src = handler_js.read_text(encoding="utf-8")
        self.assertIn("data-csp-action", js_src)
        self.assertIn("data-csp-submit-on-change", js_src)
        self.assertIn("data-csp-confirm", js_src)

        env = Environment(loader=FileSystemLoader(str(DEFAULT_TEMPLATES_DIR)))
        env.globals["url_for"] = lambda ep, **kw: ("/static/" + kw["filename"]) if ep == "static" else f"/{ep}"
        env.globals["csrf_token"] = lambda: "test-csrf"
        env.globals["csp_nonce"] = lambda: "rendered-nonce-xyz"
        env.globals["get_flashed_messages"] = lambda **kw: []
        env.globals["build_report_problem_url"] = lambda **kw: "https://example.invalid/issue"
        env.globals["feature_flags"] = {"aptitude": True, "gd_practice": True}
        env.globals["session"] = {}
        env.globals["request"] = type("Req", (), {"path": "/"})()
        env.globals["branding"] = {"product_name": "AI Campus Placement Agent", "short_name": "AI Campus"}

        for tpl_name, ctx in (
            ("base.html", {}),
            ("403.html", {"request_id": "req-1"}),
            ("404.html", {"request_id": "req-2"}),
            ("500.html", {"request_id": "req-3"}),
            ("csrf_error.html", {"error_description": "Missing token"}),
            ("announcement_banner.html", {"active_announcements": [{"id": "a1", "severity": "info", "text": "Notice"}]}),
        ):
            html = env.get_template(tpl_name).render(**ctx)
            self.assertNotIn("onclick=", html.lower())
            self.assertNotIn("onchange=", html.lower())
            for attrs in re.findall(r"<script\b([^>]*)>", html, flags=re.IGNORECASE):
                if re.search(r"\bsrc\s*=", attrs, flags=re.IGNORECASE):
                    continue
                if re.search(r'type\s*=\s*["\']application/(?:ld\+)?json["\']', attrs, flags=re.IGNORECASE):
                    continue
                self.assertIn('nonce="rendered-nonce-xyz"', attrs, msg=f"Missing nonce in rendered {tpl_name}: <script {attrs}>")


@unittest.skipUnless(HAS_FLASK, "Flask runtime is required for live HTTP header nonce checks")
class TestLiveFlaskStrictCspHeaders(unittest.TestCase):
    """Verifies live Flask responses emit strict nonced CSP without unsafe-inline."""

    def test_each_request_gets_fresh_nonce_matching_csp_header(self):
        flask_app.config["TESTING"] = True
        with flask_app.test_client() as client:
            r1 = client.get("/")
            r2 = client.get("/")
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)

            csp1 = r1.headers.get("Content-Security-Policy", "")
            csp2 = r2.headers.get("Content-Security-Policy", "")
            script1 = [p for p in csp1.split(";") if p.strip().startswith("script-src")][0]
            script2 = [p for p in csp2.split(";") if p.strip().startswith("script-src")][0]

            self.assertNotIn("'unsafe-inline'", script1)
            self.assertNotIn("'unsafe-eval'", script1)

            m1 = re.search(r"'nonce-([^']+)'", script1)
            m2 = re.search(r"'nonce-([^']+)'", script2)
            self.assertIsNotNone(m1)
            self.assertIsNotNone(m2)
            self.assertNotEqual(m1.group(1), m2.group(1))
            self.assertIn(f'nonce="{m1.group(1)}"', r1.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
