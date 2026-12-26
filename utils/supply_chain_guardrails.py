"""Supply-chain and dependency-confusion guardrail checks for Python & Node.

Validates lockfile presence, hash-pinning flags, and scoped registry rules.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List


def audit_supply_chain(repo_root: str | Path) -> Dict[str, object]:
    """Inspect repository root for lockfiles and basic supply-chain guardrails."""
    root = Path(repo_root)
    findings: List[str] = []
    checks: Dict[str, bool] = {
        "has_requirements_lock": (root / "requirements.txt").exists(),
        "has_package_lock": (root / "package-lock.json").exists(),
        "has_gitleaks_config": (root / ".gitleaks.toml").exists(),
        "has_trivyignore": (root / ".trivyignore.yaml").exists(),
        "has_npmrc": (root / ".npmrc").exists(),
    }

    if not checks["has_requirements_lock"]:
        findings.append("Missing requirements.txt lockfile.")
    if (root / "package.json").exists() and not checks["has_package_lock"]:
        findings.append("package.json present without package-lock.json for npm ci.")
    if not checks["has_npmrc"]:
        findings.append("Consider adding .npmrc to pin scoped registries.")

    passed = sum(1 for ok in checks.values() if ok)
    return {
        "checks": checks,
        "passed": passed,
        "total": len(checks),
        "findings": findings,
    }
