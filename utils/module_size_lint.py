"""Size-budget linter for utils/ modules to prevent god-file growth.

Scans Python modules in a directory and reports files exceeding the configured
line-count budget.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List


def audit_module_sizes(directory: str | Path, max_lines: int = 800) -> Dict[str, object]:
    """Return modules exceeding max_lines along with their line counts."""
    root = Path(directory)
    oversized: List[Dict[str, object]] = []
    for py_file in sorted(root.glob("*.py")):
        try:
            line_count = len(py_file.read_text(encoding="utf-8", errors="ignore").splitlines())
        except OSError:
            continue
        if line_count > max_lines:
            oversized.append({"file": py_file.name, "lines": line_count})
    oversized.sort(key=lambda item: -int(item["lines"]))
    return {
        "max_lines": max_lines,
        "oversized_count": len(oversized),
        "oversized": oversized,
    }
