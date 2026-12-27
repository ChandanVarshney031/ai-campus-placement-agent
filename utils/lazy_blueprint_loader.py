"""Deferred blueprint import helper to reduce cold-start overhead (#2779)."""

from __future__ import annotations

import importlib
import logging
from typing import Any

logger = logging.getLogger("perf.startup")


def load_blueprint(module_path: str, attr_name: str) -> Any:
    """Imports and returns a Flask Blueprint object lazily by dotted module path."""
    logger.debug("Lazy-loading blueprint %s.%s", module_path, attr_name)
    module = importlib.import_module(module_path)
    return getattr(module, attr_name)
