"""Definition-of-done checklist helper for pull request verification.

Maps changed file categories (templates, locales, data, blueprints) to the
recommended cross-cutting checks.
"""

from __future__ import annotations

from typing import Dict, List


def required_checks_for_files(changed_files: List[str]) -> List[Dict[str, str]]:
    """Return recommended definition-of-done checks for a list of changed paths."""
    checks: List[Dict[str, str]] = []
    if any(p.startswith("templates/") for p in changed_files):
        checks.append({"area": "templates", "check": "Verify accessibility/lang attrs and mobile layout."})
    if any(p.startswith("locales/") for p in changed_files):
        checks.append({"area": "locales", "check": "Verify JSON validity and key parity across locales/*.json."})
    if any(p.startswith("data/") for p in changed_files):
        checks.append({"area": "data", "check": "Verify JSON schema matches existing entries."})
    if any(p.startswith("blueprints/") for p in changed_files):
        checks.append({"area": "blueprints", "check": "Verify route registration and auth/CSRF decorators."})
    return checks
