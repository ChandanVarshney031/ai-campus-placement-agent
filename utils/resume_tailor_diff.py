"""JD-targeted resume tailoring diff and keyword coverage helpers.

Tracks which job-description keywords are already present versus missing and
records transparent change summaries for rewritten bullets.
"""

from __future__ import annotations

from typing import Dict, List, Set


def compute_keyword_diff(
    resume_text: str,
    jd_keywords: List[str],
) -> Dict[str, object]:
    """Compare resume text against JD keywords and compute coverage score."""
    resume_lower = resume_text.lower()
    cleaned_keywords = sorted({k.strip() for k in jd_keywords if k.strip()})
    matched = [k for k in cleaned_keywords if k.lower() in resume_lower]
    missing = [k for k in cleaned_keywords if k.lower() not in resume_lower]
    coverage = (len(matched) / len(cleaned_keywords) * 100.0) if cleaned_keywords else 100.0
    return {
        "matched_keywords": matched,
        "missing_keywords": missing,
        "coverage_pct": round(coverage, 2),
    }
