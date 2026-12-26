"""Plugin manifest validation and sandboxed capability loader.

Allows community contributors to add practice engines and data providers via
`plugins/<name>/manifest.json` with explicit capability declarations.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Dict, List, Set, Tuple


ALLOWED_CAPABILITIES: Set[str] = {
    "read_data",
    "provide_questions",
    "provide_company_data",
    "score_practice",
}

REQUIRED_FIELDS = ("name", "version", "entry_point", "capabilities")


@dataclass(frozen=True)
class PluginManifest:
    name: str
    version: str
    entry_point: str
    capabilities: Tuple[str, ...]
    description: str = ""


def validate_manifest(data: Dict[str, object]) -> List[str]:
    """Validate a parsed plugin manifest dict and return a list of error messages."""
    errors: List[str] = []
    for field_name in REQUIRED_FIELDS:
        if field_name not in data or not data[field_name]:
            errors.append(f"Missing required field: {field_name}")

    caps = data.get("capabilities", [])
    if not isinstance(caps, list):
        errors.append("Field 'capabilities' must be a list of strings.")
    else:
        for cap in caps:
            if cap not in ALLOWED_CAPABILITIES:
                errors.append(f"Disallowed capability: {cap}")
    return errors


def discover_plugins(plugins_dir: str | Path) -> List[PluginManifest]:
    """Discover and validate plugin manifests under the given plugins directory."""
    root = Path(plugins_dir)
    if not root.exists():
        return []
    manifests: List[PluginManifest] = []
    for manifest_path in sorted(root.glob("*/manifest.json")):
        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(raw, dict) or validate_manifest(raw):
            continue
        manifests.append(
            PluginManifest(
                name=str(raw["name"]),
                version=str(raw["version"]),
                entry_point=str(raw["entry_point"]),
                capabilities=tuple(str(c) for c in raw["capabilities"]),
                description=str(raw.get("description", "")),
            )
        )
    return manifests
