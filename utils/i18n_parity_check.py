"""i18n locale parity checker comparing target locales against en.json.

Reports missing keys per locale file to support automated CI parity gates.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List


def check_locale_parity(locales_dir: str | Path, base_file: str = "en.json") -> Dict[str, object]:
    """Compare all JSON locale files in locales_dir against base_file keys."""
    root = Path(locales_dir)
    base_path = root / base_file
    if not base_path.exists():
        return {"ok": False, "error": f"Base locale not found: {base_file}", "locales": {}}

    base_data = json.loads(base_path.read_text(encoding="utf-8"))
    base_keys = set(base_data.keys()) if isinstance(base_data, dict) else set()
    report: Dict[str, Dict[str, object]] = {}
    all_ok = True

    for path in sorted(root.glob("*.json")):
        if path.name == base_file:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        keys = set(data.keys()) if isinstance(data, dict) else set()
        missing = sorted(base_keys - keys)
        if missing:
            all_ok = False
        report[path.name] = {
            "total_keys": len(keys),
            "missing_count": len(missing),
            "missing_keys": missing,
        }

    return {"ok": all_ok, "base_key_count": len(base_keys), "locales": report}
