"""Schema-diff tool with migration DDL suggestion generation."""
from __future__ import annotations

from typing import Dict, List


def diff_schemas(current: Dict[str, str], target: Dict[str, str], table_name: str = "records") -> Dict[str, object]:
    added = {col: dtype for col, dtype in target.items() if col not in current}
    removed = {col: dtype for col, dtype in current.items() if col not in target}
    changed = {
        col: {"from": current[col], "to": target[col]}
        for col in current
        if col in target and current[col] != target[col]
    }

    sql: List[str] = []
    for col, dtype in sorted(added.items()):
        sql.append(f"ALTER TABLE {table_name} ADD COLUMN {col} {dtype};")
    for col in sorted(removed):
        sql.append(f"ALTER TABLE {table_name} DROP COLUMN {col};")
    for col, info in sorted(changed.items()):
        sql.append(f"ALTER TABLE {table_name} ALTER COLUMN {col} TYPE {info['to']};")

    return {"added": added, "removed": removed, "changed": changed, "migrations": sql}
