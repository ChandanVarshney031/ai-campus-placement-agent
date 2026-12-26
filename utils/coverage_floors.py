"""Per-module coverage threshold checker for CI ratcheting.

Compares observed coverage percentages against per-package or per-module floors.
"""

from __future__ import annotations

from typing import Dict, List


DEFAULT_MODULE_FLOORS: Dict[str, float] = {
    "utils": 60.0,
    "blueprints": 50.0,
    "routes": 50.0,
}


def check_coverage_floors(
    observed: Dict[str, float],
    floors: Dict[str, float] = DEFAULT_MODULE_FLOORS,
) -> Dict[str, object]:
    """Check observed module coverage against minimum floor thresholds."""
    failures: List[str] = []
    for mod, floor in floors.items():
        actual = float(observed.get(mod, 0.0))
        if actual < float(floor):
            failures.append(f"{mod}: {actual:.1f}% < {floor:.1f}%")
    return {"passed": len(failures) == 0, "failures": failures}
