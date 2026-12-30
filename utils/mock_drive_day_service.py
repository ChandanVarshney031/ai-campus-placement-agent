"""
Mock Drive Day Full-Event Simulator Service.
============================================
Orchestrates sequential placement drive stages (Aptitude -> Coding -> GD -> Interview),
computes per-section and overall drive scores, supports optional energy/fatigue modeling,
generates a completion certificate, and links to real-drive outcome journaling.
"""

from datetime import datetime, timezone
import uuid
from typing import Any, Dict, List, Optional

DRIVE_STAGES = (
    ("aptitude", "Round 1: Online Aptitude & Reasoning", 0.25, 1.00),
    ("coding", "Round 2: Technical Coding Assessment", 0.30, 0.97),
    ("gd", "Round 3: Group Discussion", 0.20, 0.94),
    ("interview", "Round 4: Technical & HR Interview", 0.25, 0.91),
)


def evaluate_mock_drive_day(
    student_id: str,
    section_scores: Dict[str, Any],
    company_name: str = "Target Campus Recruiter",
    fatigue_enabled: bool = False,
) -> Dict[str, Any]:
    """
    Evaluates a full Mock Drive Day simulation across all 4 rounds.
    """
    sections_result: List[Dict[str, Any]] = []
    weighted_total = 0.0

    for key, label, weight, fatigue_factor in DRIVE_STAGES:
        raw = max(0.0, min(100.0, float(section_scores.get(key) or 0)))
        effective_factor = fatigue_factor if fatigue_enabled else 1.0
        adjusted = round(raw * effective_factor, 1)
        weighted_total += adjusted * weight
        sections_result.append({
            "key": key,
            "label": label,
            "raw_score": round(raw, 1),
            "fatigue_factor": effective_factor,
            "adjusted_score": adjusted,
            "weight": weight,
        })

    overall_score = round(weighted_total, 1)
    passed = overall_score >= 65.0
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    return {
        "student_id": (student_id or "default_student").strip(),
        "company_name": (company_name or "Target Campus Recruiter").strip(),
        "fatigue_enabled": bool(fatigue_enabled),
        "sections": sections_result,
        "overall_drive_score": overall_score,
        "passed_drive": passed,
        "certificate": {
            "certificate_id": f"MDD-{uuid.uuid4().hex[:10].upper()}",
            "issued_date": now_iso,
            "status": "Completed — Offer-Ready" if passed else "Completed — Practice Recommended",
        },
        "journal_compare_url": "/notes?category=Company%20Preparation",
    }
