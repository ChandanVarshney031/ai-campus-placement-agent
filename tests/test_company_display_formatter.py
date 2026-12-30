"""
Tests for preventing long company names from breaking mobile layouts (Issue #1604).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.company_display_formatter import format_company_display


def test_long_company_name_is_truncated_for_mobile_preserving_full_name():
    long_name = "International Enterprise Cloud Solutions & Consulting Private Limited"
    res = format_company_display(long_name, max_mobile_chars=28)

    assert res["full_name"] == long_name
    assert len(res["mobile_label"]) <= 28
    assert res["mobile_label"].endswith("…")
    assert res["is_truncated"] == "true"


def test_short_company_name_is_not_truncated():
    res = format_company_display("Google", max_mobile_chars=28)
    assert res["full_name"] == "Google"
    assert res["mobile_label"] == "Google"
    assert res["is_truncated"] == "false"


def test_overflow_css_contains_mobile_wrapping_rules():
    css_path = os.path.join(os.path.dirname(__file__), "..", "static", "css", "company_name_overflow.css")
    assert os.path.exists(css_path)
    with open(css_path, encoding="utf-8") as fh:
        content = fh.read()
    assert "overflow-wrap: anywhere" in content
    assert "text-overflow: ellipsis" in content
    assert "min-width: 0" in content
