"""Job-description parser preview extracting skills, experience, and salary hints."""
from __future__ import annotations

import re
from typing import Dict, List


KNOWN_SKILLS = ("python", "java", "javascript", "typescript", "sql", "react", "flask", "django", "docker", "aws", "git")
EXP_RE = re.compile(r"\b(\d+)\s*(?:\+|to\s*\d+)?\s*years?\b", re.I)
SALARY_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:-|to)?\s*(\d+(?:\.\d+)?)?\s*(LPA|lpa|lakhs?|USD)\b")


def parse_jd_preview(text: str) -> Dict[str, object]:
    lowered = text.lower()
    skills: List[str] = [s for s in KNOWN_SKILLS if re.search(rf"\b{re.escape(s)}\b", lowered)]
    exp_match = EXP_RE.search(text)
    sal_match = SALARY_RE.search(text)
    return {
        "skills": skills,
        "experience_hint": exp_match.group(0) if exp_match else None,
        "salary_hint": sal_match.group(0) if sal_match else None,
    }
