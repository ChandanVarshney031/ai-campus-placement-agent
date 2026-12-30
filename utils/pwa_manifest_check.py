"""PWA manifest completeness checker for icons, shortcuts, screenshots, and share target."""
from __future__ import annotations

from typing import Dict, List


def audit_pwa_manifest(manifest: Dict[str, object]) -> Dict[str, object]:
    missing: List[str] = []
    for key in ("name", "short_name", "start_url", "display", "icons", "shortcuts", "screenshots", "share_target"):
        if not manifest.get(key):
            missing.append(key)
    icons = manifest.get("icons") or []
    has_maskable = isinstance(icons, list) and any(
        isinstance(i, dict) and "maskable" in str(i.get("purpose", "")).lower()
        for i in icons
    )
    if not has_maskable:
        missing.append("maskable_icon")
    return {"complete": len(missing) == 0, "missing": missing}
