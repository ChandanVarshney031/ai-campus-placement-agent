"""
Tests for sticky navigation focus clearance CSS (Issue #1601).
"""
import os


def test_sticky_focus_clearance_css_sets_scroll_padding_and_margin():
    css_path = os.path.join(
        os.path.dirname(__file__), "..", "static", "css", "sticky_focus_clearance.css"
    )
    assert os.path.exists(css_path)
    with open(css_path, encoding="utf-8") as fh:
        content = fh.read()
    assert "scroll-padding-top:" in content
    assert "scroll-margin-top:" in content
    assert "input:focus" in content
    assert "textarea:focus" in content
