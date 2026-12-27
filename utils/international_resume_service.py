"""
International Resume Format Guide & Conversion Service (#2388)
==============================================================
Provides a curated regional guide comparing US Resume, UK CV, and EU Europass
formats against common Indian campus resume conventions, scans current resume text
for region-specific mistakes (photos, DOB, personal biodata, declarations,
length), generates actionable conversion tips, and persists checklist progress.
"""

from __future__ import annotations

import copy
import json
import os
import re
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, MutableMapping, Optional, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.resume_pii_service import AADHAAR_PATTERN, PAN_PATTERN
from utils.resume_section_parser import parse_resume_sections
from utils.utc_datetime import utc_now_iso
from db.connection import open_sqlite_connection

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FILE_PATH = PROJECT_ROOT / "data" / "international_resume_formats.json"
DEFAULT_TARGET_REGION = "us"

SAMPLE_INDIAN_RESUME = """ROHAN VERMA
[Passport Size Photo]
Date of Birth: 14/08/2004 | Gender: Male | Marital Status: Unmarried | Nationality: Indian
Father's Name: Suresh Verma | Aadhaar: 4123 5678 9012
Flat 302, Sai Residency, Kothrud, Pune - 411038
rohan.verma@example.edu | +91 9822011223 | github.com/rohanverma

CAREER OBJECTIVE
Seeking a challenging position in a growth-oriented organization where I can utilize my technical knowledge and skills effectively.

EDUCATION
B.E. Computer Engineering — Pune Institute of Technology (Passed out 2026) | CGPA: 8.65
12th HSC Board — 91.4% (2022)
10th SSC Board — 94.0% (2020)

SKILLS
Java, Python, Spring Boot, SQL, React, Docker, Git

PROJECTS
Smart Attendance Portal | Python, Flask, SQLite
- Built QR check-in dashboard used across 3 campus departments, cutting roll-call time by 60%.

INTERNSHIP
Software Intern | InfoWave Solutions (Jun 2025 - Aug 2025)
- Implemented REST endpoints and unit tests for internal HR tooling.

LANGUAGES KNOWN & PERSONAL DETAILS
Languages Known: English, Hindi, Marathi
Hobbies: Cricket, Reading, Travelling

DECLARATION
I hereby declare that all the information furnished above is true to the best of my knowledge and belief.
Place: Pune | Date: 12/12/2026 | Signature: Rohan Verma
"""

_DOB_RE = re.compile(
    r"\b(?:date\s+of\s+birth|d\.?\s*o\.?\s*b\.?|birth\s*date|born\s+on|age\s*:)\b",
    re.IGNORECASE,
)
_PHOTO_RE = re.compile(
    r"(?:\[\s*(?:passport[\s-]*(?:size)?\s*)?photo(?:graph)?\s*\]|passport[\s-]+size\s+photo|headshot\s+placeholder|photo\s*[:=]\s*|data:image/|!\[[^\]]*(?:photo|headshot|portrait|avatar)[^\]]*\])",
    re.IGNORECASE,
)
_BIODATA_RE = re.compile(
    r"\b(?:marital\s+status|unmarried|married|gender\s*:|sex\s*:|religion\s*:|caste\s*:|category\s*:\s*(?:gen|obc|sc|st)|languages\s+known)\b",
    re.IGNORECASE,
)
_FAMILY_OR_ID_RE = re.compile(
    r"(?:\b(?:father['’]?s?\s+name|mother['’]?s?\s+name|guardian['’]?s?\s+name|s/o\b|d/o\b|passport\s*(?:no|number|#))\b|"
    + PAN_PATTERN.pattern
    + r"|"
    + AADHAAR_PATTERN.pattern
    + r")",
    re.IGNORECASE,
)
_DECLARATION_RE = re.compile(
    r"(?:\bi\s+hereby\s+declare\b|\btrue\s+to\s+the\s+best\s+of\s+my\s+knowledge\b|^\s*declaration\s*$|\bplace\s*:[^\n]{0,40}\bdate\s*:|\bsignature\s*:)",
    re.IGNORECASE | re.MULTILINE,
)
_INDIAN_PHRASING_RE = re.compile(
    r"\b(?:passed\s+out|fresher|10th\s+(?:std|standard|class|board|cbse|icse|ssc)|12th\s+(?:std|standard|class|board|cbse|icse|hsc)|hsc\s+board|ssc\s+board)\b",
    re.IGNORECASE,
)
_OBJECTIVE_RE = re.compile(
    r"(?:^\s*(?:career\s+objective|objective)\s*$|\bseeking\s+a\s+challenging\s+(?:position|role)\b)",
    re.IGNORECASE | re.MULTILINE,
)


class InternationalResumeDataError(Exception):
    """Raised when curated international resume data or inputs are invalid."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_international_resume_data(
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Load and validate the curated US / UK / Europass format guide JSON."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.is_file():
        raise InternationalResumeDataError(
            f"International resume data file not found: {target}",
            status_code=500,
        )

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InternationalResumeDataError(
            f"Failed to parse international resume data file: {exc}",
            status_code=500,
        ) from exc

    last_reviewed = str(raw.get("last_reviewed") or "").strip()
    try:
        date.fromisoformat(last_reviewed)
    except ValueError as exc:
        raise InternationalResumeDataError(
            f"Invalid or missing last_reviewed ISO date: {last_reviewed!r}",
            status_code=500,
        ) from exc

    regions = raw.get("regions") or []
    if len(regions) < 3:
        raise InternationalResumeDataError(
            f"Guide must define at least 3 regions, found {len(regions)}.",
            status_code=500,
        )

    checklist = raw.get("conversion_checklist") or []
    if not checklist:
        raise InternationalResumeDataError(
            "conversion_checklist must not be empty.",
            status_code=500,
        )

    return copy.deepcopy(raw)


def normalize_target_region(
    raw_region: Optional[str],
    data: Optional[Dict[str, Any]] = None,
) -> str:
    """Normalizes region identifier to a supported region key ('us', 'uk', 'europass')."""
    dataset = data or load_international_resume_data()
    valid_ids = {str(r["id"]).lower() for r in dataset.get("regions") or []}
    candidate = str(raw_region or DEFAULT_TARGET_REGION).strip().lower()
    if candidate in valid_ids:
        return candidate
    if DEFAULT_TARGET_REGION in valid_ids:
        return DEFAULT_TARGET_REGION
    return next(iter(sorted(valid_ids)))


def _find_first_line_match(text: str, pattern: re.Pattern[str]) -> Optional[Tuple[int, str]]:
    """Returns 1-indexed `(line_no, snippet)` for the first regex hit in `text`."""
    match = pattern.search(text)
    if not match:
        return None
    line_no = text[: match.start()].count("\n") + 1
    lines = text.splitlines()
    snippet = lines[line_no - 1].strip() if 1 <= line_no <= len(lines) else match.group(0)
    return line_no, snippet[:140]


def scan_resume_for_abroad_warnings(
    resume_text: str,
    target_region: str = DEFAULT_TARGET_REGION,
    data: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Deterministically scans current resume text for Indian-format conventions
    that cause rejections or bias issues in US, UK, or Europass hiring.
    Returns an empty list when no resume text is available.
    """
    cleaned = (resume_text or "").strip()
    if not cleaned:
        return []

    dataset = data or load_international_resume_data()
    region = normalize_target_region(target_region, data=dataset)
    rules_by_id = {
        str(rule["id"]): rule for rule in (dataset.get("mistake_rules") or [])
    }

    pattern_checks: List[Tuple[str, re.Pattern[str]]] = [
        ("warn_dob", _DOB_RE),
        ("warn_photo", _PHOTO_RE),
        ("warn_personal_biodata", _BIODATA_RE),
        ("warn_family_or_gov_id", _FAMILY_OR_ID_RE),
        ("warn_declaration", _DECLARATION_RE),
        ("warn_indian_phrasing", _INDIAN_PHRASING_RE),
        ("warn_objective_paragraph", _OBJECTIVE_RE),
    ]

    warnings: List[Dict[str, Any]] = []
    for rule_id, pattern in pattern_checks:
        hit = _find_first_line_match(cleaned, pattern)
        if not hit:
            continue
        rule = rules_by_id.get(rule_id)
        if not rule:
            continue

        line_no, snippet = hit
        affected = list(rule.get("affected_regions") or [])
        severity = str(rule.get("severity") or "medium")
        explanation = str(rule.get("explanation") or "")

        # Photo guidance softens slightly for Europass while still flagging US/UK strongly
        if rule_id == "warn_photo" and region == "europass":
            severity = "low"
            explanation = (
                "Photos are forbidden on US/UK resumes and optional in Europe "
                "(only keep a clean headshot if applying to countries like Germany where it is expected)."
            )

        warnings.append(
            {
                "id": rule_id,
                "severity": severity,
                "title": rule.get("title", rule_id),
                "action": rule.get("action", ""),
                "explanation": explanation,
                "line_no": line_no,
                "snippet": snippet,
                "affected_regions": affected,
                "applies_to_target": region in affected or rule_id == "warn_photo",
            }
        )

    word_count = len(cleaned.split())
    max_words = 580 if region == "us" else 1050
    if word_count > max_words:
        len_rule = rules_by_id.get("warn_page_length", {})
        warnings.append(
            {
                "id": "warn_page_length",
                "severity": str(len_rule.get("severity") or "medium"),
                "title": len_rule.get("title", "Resume Length Exceeds Target Region Norm"),
                "action": (
                    f"Trim resume from {word_count} words down under ~{max_words} words "
                    f"for {region.upper()} format."
                ),
                "explanation": len_rule.get("explanation", ""),
                "line_no": None,
                "snippet": f"{word_count} words total",
                "affected_regions": ["us", "uk", "europass"],
                "applies_to_target": True,
            }
        )

    severity_rank = {"high": 0, "medium": 1, "low": 2}
    warnings.sort(key=lambda w: (severity_rank.get(w["severity"], 3), w["id"]))
    return warnings


def generate_conversion_tips(
    *,
    resume_text: str = "",
    target_region: str = DEFAULT_TARGET_REGION,
    warnings: Optional[List[Dict[str, Any]]] = None,
    data: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    """
    Generates a prioritized, deterministic list of format-conversion tips for
    converting the student's current resume into US, UK, or Europass style.
    """
    dataset = data or load_international_resume_data()
    region = normalize_target_region(target_region, data=dataset)
    region_obj = next(
        (r for r in dataset["regions"] if r["id"] == region),
        dataset["regions"][0],
    )

    tips: List[Dict[str, str]] = []
    seen_titles = set()

    def _add_tip(category: str, title: str, detail: str) -> None:
        if title in seen_titles:
            return
        seen_titles.add(title)
        tips.append({"category": category, "title": title, "detail": detail})

    active_warnings = (
        warnings
        if warnings is not None
        else scan_resume_for_abroad_warnings(resume_text, target_region=region, data=dataset)
    )

    if active_warnings:
        for w in active_warnings:
            _add_tip("Current Resume Fix", w["title"], w["action"])

    if (resume_text or "").strip():
        parsed = parse_resume_sections(resume_text)
        sections = parsed.get("sections") or {}

        if not sections.get("education"):
            _add_tip(
                "Section Order",
                f"Add explicit Education block for {region_obj['short_name']}",
                f"Place Education near the top for {region_obj['short_name']} hiring: {region_obj['grading_note']}",
            )
        if not sections.get("skills"):
            _add_tip(
                "Section Order",
                "Extract scannable Skills / Digital Skills section",
                "Group core languages, frameworks, and tools in a dedicated block instead of burying them inside paragraphs.",
            )
        if sections.get("summary") and region == "us":
            _add_tip(
                "Space Optimization",
                "Keep US Summary optional or strictly 1 line",
                "US new-grad resumes prioritize Education, Skills, Experience, and Projects inside 1 page; drop long summaries.",
            )
        if region == "europass" and "cefr" not in resume_text.lower():
            _add_tip(
                "Europass Languages",
                "Add CEFR levels (A1-C2) for spoken languages",
                "Europass applications expect standardized CEFR ratings (e.g., English: C1 Proficient, German: B1 Independent).",
            )

    for idx, diff in enumerate(region_obj.get("differences_from_india") or [], start=1):
        _add_tip(
            f"{region_obj['short_name']} Standard #{idx}",
            diff.split(" — ")[0].rstrip(".")[:75],
            diff,
        )

    return tips[:8]


def _ensure_checklist_table(cursor: sqlite3.Cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS international_resume_checklists (
            student_id TEXT PRIMARY KEY,
            target_region TEXT NOT NULL DEFAULT 'us',
            checked_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )
        """
    )


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def get_international_checklist_state(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    target_region: Optional[str] = None,
    data: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Loads persisted conversion checklist progress from SQLite (or session fallback)."""
    dataset = data or load_international_resume_data()
    valid_ids = {item["id"] for item in dataset["conversion_checklist"]}

    checked_raw: List[str] = []
    saved_region: Optional[str] = None

    if student_id:
        conn = _get_db_connection(db_path=db_path)
        try:
            cur = conn.cursor()
            _ensure_checklist_table(cur)
            row = cur.execute(
                "SELECT target_region, checked_json FROM international_resume_checklists WHERE student_id = ?",
                (str(student_id).strip(),),
            ).fetchone()
            if row:
                saved_region = row["target_region"]
                try:
                    parsed = json.loads(row["checked_json"] or "[]")
                    if isinstance(parsed, list):
                        checked_raw = parsed
                except Exception:
                    checked_raw = []
        finally:
            conn.close()
    elif session_store is not None:
        checked_raw = list(session_store.get("international_resume_checked") or [])
        saved_region = session_store.get("international_resume_region")

    effective_region = normalize_target_region(
        target_region or saved_region or DEFAULT_TARGET_REGION,
        data=dataset,
    )
    checked_set = {str(cid) for cid in checked_raw if str(cid) in valid_ids}

    checklist_items = [
        {
            **item,
            "checked": item["id"] in checked_set,
        }
        for item in dataset["conversion_checklist"]
    ]
    checked_count = sum(1 for item in checklist_items if item["checked"])
    total_count = len(checklist_items)

    return {
        "target_region": effective_region,
        "checklist": checklist_items,
        "checked_ids": sorted(checked_set),
        "checked_count": checked_count,
        "total_count": total_count,
        "completion_pct": round((checked_count / max(1, total_count)) * 100.0, 1),
    }


def save_international_checklist_progress(
    checked_ids: List[str],
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    target_region: Optional[str] = None,
    data: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persists ticked conversion checklist items and selected region across sessions."""
    dataset = data or load_international_resume_data()
    valid_ids = {item["id"] for item in dataset["conversion_checklist"]}
    cleaned_ids = sorted({str(cid).strip() for cid in checked_ids if str(cid).strip() in valid_ids})
    region = normalize_target_region(target_region, data=dataset)

    if student_id:
        conn = _get_db_connection(db_path=db_path)
        try:
            cur = conn.cursor()
            _ensure_checklist_table(cur)
            cur.execute(
                """
                INSERT INTO international_resume_checklists (student_id, target_region, checked_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    target_region = excluded.target_region,
                    checked_json = excluded.checked_json,
                    updated_at = excluded.updated_at
                """,
                (str(student_id).strip(), region, json.dumps(cleaned_ids), utc_now_iso()),
            )
            conn.commit()
        finally:
            conn.close()

    if session_store is not None:
        session_store["international_resume_checked"] = cleaned_ids
        session_store["international_resume_region"] = region

    return get_international_checklist_state(
        student_id=student_id,
        session_store=session_store,
        target_region=region,
        data=dataset,
        db_path=db_path,
    )
