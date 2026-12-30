"""
Tests for restoring keyboard focus after closing dialogs (Issue #1598).
"""
import os


def test_dialog_focus_return_module_exists():
    js_path = os.path.join(
        os.path.dirname(__file__), "..", "static", "js", "modules", "dialog_focus_return.js"
    )
    assert os.path.exists(js_path)
    with open(js_path, encoding="utf-8") as fh:
        content = fh.read()
    assert "createDialogFocusController" in content
    assert "onDialogOpen" in content
    assert "onDialogClose" in content
    assert "entry.target.focus()" in content
