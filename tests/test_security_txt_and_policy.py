"""Tests for RFC 9116 security.txt, expiry enforcement, disclosure page, and footer links (#1141)."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if importlib.util.find_spec("dotenv") is None and "dotenv" not in sys.modules:
    _dotenv_stub = types.ModuleType("dotenv")
    _dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = _dotenv_stub

HAS_FLASK = importlib.util.find_spec("flask") is not None

from utils.security_txt import (  # noqa: E402
    check_security_txt,
    get_disclosure_policy_context,
    main as security_txt_main,
    render_security_txt,
    validate_security_txt_expiry,
)


class TestSecurityTxtAndPolicy(unittest.TestCase):
    """Verify RFC 9116 formatting, expiry check failures, footer links, and routes."""

    def test_renders_rfc9116_fields_from_configuration(self) -> None:
        cfg = {
            "BASE_URL": "https://placements.campus.edu/",
            "SECURITY_TXT_CONTACT": "sec-team@campus.edu, https://campus.edu/security-form",
            "SECURITY_TXT_EXPIRES": "2028-06-30T23:59:59Z",
            "SECURITY_TXT_LANGUAGES": "en, hi",
            "SECURITY_TXT_ENCRYPTION_KEY_URL": "https://placements.campus.edu/pgp.asc",
            "SECURITY_TXT_ACKNOWLEDGMENTS_URL": "https://placements.campus.edu/hall-of-fame",
        }
        rendered = render_security_txt(app_config=cfg)
        lines = rendered.splitlines()

        self.assertIn("Contact: mailto:sec-team@campus.edu", lines)
        self.assertIn("Contact: https://campus.edu/security-form", lines)
        self.assertIn("Expires: 2028-06-30T23:59:59Z", lines)
        self.assertIn("Preferred-Languages: en, hi", lines)
        self.assertIn("Policy: https://placements.campus.edu/security", lines)
        self.assertIn("Canonical: https://placements.campus.edu/.well-known/security.txt", lines)
        self.assertIn("Encryption: https://placements.campus.edu/pgp.asc", lines)
        self.assertIn("Acknowledgments: https://placements.campus.edu/hall-of-fame", lines)

    def test_expiry_validation_rejects_past_and_invalid_timestamps(self) -> None:
        fixed_now = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)

        ok_future, _ = validate_security_txt_expiry("2027-12-31T23:59:59Z", now=fixed_now)
        self.assertTrue(ok_future)

        ok_past, msg_past = validate_security_txt_expiry("2025-01-01T00:00:00Z", now=fixed_now)
        self.assertFalse(ok_past)
        self.assertIn("expired", msg_past.lower())

        ok_naive, _ = validate_security_txt_expiry("2028-01-01T00:00:00", now=fixed_now)
        self.assertFalse(ok_naive)

        ok_bad, _ = validate_security_txt_expiry("not-a-timestamp", now=fixed_now)
        self.assertFalse(ok_bad)

        ok_check, _ = check_security_txt(
            app_config={"SECURITY_TXT_EXPIRES": "2020-01-01T00:00:00Z"},
            now=fixed_now,
        )
        self.assertFalse(ok_check)

        import config

        with patch.object(config, "SECURITY_TXT_EXPIRES", "2020-01-01T00:00:00Z"):
            self.assertEqual(security_txt_main(["--check"]), 1)

        self.assertEqual(security_txt_main(["--check"]), 0)

    def test_disclosure_policy_context_exposes_contacts_and_urls(self) -> None:
        ctx = get_disclosure_policy_context(
            app_config={
                "BASE_URL": "https://campus.edu",
                "SECURITY_TXT_CONTACT": "mailto:sec@campus.edu",
                "SECURITY_TXT_EXPIRES": "2027-12-31T23:59:59Z",
                "SECURITY_TXT_LANGUAGES": "en",
            }
        )
        self.assertEqual(ctx["primary_email"], "sec@campus.edu")
        self.assertEqual(ctx["security_txt_url"], "https://campus.edu/.well-known/security.txt")
        self.assertEqual(ctx["policy_url"], "https://campus.edu/security")
        self.assertTrue(ctx["expiry_valid"])

    def test_footer_templates_link_vulnerability_disclosure_page(self) -> None:
        footer_templates = [
            "templates/base.html",
            "templates/index.html",
            "templates/dashboard.html",
            "templates/history.html",
            "templates/status.html",
            "templates/login.html",
            "templates/register.html",
            "templates/terms_accept.html",
            "templates/privacy.html",
            "templates/terms.html",
        ]
        base_text = (PROJECT_ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        for rel in footer_templates:
            text = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            if '{% extends "base.html" %}' in text:
                text = text + "\n" + base_text
            has_link = "url_for('security_policy')" in text or 'href="/security"' in text
            self.assertTrue(has_link, f"Footer in {rel} missing Vulnerability Disclosure link")

    @unittest.skipUnless(HAS_FLASK, "Flask required for HTTP route tests")
    def test_security_txt_and_disclosure_page_routes_are_publicly_accessible(self) -> None:
        import config
        from routes import create_app

        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "sec_txt.db"
            with patch.object(config, "DATABASE_PATH", str(db_path)):
                app = create_app(
                    {
                        "TESTING": True,
                        "ENFORCE_LOGIN_IN_TESTS": True,
                        "DATABASE_PATH": str(db_path),
                        "BASE_URL": "https://placements.campus.edu",
                        "SECURITY_TXT_CONTACT": "mailto:security@campus.edu",
                        "SECURITY_TXT_EXPIRES": "2028-12-31T23:59:59Z",
                        "SECURITY_TXT_LANGUAGES": "en, fr",
                    }
                )
            client = app.test_client()

            txt_resp = client.get("/.well-known/security.txt")
            self.assertEqual(txt_resp.status_code, 200)
            self.assertIn("text/plain", txt_resp.content_type)
            body = txt_resp.get_data(as_text=True)
            self.assertIn("Contact: mailto:security@campus.edu", body)
            self.assertIn("Expires: 2028-12-31T23:59:59Z", body)
            self.assertIn("Preferred-Languages: en, fr", body)
            self.assertIn("Policy: https://placements.campus.edu/security", body)

            policy_resp = client.get("/security")
            self.assertEqual(policy_resp.status_code, 200)
            html = policy_resp.get_data(as_text=True)
            self.assertIn("Vulnerability Disclosure Policy", html)
            self.assertIn("security@campus.edu", html)
            self.assertIn("/.well-known/security.txt", html)


if __name__ == "__main__":
    unittest.main()
