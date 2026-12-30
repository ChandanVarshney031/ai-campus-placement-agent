"""
Tests for dynamic dialog accessibility & focus management (Issue #1309).
"""
import os


def test_dynamic_dialog_a11y_module_exists_and_handles_focus():
    js_path = os.path.join(
        os.path.dirname(__file__), "..", "static", "js", "modules", "dynamic_dialog_a11y.js"
    )
    assert os.path.exists(js_path)
    with open(js_path, encoding="utf-8") as fh:
        content = fh.read()
    assert "aria-modal" in content
    assert "openDynamicDialog" in content
    assert "closeDynamicDialog" in content
    assert "triggerEl.focus()" in content
