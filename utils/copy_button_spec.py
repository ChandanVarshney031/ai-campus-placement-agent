"""Reusable copy-button metadata spec for codes, links, and Boolean queries.

Generates accessible labels and confirmation messages for one-click copy UI.
"""

from __future__ import annotations

from typing import Dict


def build_copy_button_spec(
    target_id: str,
    label: str = "Copy",
    copied_label: str = "Copied!",
) -> Dict[str, str]:
    """Return accessible attributes and labels for a shared copy button."""
    return {
        "target_id": target_id.strip(),
        "label": label.strip(),
        "copied_label": copied_label.strip(),
        "aria_label": f"{label.strip()} to clipboard",
        "fallback_error": "Press Ctrl+C to copy manually.",
    }
