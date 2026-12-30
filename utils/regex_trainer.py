"""
Regex Practice Trainer with Visual Explanations.

Provides:
- Regex exercise bank with test strings and expected matches
- Live match & capture-group evaluation
- Hint & explanation system
- Common-pattern cookbook and Python/JS variant notes
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

REGEX_EXERCISES: List[Dict[str, Any]] = [
    {
        "id": "rx-dates",
        "title": "Extract ISO Dates (YYYY-MM-DD)",
        "sample_text": "Drive 1 on 2026-12-29 and Drive 2 on 2027-01-15 (ignore 29/12/2026).",
        "expected_matches": ["2026-12-29", "2027-01-15"],
        "hint": "Use \\d{4}-\\d{2}-\\d{2} with word boundaries \\b.",
        "explanation": "\\d{4} matches 4 digits, followed by hyphen, 2 digits, hyphen, and 2 digits.",
        "variant_notes": "Python: r'\\b\\d{4}-\\d{2}-\\d{2}\\b' | JS: /\\b\\d{4}-\\d{2}-\\d{2}\\b/g",
    },
    {
        "id": "rx-emails",
        "title": "Extract University Emails",
        "sample_text": "Contact ada@uni.edu or bob.smith@college.ac.in; ignore invalid@.",
        "expected_matches": ["ada@uni.edu", "bob.smith@college.ac.in"],
        "hint": "Match local-part characters [\\w.+-]+ followed by @ and domain [\\w-]+\\.[\\w.]+.",
        "explanation": "Character classes [\\w.+-]+ match standard email usernames; \\. escapes the literal dot.",
        "variant_notes": "Python: re.findall(...) | JS: str.match(/.../g)",
    },
]

REGEX_COOKBOOK: List[Dict[str, str]] = [
    {"name": "ISO Date", "pattern": r"\b\d{4}-\d{2}-\d{2}\b", "note": "Matches YYYY-MM-DD"},
    {"name": "IPv4 Address", "pattern": r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "note": "Basic 4-octet IPv4"},
    {"name": "URL Slug", "pattern": r"^[a-z0-9]+(?:-[a-z0-9]+)*$", "note": "Lowercase kebab-case"},
]


def evaluate_regex_pattern(exercise_id: str, pattern: str) -> Dict[str, Any]:
    ex = next((e for e in REGEX_EXERCISES if e["id"] == exercise_id), None)
    if not ex:
        return {"valid": False, "error": "Exercise not found."}
    if not pattern:
        return {"valid": False, "error": "Regex pattern is required."}

    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        return {"valid": False, "error": f"Invalid regex: {exc}"}

    matches = [m.group(0) for m in compiled.finditer(ex["sample_text"])]
    is_correct = matches == ex["expected_matches"]
    return {
        "valid": True,
        "is_correct": is_correct,
        "matches": matches,
        "expected_matches": ex["expected_matches"],
        "explanation": ex["explanation"],
        "variant_notes": ex["variant_notes"],
    }
