"""Containerization practice Dockerfile linter and checklist helper."""
from __future__ import annotations

from typing import Dict, List


def lint_dockerfile(content: str) -> Dict[str, object]:
    lowered = content.lower()
    warnings: List[str] = []
    if "from " not in lowered:
        warnings.append("missing_from_instruction")
    if ":latest" in lowered:
        warnings.append("avoid_latest_tag")
    if "user " not in lowered:
        warnings.append("runs_as_root_user")
    return {"valid": len(warnings) == 0, "warnings": warnings}
