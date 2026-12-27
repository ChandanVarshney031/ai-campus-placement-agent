"""Staged dependency-update risk classifier for automated PR rollouts.

Classifies version bumps (patch/minor/major) and dev-only dependencies into
auto-merge vs manual-review rollout tiers.
"""

from __future__ import annotations

from typing import Dict


def classify_dependency_bump(
    bump_type: str,
    is_dev_dependency: bool = False,
) -> Dict[str, object]:
    """Determine rollout policy for a dependency update bump."""
    kind = bump_type.strip().lower()
    if kind == "patch" or (kind == "minor" and is_dev_dependency):
        return {"bump_type": kind, "tier": "auto_merge_on_green_ci", "requires_manual_review": False}
    if kind == "minor":
        return {"bump_type": kind, "tier": "staged_rollout", "requires_manual_review": True}
    return {"bump_type": kind, "tier": "manual_review_required", "requires_manual_review": True}
