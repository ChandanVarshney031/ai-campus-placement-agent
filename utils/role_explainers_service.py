"""
Day-in-the-Life Role Explainers Service (#2431)
==============================================
Loads and validates structured role explainers from `data/role_explainers.json`
(at least 8 roles with uniform structure, last-reviewed date, typical tasks,
tools, skills, growth path, misconceptions, and roadmap + skill gap links)
and provides search and category filtering.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FILE_PATH = PROJECT_ROOT / "data" / "role_explainers.json"
REQUIRED_ROLE_FIELDS: Tuple[str, ...] = (
    "id",
    "title",
    "category",
    "one_liner",
    "typical_tasks",
    "tools",
    "skills",
    "growth_path",
    "misconceptions",
    "roadmap_url",
    "skill_gap_role_id",
    "skill_gap_url",
)


class RoleExplainersError(Exception):
    """Raised when role explainer data validation or lookup fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_role_explainers(
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Loads and validates `data/role_explainers.json`."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.is_file():
        raise RoleExplainersError(f"Role explainers data file not found: {target}", status_code=500)

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RoleExplainersError(f"Failed to parse role explainers data: {exc}", status_code=500) from exc

    last_reviewed = str(raw.get("last_reviewed") or "").strip()
    try:
        date.fromisoformat(last_reviewed)
    except ValueError as exc:
        raise RoleExplainersError(f"Invalid last_reviewed date: {last_reviewed!r}", status_code=500) from exc

    roles = raw.get("roles") or []
    if len(roles) < 8:
        raise RoleExplainersError(
            f"At least 8 role explainers are required (found {len(roles)}).",
            status_code=500,
        )

    seen_ids: set[str] = set()
    for idx, role in enumerate(roles):
        if not isinstance(role, dict):
            raise RoleExplainersError(f"Role entry #{idx} must be an object.", status_code=500)
        for field in REQUIRED_ROLE_FIELDS:
            val = role.get(field)
            if not val:
                raise RoleExplainersError(
                    f"Role '{role.get('id') or idx}' is missing required field '{field}'.",
                    status_code=500,
                )
        rid = str(role["id"]).strip()
        if rid in seen_ids:
            raise RoleExplainersError(f"Duplicate role id '{rid}'.", status_code=500)
        seen_ids.add(rid)

        for myth_item in role["misconceptions"]:
            if not isinstance(myth_item, dict) or not myth_item.get("myth") or not myth_item.get("reality"):
                raise RoleExplainersError(
                    f"Role '{rid}' has malformed misconception entry.",
                    status_code=500,
                )

    return copy.deepcopy(raw)


def list_categories(roles_data: Optional[Dict[str, Any]] = None) -> List[str]:
    data = roles_data if roles_data is not None else load_role_explainers()
    seen: set[str] = set()
    categories: List[str] = []
    for role in data.get("roles", []):
        cat = str(role.get("category") or "").strip()
        if cat and cat not in seen:
            seen.add(cat)
            categories.append(cat)
    return categories


def filter_role_explainers(
    *,
    query: str = "",
    category: str = "all",
    roles_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Filters role explainers by case-insensitive search query and category."""
    data = copy.deepcopy(roles_data) if roles_data is not None else load_role_explainers()
    q_clean = " ".join(str(query or "").strip().lower().split())
    cat_clean = str(category or "all").strip().lower()

    matched: List[Dict[str, Any]] = []
    for role in data.get("roles", []):
        role_cat = str(role.get("category") or "").strip().lower()
        if cat_clean and cat_clean != "all" and role_cat != cat_clean:
            continue

        if q_clean:
            searchable_parts = [
                str(role.get("title") or ""),
                str(role.get("category") or ""),
                str(role.get("one_liner") or ""),
                " ".join(str(x) for x in role.get("typical_tasks", [])),
                " ".join(str(x) for x in role.get("tools", [])),
                " ".join(str(x) for x in role.get("skills", [])),
                " ".join(str(x) for x in role.get("growth_path", [])),
            ]
            haystack = " ".join(searchable_parts).lower()
            if q_clean not in haystack:
                continue

        matched.append(role)

    return {
        "title": data.get("title"),
        "subtitle": data.get("subtitle"),
        "last_reviewed": data.get("last_reviewed"),
        "categories": list_categories(data),
        "roles": matched,
        "total_count": len(data.get("roles", [])),
        "filtered_count": len(matched),
        "query": query.strip(),
        "category": category.strip() or "all",
    }


def get_role_explainer(
    role_id: str,
    roles_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    data = roles_data if roles_data is not None else load_role_explainers()
    target = str(role_id or "").strip().lower()
    for role in data.get("roles", []):
        if str(role.get("id") or "").strip().lower() == target:
            return copy.deepcopy(role)
    raise RoleExplainersError(f"Role explainer '{role_id}' not found.", status_code=404)
