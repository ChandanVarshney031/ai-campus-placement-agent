"""
Tests for 200% zoom responsive CSS rules (Issue #1305).
"""
import os


def test_zoom_accessibility_css_exists_and_wraps_controls():
    css_path = os.path.join(os.path.dirname(__file__), "..", "static", "css", "zoom_accessibility.css")
    assert os.path.exists(css_path)
    with open(css_path, encoding="utf-8") as fh:
        content = fh.read()
    assert "flex-wrap: wrap" in content
    assert "overflow-x: auto" in content
    assert "min-height: 44px" in content
