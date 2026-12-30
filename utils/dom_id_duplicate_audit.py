"""Detect duplicate DOM id attributes across HTML templates."""
from __future__ import annotations

from collections import Counter
import re
from typing import Dict, List


ID_RE = re.compile(r'\bid=["\']([^"\']+)["\']', re.I)


def find_duplicate_dom_ids(html: str) -> Dict[str, int]:
    counts = Counter(m.group(1) for m in ID_RE.finditer(html))
    return {dom_id: count for dom_id, count in counts.items() if count > 1}
