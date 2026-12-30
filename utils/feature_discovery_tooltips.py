"""Post-release 'new feature' discovery tooltip registry and unseen filter."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Set


@dataclass(frozen=True)
class FeatureTooltip:
    tooltip_id: str
    target_selector: str
    title: str
    body: str
    release_version: str


def get_unseen_tooltips(
    tooltips: Iterable[FeatureTooltip],
    dismissed_ids: Set[str],
) -> List[FeatureTooltip]:
    return [t for t in tooltips if t.tooltip_id not in dismissed_ids]
