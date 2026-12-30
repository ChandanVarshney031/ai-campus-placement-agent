"""
Tests for preserving form input when validation fails (Issue #1603).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.form_validation_state import preserve_submitted_fields


def test_preserves_submitted_values_and_strips_passwords():
    res = preserve_submitted_fields(
        submitted={
            "company": "Google",
            "role": "SWE",
            "notes": "Referral from alumni",
            "password": "my-secret-password",
        },
        errors={"deadline": "Please enter a valid future date."},
    )
    assert res["valid"] is False
    assert res["preserved_values"]["company"] == "Google"
    assert res["preserved_values"]["notes"] == "Referral from alumni"
    assert "password" not in res["preserved_values"]
    assert res["first_error_field"] == "deadline"


def test_js_form_preserver_module_exists():
    js_path = os.path.join(
        os.path.dirname(__file__), "..", "static", "js", "modules", "form_validation_preserver.js"
    )
    assert os.path.exists(js_path)
    with open(js_path, encoding="utf-8") as fh:
        content = fh.read()
    assert "captureFormSnapshot" in content
    assert "restoreFormSnapshot" in content
    assert "preventDefault" in content
