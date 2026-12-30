"""Foreign-key cascade policy manager with dry-run impact simulation."""
from __future__ import annotations

from typing import Dict, List


def simulate_fk_cascade(
    fk_graph: Dict[str, List[str]],
    root_table: str,
    dry_run: bool = True,
) -> Dict[str, object]:
    affected: List[str] = []
    stack = [root_table]
    seen = set()
    while stack:
        table = stack.pop()
        if table in seen:
            continue
        seen.add(table)
        affected.append(table)
        for child in fk_graph.get(table, []):
            stack.append(child)
    return {
        "root_table": root_table,
        "dry_run": dry_run,
        "affected_tables": affected,
        "would_execute": not dry_run,
    }
