"""Lightweight dependency-injection container for practice exercises."""
from __future__ import annotations

from typing import Any, Callable, Dict


class DIContainer:
    def __init__(self) -> None:
        self._factories: Dict[str, Callable[[], Any]] = {}
        self._singletons: Dict[str, Any] = {}

    def register(self, name: str, factory: Callable[[], Any], singleton: bool = False) -> None:
        self._factories[name] = factory
        if singleton:
            self._singletons[name] = None

    def resolve(self, name: str) -> Any:
        if name not in self._factories:
            raise KeyError(f"Dependency not registered: {name}")
        if name in self._singletons:
            if self._singletons[name] is None:
                self._singletons[name] = self._factories[name]()
            return self._singletons[name]
        return self._factories[name]()
