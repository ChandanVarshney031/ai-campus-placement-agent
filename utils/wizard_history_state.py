"""Wizard step history state helper for back/forward browser navigation.

Builds normalized history state objects and step URLs so browser back goes
to the previous wizard step rather than exiting the flow.
"""

from __future__ import annotations

from typing import Any, Dict


def build_wizard_history_state(
    wizard_id: str,
    step: int,
    total_steps: int,
    base_path: str = "/wizard",
) -> Dict[str, Any]:
    """Construct a History API state dict and deep-linkable URL for a wizard step."""
    total = max(1, int(total_steps))
    clamped = min(total, max(1, int(step)))
    return {
        "wizard_id": wizard_id.strip(),
        "step": clamped,
        "total_steps": total,
        "url": f"{base_path.rstrip('/')}?step={clamped}",
        "can_go_back": clamped > 1,
        "can_go_next": clamped < total,
    }
