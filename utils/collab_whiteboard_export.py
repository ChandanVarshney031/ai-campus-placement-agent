"""Collaborative whiteboard serialization and JSON/SVG export helper."""
from __future__ import annotations

import json
from typing import Dict, List


def export_whiteboard_json(board_id: str, elements: List[Dict[str, object]]) -> str:
    return json.dumps({"board_id": board_id, "element_count": len(elements), "elements": elements}, indent=2)
