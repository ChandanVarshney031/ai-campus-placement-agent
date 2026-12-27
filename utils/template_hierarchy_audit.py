"""Template inheritance hierarchy auditor for Jinja templates.

Checks that HTML templates extend an approved base layout to prevent
duplicated navbars, footers, and divergent theme markup.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Dict, List


EXTENDS_RE = re.compile(r'\{%\s*extends\s+["\']([^"\']+)["\']\s*%\}')
APPROVED_BASES = {"base.html", "base_app.html"}


def audit_template_inheritance(templates_dir: str | Path) -> Dict[str, object]:
    """Scan top-level HTML templates and report those not extending an approved base."""
    root = Path(templates_dir)
    if not root.exists():
        return {"ok": False, "checked": 0, "violations": []}

    violations: List[Dict[str, str]] = []
    checked = 0
    for html_file in sorted(root.glob("*.html")):
        if html_file.name in APPROVED_BASES or html_file.name.startswith("_"):
            continue
        checked += 1
        try:
            content = html_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        match = EXTENDS_RE.search(content)
        if not match:
            violations.append({"file": html_file.name, "reason": "no_extends_tag"})
        elif match.group(1) not in APPROVED_BASES:
            violations.append({"file": html_file.name, "reason": f"non_canonical_base:{match.group(1)}"})
    return {"ok": len(violations) == 0, "checked": checked, "violations": violations}
