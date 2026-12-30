"""Natural-language query-understanding layer extracting intent and filters."""
from __future__ import annotations

import re
from typing import Dict, List


INTENT_PATTERNS = (
    ("salary", re.compile(r"\b(ctc|salary|package|lpa|stipend)\b", re.I)),
    ("interview", re.compile(r"\b(interview|mock|hr|gd|question)\b", re.I)),
    ("resume", re.compile(r"\b(resume|cv|ats)\b", re.I)),
    ("drive", re.compile(r"\b(drive|campus|eligibility|shortlist)\b", re.I)),
)


def parse_nl_query(query: str) -> Dict[str, object]:
    cleaned = query.strip()
    intents: List[str] = [name for name, pat in INTENT_PATTERNS if pat.search(cleaned)]
    tokens = [t for t in re.findall(r"[a-z0-9]+", cleaned.lower()) if len(t) > 2]
    return {
        "raw_query": cleaned,
        "intents": intents or ["general"],
        "keywords": tokens,
    }
