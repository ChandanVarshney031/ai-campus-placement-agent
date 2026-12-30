"""Security-vulnerability hunt detector for common code anti-patterns."""
from __future__ import annotations

import re
from typing import Dict, List


PATTERNS = (
    ("sql_injection_risk", re.compile(r"execute\(\s*f['\"]", re.I)),
    ("hardcoded_secret_risk", re.compile(r"(api_key|password|secret)\s*=\s*['\"][^'\"]+['\"]", re.I)),
    ("eval_usage", re.compile(r"\beval\(", re.I)),
)


def scan_snippet(code: str) -> Dict[str, object]:
    findings: List[str] = [name for name, pat in PATTERNS if pat.search(code)]
    return {"clean": len(findings) == 0, "findings": findings}
