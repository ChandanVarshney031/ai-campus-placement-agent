"""OpenAPI 3.0 spec builder and lightweight route contract validator."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class ApiRouteSpec:
    path: str
    method: str
    summary: str
    tags: List[str] = field(default_factory=list)
    response_codes: List[int] = field(default_factory=lambda: [200])


def build_openapi_document(
    routes: Iterable[ApiRouteSpec],
    title: str = "AI Campus Placement Agent API",
    version: str = "1.0.0",
) -> Dict[str, object]:
    paths: Dict[str, Dict[str, object]] = {}
    for route in routes:
        method = route.method.lower()
        responses = {str(code): {"description": f"HTTP {code}"} for code in route.response_codes}
        paths.setdefault(route.path, {})[method] = {
            "summary": route.summary,
            "tags": list(route.tags),
            "responses": responses,
        }
    return {
        "openapi": "3.0.3",
        "info": {"title": title, "version": version},
        "paths": paths,
    }


def missing_contract_routes(spec: Dict[str, object], required_paths: Iterable[str]) -> List[str]:
    paths = spec.get("paths") or {}
    if not isinstance(paths, dict):
        return list(required_paths)
    return sorted(p for p in required_paths if p not in paths)
