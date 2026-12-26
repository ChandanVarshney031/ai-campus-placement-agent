"""
30-60 Second Introduction Video Script & Rehearsal Service (#2428)
=================================================================
Generates an editable 30-to-60-second video introduction outline grounded in a
student's saved resume data (name, background, strength, goal), supplies a
delivery checklist (framing, lighting, audio), and keeps all camera/audio
recordings strictly inside the user's browser (zero server upload endpoints).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

MIN_DURATION_SECONDS = 30
MAX_DURATION_SECONDS = 60
DEFAULT_DURATION_SECONDS = 45
ALLOWED_DURATIONS: Tuple[int, ...] = (30, 45, 60)

DELIVERY_CHECKLIST: List[Dict[str, str]] = [
    {
        "id": "chk_framing_eye",
        "category": "Framing",
        "label": "Position webcam at eye level with head and shoulders centered",
        "tip": "Prop your laptop on books if needed and leave a small margin above your head.",
    },
    {
        "id": "chk_framing_bg",
        "category": "Framing",
        "label": "Use a tidy, neutral background free of moving distractions",
        "tip": "Sit close enough that distractions stay out of frame and look directly at the lens when speaking key points.",
    },
    {
        "id": "chk_lighting_front",
        "category": "Lighting",
        "label": "Place your main light source (window or desk lamp) in front of your face",
        "tip": "Avoid sitting with a bright window directly behind you, which turns your face into a silhouette.",
    },
    {
        "id": "chk_audio_quiet",
        "category": "Audio",
        "label": "Test microphone clarity in a quiet room with notifications silenced",
        "tip": "Use wired earphones or a close desk mic and pause 1 second before starting and after finishing.",
    },
    {
        "id": "chk_audio_pace",
        "category": "Audio",
        "label": "Speak at a steady conversational pace (~130-150 WPM) without rushing",
        "tip": "Breathe between each of the four sections (Name -> Background -> Strength -> Goal).",
    },
]


class IntroVideoError(Exception):
    """Raised when intro video duration or script input fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _clean_text(value: Any, max_len: int = 400) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").strip())
    return cleaned[:max_len]


def normalize_duration_seconds(raw_duration: Any) -> int:
    try:
        seconds = int(raw_duration if raw_duration is not None else DEFAULT_DURATION_SECONDS)
    except (TypeError, ValueError) as exc:
        raise IntroVideoError(
            f"Duration must be an integer between {MIN_DURATION_SECONDS} and {MAX_DURATION_SECONDS} seconds.",
            status_code=400,
        ) from exc

    if seconds < MIN_DURATION_SECONDS or seconds > MAX_DURATION_SECONDS:
        raise IntroVideoError(
            f"Duration must be between {MIN_DURATION_SECONDS} and {MAX_DURATION_SECONDS} seconds.",
            status_code=400,
        )
    return seconds


def load_saved_resume_context(
    student_id: Optional[str],
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Loads saved profile and latest analysis resume context for `student_id`
    without mutating database state.
    """
    context: Dict[str, Any] = {
        "has_saved_resume": False,
        "full_name": "",
        "department": "",
        "grad_year": None,
        "target_role": "",
        "target_company": "",
        "skills": [],
        "resume_text": "",
    }
    clean_sid = _clean_text(student_id, 120)
    if not clean_sid:
        return context

    target_db = db_path or Config.DATABASE_PATH
    if not target_db or not os.path.exists(target_db):
        return context

    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    try:
        has_profiles = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='student_profiles'"
        ).fetchone()
        if has_profiles:
            prof = conn.execute(
                "SELECT * FROM student_profiles WHERE student_id = ?",
                (clean_sid,),
            ).fetchone()
            if prof:
                p = dict(prof)
                context["full_name"] = _clean_text(p.get("full_name"), 100)
                context["department"] = _clean_text(p.get("department"), 100)
                context["grad_year"] = p.get("grad_year")
                context["target_role"] = _clean_text(p.get("target_role"), 100)
                context["target_company"] = _clean_text(p.get("target_company"), 100)
                if p.get("skills_json"):
                    try:
                        parsed_skills = json.loads(p["skills_json"])
                        if isinstance(parsed_skills, list):
                            context["skills"] = [_clean_text(s, 40) for s in parsed_skills if _clean_text(s, 40)]
                    except json.JSONDecodeError:
                        pass
                if any([context["full_name"], context["department"], context["skills"]]):
                    context["has_saved_resume"] = True

        has_analyses = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='analyses'"
        ).fetchone()
        if has_analyses:
            row = conn.execute(
                """
                SELECT company_name, target_role, results_json
                FROM analyses
                WHERE student_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (clean_sid,),
            ).fetchone()
            if row:
                if not context["target_company"]:
                    context["target_company"] = _clean_text(row["company_name"], 100)
                if not context["target_role"]:
                    context["target_role"] = _clean_text(row["target_role"], 100)
                raw_json = row["results_json"]
                if isinstance(raw_json, str) and raw_json.strip():
                    try:
                        res = json.loads(raw_json)
                    except json.JSONDecodeError:
                        res = {}
                elif isinstance(raw_json, dict):
                    res = raw_json
                else:
                    res = {}

                if isinstance(res, dict):
                    extracted = str(res.get("extracted_resume_text") or res.get("resume_text") or "").strip()
                    if extracted:
                        context["resume_text"] = extracted
                        context["has_saved_resume"] = True
                    ra = res.get("resume_analysis")
                    if isinstance(ra, dict):
                        matched = ra.get("matching_skills") or ra.get("skills")
                        if isinstance(matched, list) and not context["skills"]:
                            context["skills"] = [_clean_text(s, 40) for s in matched if _clean_text(s, 40)][:6]
    finally:
        conn.close()

    return context


def _extract_details_from_resume_text(resume_text: str) -> Dict[str, Any]:
    lines = [line.strip() for line in (resume_text or "").splitlines() if line.strip()]
    guessed_name = ""
    if lines:
        first = lines[0]
        if (
            len(first.split()) in (2, 3, 4)
            and "@" not in first
            and not any(ch.isdigit() for ch in first)
            and len(first) <= 60
        ):
            guessed_name = first

    joined = " ".join(lines)
    degree_match = re.search(
        r"\b(B\.?Tech|B\.?E\.?|M\.?Tech|MCA|B\.?Sc|M\.?Sc|Bachelor[^,|\n]{0,40}|Master[^,|\n]{0,40})",
        joined,
        re.IGNORECASE,
    )
    degree_snippet = degree_match.group(0).strip() if degree_match else ""

    skills_match = re.search(
        r"(?:Technical\s+Skills|Core\s+Skills|Skills)\s*[:\-]?\s*\n?\s*([^\n]{3,140})",
        resume_text or "",
        re.IGNORECASE,
    )
    skills: List[str] = []
    if skills_match:
        skills = [
            _clean_text(part, 35)
            for part in re.split(r"[,|]", skills_match.group(1))
            if _clean_text(part, 35)
        ][:5]

    highlight = ""
    for line in lines:
        low = line.lower()
        if any(tok in low for tok in ("built ", "developed ", "designed ", "implemented ", "intern", "created ")):
            highlight = re.sub(r"^[\-\*\u2022•]+\s*", "", line).strip()
            break

    return {
        "name": guessed_name,
        "degree": degree_snippet,
        "skills": skills,
        "highlight": highlight[:180],
    }


def generate_intro_video_outline(
    *,
    student_id: Optional[str] = None,
    resume_text: str = "",
    duration_seconds: Any = DEFAULT_DURATION_SECONDS,
    target_role: str = "",
    target_company: str = "",
    full_name: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generates an editable 30-to-60-second introduction video script outline
    with sections for `name`, `background`, `strength`, and `goal`.
    """
    duration = normalize_duration_seconds(duration_seconds)
    saved = load_saved_resume_context(student_id, db_path=db_path)

    effective_resume = (resume_text or "").strip() or saved["resume_text"]
    parsed = _extract_details_from_resume_text(effective_resume)

    name_val = _clean_text(full_name or saved["full_name"] or parsed["name"], 80)
    role_val = _clean_text(target_role or saved["target_role"], 90) or "Software Engineer"
    company_val = _clean_text(target_company or saved["target_company"], 90)

    degree_val = _clean_text(saved["department"] or parsed["degree"], 90)
    if saved.get("grad_year") and degree_val and str(saved["grad_year"]) not in degree_val:
        degree_val = f"{degree_val} (Class of {saved['grad_year']})"

    skills_list = list(saved["skills"] or parsed["skills"])[:4]
    skills_str = ", ".join(skills_list)

    if name_val:
        sec_name = f"Hi, I'm {name_val}."
    else:
        sec_name = "Hi, I'm [Your Name], nice to meet you."

    if degree_val and parsed["highlight"]:
        sec_background = (
            f"I'm studying {degree_val}, where I recently {parsed['highlight'].rstrip('.').lower()}."
            if not parsed["highlight"].lower().startswith(("built", "developed", "designed", "implemented", "created"))
            else f"I'm studying {degree_val}, where I {parsed['highlight'][0].lower()}{parsed['highlight'][1:].rstrip('.')}."
        )
    elif degree_val:
        sec_background = f"I'm a {degree_val} student focused on turning coursework into practical projects."
    elif parsed["highlight"]:
        sec_background = f"Recently, I {parsed['highlight'][0].lower()}{parsed['highlight'][1:].rstrip('.')}."
    else:
        sec_background = (
            "I'm an undergraduate engineering student who enjoys building end-to-end projects and solving practical problems."
        )

    if skills_str and duration >= 45:
        sec_strength = (
            f"My core strengths are {skills_str} — I enjoy breaking ambiguous problems into clean, testable code and collaborating cleanly with teammates."
        )
    elif skills_str:
        sec_strength = f"My main technical strengths are {skills_str}, paired with fast debugging and structured communication."
    else:
        sec_strength = (
            "My biggest strength is learning new tools quickly, writing clean modular code, and communicating tradeoffs clearly."
        )

    if company_val:
        sec_goal = (
            f"I'm excited to bring that energy to {company_val} as a {role_val} and contribute quickly to your team."
        )
    else:
        sec_goal = (
            f"I'm now looking to start my career in a {role_val} role where I can ship reliable features and grow alongside experienced mentors."
        )

    sections = {
        "name": sec_name,
        "background": sec_background,
        "strength": sec_strength,
        "goal": sec_goal,
    }
    full_script = " ".join(sections[k] for k in ("name", "background", "strength", "goal"))
    words = re.findall(r"\b\w+(?:[-']\w+)?\b", full_script)
    word_count = len(words)
    estimated_seconds = max(1, int(round(word_count / (140.0 / 60.0))))

    if (resume_text or "").strip():
        source = "provided_resume"
    elif saved["has_saved_resume"]:
        source = "saved_resume"
    else:
        source = "starter_template"

    return {
        "duration_seconds": duration,
        "allowed_durations": list(ALLOWED_DURATIONS),
        "source": source,
        "has_saved_resume": bool(saved["has_saved_resume"]),
        "sections": sections,
        "full_script": full_script,
        "word_count": word_count,
        "estimated_seconds": estimated_seconds,
        "delivery_checklist": [dict(item) for item in DELIVERY_CHECKLIST],
    }
