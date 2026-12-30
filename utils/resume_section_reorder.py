"""Resume section reordering helper for drag-and-drop editor persistence."""
from __future__ import annotations

from typing import List


def reorder_sections(sections: List[str], from_index: int, to_index: int) -> List[str]:
    if not sections:
        return []
    result = list(sections)
    if not (0 <= from_index < len(result)) or not (0 <= to_index < len(result)):
        raise IndexError("Section index out of range")
    item = result.pop(from_index)
    result.insert(to_index, item)
    return result
