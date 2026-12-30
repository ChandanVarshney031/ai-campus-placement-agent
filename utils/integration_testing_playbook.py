"""Integration-testing playbook mock service response registry."""
from __future__ import annotations

from typing import Dict


class MockServiceRegistry:
    def __init__(self) -> None:
        self._responses: Dict[str, Dict[str, object]] = {}

    def register(self, service: str, status_code: int = 200, body: Dict[str, object] | None = None) -> None:
        self._responses[service] = {"status_code": status_code, "body": dict(body or {})}

    def call(self, service: str) -> Dict[str, object]:
        if service not in self._responses:
            return {"status_code": 503, "body": {"error": f"mock_not_configured:{service}"}}
        return dict(self._responses[service])
