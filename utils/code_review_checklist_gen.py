"""Code-review checklist generator tailored by programming language."""
from __future__ import annotations

from typing import Dict, List


BASE_ITEMS = [
    "Functions are small, focused, and clearly named.",
    "Edge cases and error paths are handled explicitly.",
    "No secrets or credentials are hardcoded.",
]

LANG_EXTRA: Dict[str, List[str]] = {
    "python": ["Type hints and docstrings match function behavior.", "No bare except clauses."],
    "javascript": ["Avoid mutating shared state unexpectedly.", "Handle Promise rejections cleanly."],
}


def generate_review_checklist(language: str = "python") -> Dict[str, object]:
    lang = language.strip().lower()
    items = list(BASE_ITEMS) + list(LANG_EXTRA.get(lang, ()))
    return {"language": lang, "items": items}
