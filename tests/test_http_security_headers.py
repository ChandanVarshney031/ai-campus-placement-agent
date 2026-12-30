import re
import sys
import types
import unittest
from pathlib import Path
from urllib.parse import urlparse


def _ensure_optional_stubs():
    if "dotenv" not in sys.modules:
        try:
            import dotenv  # noqa: F401
        except ImportError:
            mod = types.ModuleType("dotenv")
            mod.load_dotenv = lambda *args, **kwargs: False
            sys.modules["dotenv"] = mod


try:
    import flask as _real_flask  # noqa: F401
    from app import app as flask_app

    _HAS_FLASK_APP = True
except (ImportError, SyntaxError):
    flask_app = None
    _HAS_FLASK_APP = False

_ensure_optional_stubs()

from utils.security_headers import (  # noqa: E402
    BOOTSTRAP_CDN_ORIGIN,
    FONTAWESOME_CDN_ORIGIN,
    apply_security_headers,
    build_csp_directives,
    build_security_headers,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class _DummyResponse:
    def __init__(self):
        self.headers = {}


def _parse_csp(csp_header: str):
    parsed = {}
    for directive in csp_header.split(";"):
        part = directive.strip()
        if not part:
            continue
        tokens = part.split()
        parsed[tokens[0]] = tokens[1:]
    return parsed


class TestHTTPResponseSecurityHeaders(unittest.TestCase):
    def test_required_security_headers_set_on_response(self):
        resp = _DummyResponse()
        apply_security_headers(resp, report_only_enabled=False)

        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertEqual(resp.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertIn("microphone=(self)", resp.headers.get("Permissions-Policy", ""))

        csp = _parse_csp(resp.headers.get("Content-Security-Policy", ""))
        self.assertIn("'self'", csp.get("default-src", []))
        self.assertIn("'self'", csp.get("frame-ancestors", []))
        self.assertIn("'none'", csp.get("object-src", []))
        self.assertIn("'self'", csp.get("base-uri", []))

    def test_csp_permits_bootstrap_and_local_scripts_across_templates(self):
        directives = _parse_csp("; ".join(build_csp_directives(nonce="test-csp-nonce")))

        self.assertIn("'self'", directives["script-src"])
        self.assertIn("'nonce-test-csp-nonce'", directives["script-src"])
        self.assertNotIn("'unsafe-inline'", directives["script-src"])
        self.assertNotIn("'unsafe-eval'", directives["script-src"])
        self.assertIn(BOOTSTRAP_CDN_ORIGIN, directives["script-src"])
        self.assertIn("'self'", directives["style-src"])
        self.assertIn(BOOTSTRAP_CDN_ORIGIN, directives["style-src"])
        self.assertIn(FONTAWESOME_CDN_ORIGIN, directives["style-src"])
        self.assertIn(BOOTSTRAP_CDN_ORIGIN, directives["font-src"])
        self.assertIn(FONTAWESOME_CDN_ORIGIN, directives["font-src"])

        allowed_script_origins = set(directives["script-src"])
        for tpl_name in ("index.html", "login.html", "dashboard.html", "interview.html"):
            tpl_path = PROJECT_ROOT / "templates" / tpl_name
            if not tpl_path.exists():
                continue
            html = tpl_path.read_text(encoding="utf-8")
            for src in re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', html, flags=re.IGNORECASE):
                if src.startswith(("http://", "https://")):
                    origin = f"{urlparse(src).scheme}://{urlparse(src).netloc}"
                    self.assertIn(origin, allowed_script_origins, msg=f"Blocked script origin in {tpl_name}: {src}")
                else:
                    # Local scripts rendered via /static/... or url_for('static', ...) require 'self'
                    self.assertIn("'self'", allowed_script_origins)

    def test_captcha_provider_origins_appended_when_enabled(self):
        turnstile = build_security_headers(
            captcha_enabled=True,
            captcha_provider="turnstile",
            report_only_enabled=False,
        )
        self.assertIn("https://challenges.cloudflare.com", turnstile["Content-Security-Policy"])

        hcaptcha = build_security_headers(
            captcha_enabled=True,
            captcha_provider="hcaptcha",
            report_only_enabled=False,
        )
        self.assertIn("https://js.hcaptcha.com", hcaptcha["Content-Security-Policy"])
        self.assertIn("https://api.hcaptcha.com", hcaptcha["Content-Security-Policy"])

    @unittest.skipUnless(_HAS_FLASK_APP, "Flask dependencies not installed in local Python environment")
    def test_key_flask_routes_return_security_headers(self):
        flask_app.config["TESTING"] = True
        with flask_app.test_client() as client:
            for path in ("/", "/login", "/status", "/api/health", "/api/companies/General"):
                with self.subTest(route=path):
                    res = client.get(path)
                    self.assertIn(res.status_code, (200, 302, 503))
                    self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(res.headers.get("X-Frame-Options"), "SAMEORIGIN")
                    self.assertEqual(res.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
                    csp = res.headers.get("Content-Security-Policy", "")
                    self.assertIn("default-src 'self'", csp)
                    self.assertIn("https://cdn.jsdelivr.net", csp)


if __name__ == "__main__":
    unittest.main()
