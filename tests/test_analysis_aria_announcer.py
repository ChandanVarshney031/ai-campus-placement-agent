"""
Tests for screen-reader analysis progress announcer (Issue #1599).
"""
import os


def test_analysis_aria_announcer_module_exists():
    js_path = os.path.join(
        os.path.dirname(__file__), "..", "static", "js", "modules", "analysis_aria_announcer.js"
    )
    assert os.path.exists(js_path)
    with open(js_path, encoding="utf-8") as fh:
        content = fh.read()
    assert "createAnalysisAnnouncer" in content
    assert "aria-live" in content
    assert "assertive" in content
    assert "polite" in content
