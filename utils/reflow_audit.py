"""Check fixed-width CSS declarations that can break 320px/400% zoom reflow."""
from __future__ import annotations

import re
from typing import List


WIDE_PX_RE = re.compile(r"(?:min-width|width)\s*:\s*(\d+)px", re.I)


def find_reflow_risks(css: str, max_px: int = 320) -> List[int]:
    return [int(m.group(1)) for m in WIDE_PX_RE.finditer(css) if int(m.group(1)) > max_px]
