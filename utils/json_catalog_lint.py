"""Batch JSON catalog syntax and basic shape validator for data/.

Validates that every *.json file under a data directory parses cleanly and is
a JSON object or list.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List


def lint_json_catalogs(data_dir: str | Path) -> Dict[str, object]:
    """Validate JSON syntax across all *.json files in data_dir."""
    root = Path(data_dir)
    if not root.exists():
        return {"ok": False, "checked": 0, "errors": [f"Directory not found: {data_dir}"]}

    errors: List[str] = []
    checked = 0
    for path in sorted(root.glob("*.json")):
        checked += 1
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        if not isinstance(payload, (dict, list)):
            errors.append(f"{path.name}: root value must be object or array")
    return {"ok": len(errors) == 0, "checked": checked, "errors": errors}
