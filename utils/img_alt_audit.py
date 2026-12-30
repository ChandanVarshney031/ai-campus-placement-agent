"""Image alt-text coverage auditor for HTML templates."""
from __future__ import annotations

import re
from typing import Dict, List


IMG_RE = re.compile(r"<img\b[^>]*>", re.I)


def find_missing_alt_images(html: str) -> Dict[str, object]:
    tags = [m.group(0) for m in IMG_RE.finditer(html)]
    missing: List[str] = [t for t in tags if "alt=" not in t.lower()]
    return {
        "total_images": len(tags),
        "missing_alt_count": len(missing),
        "missing_tags": missing,
    }
