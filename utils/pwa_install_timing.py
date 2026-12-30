"""PWA install-prompt timing policy helpers."""
from __future__ import annotations

from typing import Dict


def should_show_install_prompt(
    visit_count: int,
    dismissed_recently: bool = False,
    already_installed: bool = False,
    min_visits: int = 2,
) -> Dict[str, object]:
    show = (not already_installed) and (not dismissed_recently) and (visit_count >= min_visits)
    return {
        "show_prompt": show,
        "visit_count": visit_count,
        "reason": "eligible" if show else "deferred",
    }
