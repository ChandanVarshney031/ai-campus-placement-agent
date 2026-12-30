"""GraphQL federation gateway schema-composition registry for multi-tenant deployments."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class SubgraphService:
    name: str
    url: str
    types: List[str] = field(default_factory=list)


class FederationGatewayRegistry:
    def __init__(self) -> None:
        self._subgraphs: Dict[str, SubgraphService] = {}

    def register(self, service: SubgraphService) -> None:
        self._subgraphs[service.name] = service

    def resolve_type_owner(self, type_name: str) -> str | None:
        for svc in self._subgraphs.values():
            if type_name in svc.types:
                return svc.url
        return None

    def composed_manifest(self) -> Dict[str, object]:
        return {
            "subgraphs": [
                {"name": s.name, "url": s.url, "types": list(s.types)}
                for s in self._subgraphs.values()
            ]
        }
