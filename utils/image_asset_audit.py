"""Image asset HTML auditor checking loading='lazy' and width/height attributes.

Helps prevent cumulative layout shift (CLS) and unnecessary eager downloads
across Jinja templates.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List


IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)


def audit_img_tags(html_text: str) -> Dict[str, Any]:
    """Inspect <img> tags for missing width, height, alt, or loading attributes."""
    issues: List[Dict[str, object]] = []
    tags = IMG_TAG_RE.findall(html_text or "")
    for idx, tag in enumerate(tags, start=1):
        lower = tag.lower()
        missing: List[str] = []
        if "width=" not in lower:
            missing.append("width")
        if "height=" not in lower:
            missing.append("height")
        if "alt=" not in lower:
            missing.append("alt")
        if "loading=" not in lower:
            missing.append("loading")
        if missing:
            issues.append({"index": idx, "missing": missing, "tag": tag[:120]})
    return {
        "total_images": len(tags),
        "ok": len(issues) == 0,
        "issue_count": len(issues),
        "issues": issues,
    }
