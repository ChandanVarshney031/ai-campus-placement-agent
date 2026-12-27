"""
Recruiter 6-Second Resume Skim Simulator (#2389)
================================================
Deterministically simulates what a recruiter sees in the first ~6 seconds of
skimming a student's resume, highlights at least six distinct scan zones,
pinpoints content likely missed after the attention fold, and suggests specific
section-level edits to surface buried strengths.

Guarantees:
1. 100% deterministic and offline — makes zero AI or external network calls.
2. Read-only simulation — neither `simulate_six_second_skim` nor the simulation
   endpoint persists results to disk or database unless the student explicitly
   invokes `save_skim_snapshot`.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from typing import Any, Dict, List, Optional, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.resume_heading_normalizer import match_section_heading
from utils.resume_info_extractor import (
    COMMON_TECH_SKILLS,
    extract_candidate_name,
    extract_education_entries,
    extract_emails,
    extract_phone,
)
from utils.resume_section_parser import parse_resume_sections
from utils.utc_datetime import utc_now_iso
from db.connection import open_sqlite_connection

MAX_SKIM_RESUME_CHARS = 20000
MIN_SKIM_RESUME_CHARS = 40
DEFAULT_FOLD_LINE_CUTOFF = 32
DEFAULT_LINE_WORD_LIMIT = 15
SIX_SECOND_WORD_BUDGET = 145
FIRST_SCAN_SECONDS = 6.0
ESTIMATED_WORDS_PER_SECOND = 4.0

ROLE_TITLE_HINTS_RE = re.compile(
    r"\b("
    r"software\s+(?:engineer|developer|intern)|"
    r"full[\s-]?stack|back[\s-]?end|front[\s-]?end|web\s+developer|"
    r"data\s+(?:scientist|analyst|engineer|intern)|"
    r"machine\s+learning|ml\s+engineer|ai\s+engineer|"
    r"devops|sre|cloud\s+engineer|platform\s+engineer|"
    r"product\s+(?:manager|analyst|intern)|business\s+analyst|"
    r"qa\s+engineer|sdet|mobile\s+(?:engineer|developer)|"
    r"undergraduate|candidate|fresher|b\.?tech|m\.?tech|intern"
    r")\b",
    re.IGNORECASE,
)

QUANTIFIED_METRIC_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*%|\b\d+(?:,\d{3})*(?:\.\d+)?\s*(?:x|ms|s|sec|mins|hours|users|requests|qps|rps|records|mb|gb)\b|[$₹]\s*\d+)",
    re.IGNORECASE,
)

EXTRA_SECTION_HEADINGS = (
    "certifications",
    "certificates",
    "achievements",
    "awards",
    "honors",
    "publications",
    "extracurricular",
    "activities",
    "leadership",
    "volunteering",
    "interests",
    "hobbies",
    "references",
    "languages",
)

SCAN_ZONE_METADATA: List[Dict[str, str]] = [
    {
        "id": "header_name_role",
        "label": "Name & Current Role",
        "section_key": "header",
        "time_window": "0.0s - 1.0s",
        "priority_rank": "1",
    },
    {
        "id": "education",
        "label": "Education & Credentials",
        "section_key": "education",
        "time_window": "1.0s - 2.2s",
        "priority_rank": "2",
    },
    {
        "id": "top_skills",
        "label": "Top Skills",
        "section_key": "skills",
        "time_window": "2.2s - 3.4s",
        "priority_rank": "3",
    },
    {
        "id": "latest_experience",
        "label": "Latest Experience",
        "section_key": "experience",
        "time_window": "3.4s - 4.5s",
        "priority_rank": "4",
    },
    {
        "id": "latest_projects",
        "label": "Latest Projects",
        "section_key": "projects",
        "time_window": "4.5s - 5.5s",
        "priority_rank": "5",
    },
    {
        "id": "summary_and_tail",
        "label": "Summary & Lower Sections",
        "section_key": "summary",
        "time_window": "5.5s - 6.0s+",
        "priority_rank": "6",
    },
]

SAMPLE_SKIM_RESUME = """Aarav Sharma
Final-Year B.Tech Computer Science Student | Backend & Cloud Intern
aarav.sharma@example.edu | +91 9876543210 | github.com/aaravsharma

SUMMARY
Aspiring software engineer with internship experience building Python APIs, distributed queues, and cloud-hosted student tools.

EDUCATION
B.Tech in Computer Science and Engineering — National Institute of Technology (2023 - 2027) | CGPA: 8.9/10

SKILLS
Python, FastAPI, Flask, PostgreSQL, Redis, Docker, GitHub Actions, AWS, React, TypeScript, System Design, Unit Testing

EXPERIENCE
Software Engineering Intern | CloudScale Labs (May 2026 - Jul 2026)
- Built async REST webhook ingestion service in FastAPI handling 12k requests/min with 99.9% uptime.
- Reduced SQL reporting latency by 42% using composite indexes and Redis query caching.
- Authored 35 unit and integration tests covering retry backoff and payload validation.

PROJECTS
Campus Placement Copilot | Python, Flask, SQLite, Docker
- Built automated resume parser and recruiter prep tracker used by 450+ graduating seniors.
- Added offline SQLite FTS5 search returning query results under 18ms across 2,000 records.

Realtime Log Triage CLI | Go, Docker
- Implemented streaming anomaly detector reducing incident debugging time by 30%.

CERTIFICATIONS & ACTIVITIES
- AWS Certified Cloud Practitioner
- Coordinator, Open Source Student Guild
"""


class RecruiterSkimError(Exception):
    """Raised when resume skim input or snapshot request fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def validate_skim_resume_text(raw_text: Any) -> str:
    """Validates resume text length and type without mutating stored data."""
    if raw_text is not None and not isinstance(raw_text, str):
        raise RecruiterSkimError("Resume text must be a plain text string.")

    cleaned = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    non_ws = re.sub(r"[\s\ufeff\u200b-\u200d\u2060]+", "", cleaned)
    if not non_ws:
        raise RecruiterSkimError("Please paste or load resume text before running the skim simulation.")

    if len(cleaned) < MIN_SKIM_RESUME_CHARS:
        raise RecruiterSkimError(
            f"Resume text is too short ({len(cleaned)} characters). "
            f"Please enter at least {MIN_SKIM_RESUME_CHARS} characters."
        )

    if len(cleaned) > MAX_SKIM_RESUME_CHARS:
        raise RecruiterSkimError(
            f"Resume text exceeds {MAX_SKIM_RESUME_CHARS:,} characters "
            f"(received {len(cleaned):,})."
        )

    return cleaned


def _detect_extra_heading(line: str) -> Optional[str]:
    clean = re.sub(r"^[#*_\-~=\s]+|[#*_\-~=:\s]+$", "", (line or "").strip()).lower()
    for heading in EXTRA_SECTION_HEADINGS:
        if clean == heading or clean.startswith(heading + " &") or clean.startswith(heading + " and"):
            return "extra"
    return None


def _split_lines_with_positions(resume_text: str) -> List[Dict[str, Any]]:
    """Parses raw resume text line-by-line preserving line numbers and canonical sections."""
    lines_out: List[Dict[str, Any]] = []
    current_section = "header"
    section_item_index = 0
    seen_sections_order: List[str] = ["header"]

    for idx, raw_line in enumerate(resume_text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        matched = match_section_heading(
            stripped,
            allowed_sections=("summary", "skills", "experience", "education", "projects"),
            allow_inline_colon=False,
        )
        is_heading = False
        if matched:
            current_section = matched[0]
            is_heading = True
            section_item_index = 0
            if current_section not in seen_sections_order:
                seen_sections_order.append(current_section)
        else:
            extra = _detect_extra_heading(stripped)
            if extra:
                current_section = extra
                is_heading = True
                section_item_index = 0
                if current_section not in seen_sections_order:
                    seen_sections_order.append(current_section)

        # Handle inline section colon e.g. "Skills: Python, SQL"
        inline_section: Optional[str] = None
        if not is_heading:
            inline_match = match_section_heading(
                stripped,
                allowed_sections=("summary", "skills", "experience", "education", "projects"),
                allow_inline_colon=True,
            )
            if inline_match and ":" in stripped:
                current_section = inline_match[0]
                inline_section = current_section
                if current_section not in seen_sections_order:
                    seen_sections_order.append(current_section)

        words = stripped.split()
        is_bullet = stripped.startswith(("-", "*", "•", "▪", "◦"))
        if not is_heading and not is_bullet and current_section in ("experience", "projects"):
            section_item_index += 1

        lines_out.append(
            {
                "line_no": idx,
                "text": stripped,
                "section": inline_section or current_section,
                "is_heading": is_heading,
                "is_bullet": is_bullet,
                "word_count": len(words),
                "words": words,
                "item_index": max(1, section_item_index),
            }
        )

    return lines_out


def _extract_current_role(
    header_text: str,
    experience_text: str,
    candidate_name: str,
    target_role: str = "",
) -> str:
    """Determines the candidate's current or headline role deterministically."""
    header_lines = [line.strip() for line in (header_text or "").splitlines() if line.strip()]
    for line in header_lines:
        if candidate_name and candidate_name.lower() in line.lower() and "@" not in line and "|" not in line:
            continue
        if ROLE_TITLE_HINTS_RE.search(line):
            parts = [p.strip() for p in re.split(r"[|•]", line) if p.strip()]
            for part in parts:
                if "@" not in part and "http" not in part.lower() and not re.search(r"\b\d{6,}\b", part):
                    return part[:85]
            return line[:85]

    exp_lines = [line.strip() for line in (experience_text or "").splitlines() if line.strip()]
    for line in exp_lines:
        if line.startswith(("-", "*", "•")):
            continue
        first_chunk = re.split(r"\||—|–|\(", line)[0].strip()
        if first_chunk and len(first_chunk.split()) <= 10:
            return first_chunk[:85]

    if target_role.strip():
        return f"Target: {target_role.strip()[:75]}"
    return "Role headline not stated in Header"


def _extract_skill_tokens(skills_text: str, full_text: str) -> List[str]:
    """Extracts an ordered, deduplicated list of technical skills preserving display order."""
    tokens: List[str] = []
    seen_lower = set()

    if skills_text:
        cleaned = re.sub(r"^(?:skills|technical\s+skills|core\s+skills|technologies)\s*:\s*", "", skills_text, flags=re.IGNORECASE | re.MULTILINE)
        for line in cleaned.splitlines():
            # Strip category prefixes like "Languages:"
            sub = re.sub(r"^[A-Za-z &/]{2,28}:\s*", "", line.strip().lstrip("-*• "))
            for piece in re.split(r"[,|•;/]+", sub):
                item = piece.strip()
                if 1 <= len(item) <= 36 and len(item.split()) <= 4:
                    key = item.lower()
                    if key not in seen_lower and key not in {"etc", "and", "more"}:
                        seen_lower.add(key)
                        tokens.append(item)

    if not tokens:
        lowered_full = (full_text or "").lower()
        for skill in COMMON_TECH_SKILLS:
            pattern = rf"(?<![A-Za-z0-9]){re.escape(skill.lower())}(?![A-Za-z0-9])"
            if re.search(pattern, lowered_full) and skill.lower() not in seen_lower:
                seen_lower.add(skill.lower())
                tokens.append(skill)

    return tokens


def _extract_entry_titles(section_text: str) -> List[str]:
    """Extracts top-level non-bullet role or project titles from a section."""
    titles: List[str] = []
    for raw_line in (section_text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("-", "*", "•", "▪", "◦")):
            continue
        cleaned = re.sub(r"\s+", " ", line).strip()
        if cleaned:
            titles.append(cleaned[:95])
    return titles


def _section_to_zone_id(section: str) -> str:
    return {
        "header": "header_name_role",
        "education": "education",
        "skills": "top_skills",
        "experience": "latest_experience",
        "projects": "latest_projects",
        "summary": "summary_and_tail",
        "extra": "summary_and_tail",
    }.get(section, "summary_and_tail")


def _classify_line_visibility(
    line_records: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Simulates a recruiter's 6-second F-pattern skim across ordered lines.
    Assigns each line a status of 'visible', 'partial', or 'missed', along with
    `visible_prefix` and `missed_suffix` text segments.
    """
    remaining_words = SIX_SECOND_WORD_BUDGET
    section_body_counts: Dict[str, int] = {}
    classified: List[Dict[str, Any]] = []
    visual_line = 0

    for rec in line_records:
        sec = rec["section"]
        line_no = rec["line_no"]
        words = rec["words"]
        word_count = rec["word_count"]
        zone_id = _section_to_zone_id(sec)

        wrapped_rows = max(1, (word_count + 12) // 13)
        start_visual_line = visual_line + 1
        visual_line += wrapped_rows

        section_body_counts.setdefault(sec, 0)
        if not rec["is_heading"]:
            section_body_counts[sec] += 1
        nth_in_section = section_body_counts[sec]

        visibility = "missed"
        visible_words: List[str] = []
        missed_words: List[str] = list(words)

        beyond_fold = start_visual_line > DEFAULT_FOLD_LINE_CUTOFF or remaining_words <= 0

        if rec["is_heading"]:
            # Headings anchor the F-pattern eye sweep unless buried far below fold
            if start_visual_line <= DEFAULT_FOLD_LINE_CUTOFF + 6 and remaining_words > -20:
                visibility = "visible"
                visible_words = list(words)
                missed_words = []
                remaining_words -= min(word_count, 3)
        elif not beyond_fold:
            allow_full = False
            if sec == "header" and nth_in_section <= 4:
                allow_full = True
            elif sec == "education" and nth_in_section <= 3:
                allow_full = True
            elif sec == "skills" and nth_in_section <= 3:
                allow_full = True
            elif sec == "summary" and nth_in_section <= 2:
                allow_full = True
            elif sec in ("experience", "projects") and nth_in_section <= 4:
                allow_full = True

            if allow_full:
                if word_count <= DEFAULT_LINE_WORD_LIMIT and remaining_words >= word_count:
                    visibility = "visible"
                    visible_words = list(words)
                    missed_words = []
                    remaining_words -= word_count
                else:
                    take = max(4, min(DEFAULT_LINE_WORD_LIMIT, remaining_words))
                    if take >= word_count:
                        visibility = "visible"
                        visible_words = list(words)
                        missed_words = []
                        remaining_words -= word_count
                    elif take > 0:
                        visibility = "partial"
                        visible_words = words[:take]
                        missed_words = words[take:]
                        remaining_words -= take

        entry = dict(rec)
        entry["zone_id"] = zone_id
        entry["visibility"] = visibility
        entry["visible_prefix"] = " ".join(visible_words)
        entry["missed_suffix"] = " ".join(missed_words)
        classified.append(entry)

    return classified


def _build_zone_summary(
    meta: Dict[str, str],
    status: str,
    headline: str,
    visible_items: List[str],
    missed_items: List[str],
    line_numbers: List[int],
    emphasis_summary: str,
) -> Dict[str, Any]:
    line_range = (
        f"Lines {min(line_numbers)}-{max(line_numbers)}"
        if line_numbers
        else "Not detected"
    )
    return {
        "id": meta["id"],
        "label": meta["label"],
        "section_key": meta["section_key"],
        "time_window": meta["time_window"],
        "priority_rank": int(meta["priority_rank"]),
        "status": status,
        "headline": headline,
        "visible_items": visible_items,
        "missed_items": missed_items,
        "line_range": line_range,
        "start_line": min(line_numbers) if line_numbers else None,
        "emphasis_summary": emphasis_summary,
    }


def _generate_section_suggestions(
    *,
    sections: Dict[str, str],
    section_lines: Dict[str, List[int]],
    summary_words: int,
    long_bullets_by_section: Dict[str, List[int]],
    skill_tokens: List[str],
    visible_skills: List[str],
    missed_skills: List[str],
    education_entries: List[Dict[str, Any]],
    zone_map: Dict[str, Dict[str, Any]],
    total_lines: int,
) -> List[Dict[str, Any]]:
    """
    Produces prioritized move/shorten/emphasize suggestions, ensuring every
    recommendation explicitly names a concrete resume section.
    """
    suggestions: List[Dict[str, Any]] = []

    def _add(
        section: str,
        action_type: str,
        priority: str,
        title: str,
        recommendation: str,
        reason: str,
    ) -> None:
        suggestions.append(
            {
                "id": f"{section.lower()}_{action_type}_{len(suggestions) + 1}",
                "section": section,
                "action_type": action_type,
                "priority": priority,
                "title": title,
                "recommendation": recommendation,
                "reason": reason,
            }
        )

    # 1. Header check (Name & Current Role)
    header_lines = section_lines.get("header", [])
    if len(header_lines) > 5:
        _add(
            "Header",
            "shorten",
            "high",
            "Tighten Header above fold",
            f"Keep the Header section under 4 lines so your name, target role, and contact links stay within seconds 0.0-1.0s (currently {len(header_lines)} lines).",
            "Oversized contact/address headers push Education and Skills further down the page.",
        )

    # 2. Summary length check
    if summary_words > 45:
        _add(
            "Summary",
            "shorten",
            "high",
            "Shorten Summary to 2 scannable lines",
            f"Trim the Summary section from {summary_words} words down to ~25-35 words highlighting role, top 3 tools, and strongest proof point.",
            "Paragraph summaries longer than 45 words cause recruiters to skip past or lose time before reaching Skills and Projects.",
        )
    elif not sections.get("summary"):
        _add(
            "Summary",
            "emphasize",
            "low",
            "Optional 1-line Summary pitch",
            "Optionally add a single-line Summary directly beneath Header stating your graduation year and primary stack.",
            "A crisp 1-line pitch anchors recruiter context when moving directly from Header to Skills.",
        )

    # 3. Skills position & count check
    skills_lines = section_lines.get("skills", [])
    if not skill_tokens:
        _add(
            "Skills",
            "emphasize",
            "high",
            "Add an explicit Skills strip near the top",
            "Create a dedicated Skills section with 6-10 grouped keywords right under Summary/Education.",
            "Recruiters check technical fit inside seconds 2-3; burying or omitting Skills forces manual hunting.",
        )
    else:
        if skills_lines and min(skills_lines) > 22:
            _add(
                "Skills",
                "move_up",
                "high",
                "Move Skills section higher on the page",
                f"Move the Skills section from line {min(skills_lines)} up into the top 20 lines so core tools are spotted in the first 3 seconds.",
                "Sections starting below line 22 risk falling near or past the 6-second skim cutoff.",
            )
        if missed_skills:
            _add(
                "Skills",
                "shorten",
                "medium",
                "Trim or reorder buried Skills",
                f"Lead the Skills section with your strongest {min(8, len(skill_tokens))} role-matched skills; {len(missed_skills)} trailing item(s) ({', '.join(missed_skills[:4])}) fell outside the 6-second pass.",
                "Front-loading primary technologies prevents secondary tools from crowding out key qualifications.",
            )

    # 4. Education placement check
    edu_lines = section_lines.get("education", [])
    if not sections.get("education") and not education_entries:
        _add(
            "Education",
            "emphasize",
            "high",
            "Make Education section easy to spot",
            "Include a clear Education section showing degree, college, graduation year, and CGPA/percentage.",
            "Campus recruiters verify degree and graduation timeline during the opening skim.",
        )
    elif edu_lines and min(edu_lines) > 28:
        _add(
            "Education",
            "move_up",
            "high",
            "Move Education above lower sections",
            f"Move Education from line {min(edu_lines)} into the upper third of the resume so degree and graduation year appear before the fold.",
            "In campus hiring, late-appearing Education lines are frequently missed in a 6-second sweep.",
        )

    # 5. Experience bullet conciseness & ordering
    exp_lines = section_lines.get("experience", [])
    exp_long = long_bullets_by_section.get("experience", [])
    if exp_long:
        _add(
            "Experience",
            "shorten",
            "high",
            "Shorten long bullets in Experience",
            f"Trim verbose lines in Experience (lines {', '.join(map(str, exp_long[:3]))}) to ~12-16 words leading with Action + Metric.",
            "Words past token 15 on dense Experience bullets are routinely skipped during a 6-second pass.",
        )
    elif exp_lines and min(exp_lines) > DEFAULT_FOLD_LINE_CUTOFF:
        _add(
            "Experience",
            "move_up",
            "high",
            "Move Experience above fold",
            f"Move latest Experience entry higher (currently starts at line {min(exp_lines)}) by trimming Summary or secondary bullets above it.",
            "Starting Experience past the attention fold hides internships during the initial screen.",
        )

    # 6. Projects emphasis & visibility
    proj_lines = section_lines.get("projects", [])
    proj_long = long_bullets_by_section.get("projects", [])
    proj_status_val = zone_map.get("latest_projects", {}).get("status")
    if proj_status_val in ("missed", "partial"):
        _add(
            "Projects",
            "move_up",
            "high" if proj_status_val == "missed" else "medium",
            "Surface latest Projects inside the 6-second window",
            (
                f"Move your top 1-2 entries in Projects higher (currently starting at line {min(proj_lines)}) and tighten earlier sections."
                if proj_lines
                else "Add a concise Projects section with 1-2 flagship builds featuring stack tags and measurable impact."
            ),
            "Recruiters rely on top Projects to validate hands-on engineering ability within 5-6 seconds.",
        )
    elif proj_long:
        _add(
            "Projects",
            "shorten",
            "medium",
            "Tighten verbose bullets in Projects",
            f"Condense long lines in Projects (lines {', '.join(map(str, proj_long[:3]))}) so the outcome/metric appears in the first 12 words.",
            "Metrics placed at the end of multi-clause project bullets get truncated in the first scan.",
        )

    # 7. Overall page density / lower-fold sections check
    if total_lines > DEFAULT_FOLD_LINE_CUTOFF:
        missed_extra = [ln for ln in section_lines.get("extra", [])]
        if missed_extra:
            _add(
                "Lower Sections",
                "shorten",
                "low",
                "Trim Lower Sections below fold to fit one crisp page",
                f"Keep secondary details below line {DEFAULT_FOLD_LINE_CUTOFF} compact ({len(missed_extra)} lines in Lower Sections sit outside the 6-second pass).",
                "Trimming low-signal lines gives recruiters more visual breathing room around Skills, Experience, and Projects.",
            )

    if not suggestions:
        _add(
            "Experience",
            "emphasize",
            "low",
            "Keep Experience and Projects metric-first",
            "Your Header, Education, Skills, Experience, and Projects already sit cleanly inside the 6-second scan zone; keep leading each bullet with a concrete metric.",
            "Maintaining short, high-signal bullets preserves fast recruiter readability.",
        )

    priority_rank = {"high": 0, "medium": 1, "low": 2}
    suggestions.sort(key=lambda item: (priority_rank.get(item["priority"], 3), item["section"]))
    return suggestions


def simulate_six_second_skim(
    resume_text: str,
    target_role: str = "",
) -> Dict[str, Any]:
    """
    Deterministically simulates a 6-second recruiter skim without making any AI call
    or persisting results to disk/database.
    """
    cleaned = validate_skim_resume_text(resume_text)
    parsed = parse_resume_sections(cleaned)
    sections = parsed["sections"]

    header_text = sections.get("header", "")
    summary_text = sections.get("summary", "")
    skills_text = sections.get("skills", "")
    experience_text = sections.get("experience", "")
    projects_text = sections.get("projects", "")
    education_text = sections.get("education", "")

    candidate_name, _ = extract_candidate_name(cleaned, summary_text=summary_text)
    email, _ = extract_emails(header_text or cleaned)
    phone, _ = extract_phone(header_text or cleaned)
    current_role = _extract_current_role(header_text, experience_text, candidate_name, target_role=target_role)
    education_entries = extract_education_entries(education_text)
    all_skills = _extract_skill_tokens(skills_text, cleaned)

    line_records = _split_lines_with_positions(cleaned)
    classified_lines = _classify_line_visibility(line_records)

    section_lines: Dict[str, List[int]] = {}
    long_bullets_by_section: Dict[str, List[int]] = {}
    visible_words_count = 0
    missed_words_count = 0

    for item in classified_lines:
        sec = item["section"]
        section_lines.setdefault(sec, []).append(item["line_no"])
        vis_count = len(item["visible_prefix"].split()) if item["visible_prefix"] else 0
        miss_count = len(item["missed_suffix"].split()) if item["missed_suffix"] else 0
        visible_words_count += vis_count
        missed_words_count += miss_count
        if not item["is_heading"] and item["word_count"] > 20 and sec in ("experience", "projects"):
            long_bullets_by_section.setdefault(sec, []).append(item["line_no"])

    total_words = visible_words_count + missed_words_count
    visibility_ratio_pct = round((visible_words_count / max(1, total_words)) * 100.0, 1)
    estimated_read_seconds = round(max(6.0, total_words / ESTIMATED_WORDS_PER_SECOND), 1)

    # Determine caught vs missed per zone
    lines_by_zone: Dict[str, List[Dict[str, Any]]] = {m["id"]: [] for m in SCAN_ZONE_METADATA}
    for item in classified_lines:
        lines_by_zone.setdefault(item["zone_id"], []).append(item)

    def _zone_status_and_items(zone_id: str) -> Tuple[str, List[str], List[str], List[int]]:
        zlines = lines_by_zone.get(zone_id, [])
        body = [l for l in zlines if not l["is_heading"]]
        if not body:
            return "missed", [], [], [l["line_no"] for l in zlines]
        vis = [l["visible_prefix"] for l in body if l["visible_prefix"]]
        miss = [l["missed_suffix"] for l in body if l["missed_suffix"]]
        vis_lines = sum(1 for l in body if l["visibility"] == "visible")
        partial_lines = sum(1 for l in body if l["visibility"] == "partial")
        if vis_lines == len(body) and not miss:
            st = "caught"
        elif vis_lines > 0 or partial_lines > 0:
            st = "partial"
        else:
            st = "missed"
        return st, vis[:4], miss[:4], [l["line_no"] for l in zlines]

    # Zone 1: Header (Name & Current Role)
    h_status, h_vis, h_miss, h_nums = _zone_status_and_items("header_name_role")
    header_caught_list = [f"Name: {candidate_name}", f"Role: {current_role}"]
    if email:
        header_caught_list.append(f"Contact: {email}")
    elif phone:
        header_caught_list.append(f"Contact: {phone}")

    # Zone 2: Education
    edu_status, edu_vis, edu_miss, edu_nums = _zone_status_and_items("education")
    edu_summary_items: List[str] = []
    for entry in education_entries[:2]:
        bits = [b for b in (entry.get("degree"), entry.get("institution"), entry.get("graduation_year"), entry.get("score")) if b]
        if bits:
            edu_summary_items.append(" | ".join(bits))
    if not edu_summary_items:
        edu_summary_items = edu_vis

    # Zone 3: Top Skills
    sk_status, _sk_vis, _sk_miss, sk_nums = _zone_status_and_items("top_skills")
    if sk_status == "missed" and not skills_text:
        visible_skills = []
        missed_skills = all_skills[:6]
    elif sk_status == "missed":
        visible_skills = []
        missed_skills = all_skills
    else:
        visible_skills = all_skills[:8]
        missed_skills = all_skills[8:]
        if missed_skills and sk_status == "caught":
            sk_status = "partial"

    # Zone 4: Latest Experience
    exp_status, exp_vis, exp_miss, exp_nums = _zone_status_and_items("latest_experience")
    exp_titles = _extract_entry_titles(experience_text)

    # Zone 5: Latest Projects
    proj_status, proj_vis, proj_miss, proj_nums = _zone_status_and_items("latest_projects")
    proj_titles = _extract_entry_titles(projects_text)

    # Zone 6: Summary & Lower Sections
    sum_status, sum_vis, sum_miss, sum_nums = _zone_status_and_items("summary_and_tail")
    summary_words = len((summary_text or "").split())

    scan_zones: List[Dict[str, Any]] = [
        _build_zone_summary(
            SCAN_ZONE_METADATA[0],
            status="caught" if h_status in ("caught", "partial") and candidate_name != "Candidate" else ("partial" if h_vis else "missed"),
            headline=f"{candidate_name} — {current_role}",
            visible_items=header_caught_list,
            missed_items=h_miss,
            line_numbers=h_nums,
            emphasis_summary="Name, target/current role, and primary contact anchored at top of page.",
        ),
        _build_zone_summary(
            SCAN_ZONE_METADATA[1],
            status=edu_status,
            headline=edu_summary_items[0] if edu_summary_items else "Education section not spotted in 6s pass",
            visible_items=edu_summary_items if edu_status != "missed" else [],
            missed_items=edu_miss if edu_miss else (edu_summary_items if edu_status == "missed" else []),
            line_numbers=edu_nums,
            emphasis_summary="Degree, college, graduation timeline, and score verified during early skim.",
        ),
        _build_zone_summary(
            SCAN_ZONE_METADATA[2],
            status=sk_status,
            headline=f"{len(visible_skills)} top skills emphasized" if visible_skills else "Skills missed or buried below fold",
            visible_items=visible_skills,
            missed_items=missed_skills[:8],
            line_numbers=sk_nums,
            emphasis_summary="Top scannable technical keywords matched against role expectations.",
        ),
        _build_zone_summary(
            SCAN_ZONE_METADATA[3],
            status=exp_status,
            headline=exp_titles[0] if exp_titles else "No Experience section listed",
            visible_items=exp_vis,
            missed_items=exp_miss,
            line_numbers=exp_nums,
            emphasis_summary="Most recent internship/role title and leading quantified bullets.",
        ),
        _build_zone_summary(
            SCAN_ZONE_METADATA[4],
            status=proj_status,
            headline=proj_titles[0] if proj_titles else "Latest Projects not visible in 6s pass",
            visible_items=proj_vis,
            missed_items=proj_miss,
            line_numbers=proj_nums,
            emphasis_summary="Top project title, stack badges, and outcome visible above fold.",
        ),
        _build_zone_summary(
            SCAN_ZONE_METADATA[5],
            status=sum_status,
            headline=f"Summary ({summary_words} words) & secondary sections",
            visible_items=sum_vis,
            missed_items=sum_miss,
            line_numbers=sum_nums,
            emphasis_summary="Short summaries help skim speed; lower sections past line 32 are skipped.",
        ),
    ]

    zone_map = {z["id"]: z for z in scan_zones}

    # Score calculation: 20 pts per core zone (Name/Role, Education, Top Skills, Latest Projects, Fold/Conciseness)
    def _zone_pts(st: str) -> float:
        return 20.0 if st == "caught" else (12.0 if st == "partial" else 0.0)

    exp_or_proj_pts = max(_zone_pts(zone_map["latest_experience"]["status"]), _zone_pts(zone_map["latest_projects"]["status"]))
    concise_pts = 20.0 if (missed_words_count <= 40 and summary_words <= 45) else (12.0 if missed_words_count <= 120 else 6.0)
    skim_score = round(
        min(
            100.0,
            _zone_pts(zone_map["header_name_role"]["status"])
            + _zone_pts(zone_map["education"]["status"])
            + _zone_pts(zone_map["top_skills"]["status"])
            + exp_or_proj_pts
            + concise_pts,
        ),
        1,
    )

    caught_highlights: List[Dict[str, str]] = []
    for z in scan_zones:
        if z["visible_items"]:
            caught_highlights.append(
                {
                    "zone": z["label"],
                    "section": z["section_key"].title(),
                    "preview": " • ".join(z["visible_items"][:3]),
                }
            )

    missed_blocks: List[Dict[str, Any]] = []
    for item in classified_lines:
        if item["visibility"] in ("partial", "missed") and item["missed_suffix"] and not item["is_heading"]:
            missed_blocks.append(
                {
                    "line_no": item["line_no"],
                    "section": item["section"].title(),
                    "status": item["visibility"],
                    "text": item["missed_suffix"],
                    "has_metric": bool(QUANTIFIED_METRIC_RE.search(item["missed_suffix"])),
                }
            )

    total_lines = max((item["line_no"] for item in classified_lines), default=0)
    suggestions = _generate_section_suggestions(
        sections=sections,
        section_lines=section_lines,
        summary_words=summary_words,
        long_bullets_by_section=long_bullets_by_section,
        skill_tokens=all_skills,
        visible_skills=visible_skills,
        missed_skills=missed_skills,
        education_entries=education_entries,
        zone_map=zone_map,
        total_lines=total_lines,
    )

    return {
        "deterministic": True,
        "ai_used": False,
        "skim_window_seconds": FIRST_SCAN_SECONDS,
        "target_role": target_role.strip(),
        "skim_score": skim_score,
        "fold_line_cutoff": DEFAULT_FOLD_LINE_CUTOFF,
        "total_lines": total_lines,
        "total_words": total_words,
        "visible_word_count": visible_words_count,
        "missed_word_count": missed_words_count,
        "visibility_ratio_pct": visibility_ratio_pct,
        "estimated_full_read_seconds": estimated_read_seconds,
        "emphasized_card": {
            "name": candidate_name,
            "current_role": current_role,
            "email": email,
            "phone": phone,
            "education": edu_summary_items,
            "top_skills": visible_skills,
            "latest_experience": exp_titles[:2],
            "latest_projects": proj_titles[:2],
        },
        "scan_zones": scan_zones,
        "first_six_seconds": {
            "caught_highlights": caught_highlights,
            "missed_count": len(missed_blocks),
            "missed_blocks": missed_blocks[:18],
            "buried_metrics_count": sum(1 for b in missed_blocks if b["has_metric"]),
        },
        "rendered_lines": [
            {
                "line_no": item["line_no"],
                "section": item["section"],
                "zone_id": item["zone_id"],
                "is_heading": item["is_heading"],
                "visibility": item["visibility"],
                "visible_prefix": item["visible_prefix"],
                "missed_suffix": item["missed_suffix"],
                "text": item["text"],
            }
            for item in classified_lines
        ],
        "suggestions": suggestions,
    }


def get_skim_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Opens SQLite connection for opt-in saved skim snapshots only."""
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS recruiter_skim_snapshots (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            label TEXT NOT NULL,
            target_role TEXT NOT NULL DEFAULT '',
            skim_score REAL NOT NULL,
            visible_word_count INTEGER NOT NULL,
            missed_word_count INTEGER NOT NULL,
            snapshot_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_skim_snapshots_user ON recruiter_skim_snapshots(user_id, created_at)"
    )
    return conn


def save_skim_snapshot(
    *,
    user_id: str,
    resume_text: str,
    label: str = "",
    target_role: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Recomputes the deterministic simulation and stores an explicit student-saved
    snapshot in SQLite. Never called unless the student triggers a save action.
    """
    if not str(user_id or "").strip():
        raise RecruiterSkimError("Student identifier is required to save a snapshot.")

    simulation = simulate_six_second_skim(resume_text=resume_text, target_role=target_role)
    clean_label = (label or "").strip()[:120]
    if not clean_label:
        name = simulation["emphasized_card"]["name"] or "Resume"
        clean_label = f"{name} — 6s Skim ({simulation['skim_score']}%)"

    snapshot_id = f"skim_{uuid.uuid4().hex[:12]}"
    created_at = utc_now_iso()

    payload_to_store = {
        "skim_score": simulation["skim_score"],
        "target_role": simulation["target_role"],
        "emphasized_card": simulation["emphasized_card"],
        "scan_zones": simulation["scan_zones"],
        "suggestions": simulation["suggestions"],
        "visibility_ratio_pct": simulation["visibility_ratio_pct"],
    }

    conn = get_skim_db_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO recruiter_skim_snapshots (
                id, user_id, label, target_role, skim_score,
                visible_word_count, missed_word_count, snapshot_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot_id,
                str(user_id),
                clean_label,
                simulation["target_role"],
                simulation["skim_score"],
                simulation["visible_word_count"],
                simulation["missed_word_count"],
                json.dumps(payload_to_store),
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "id": snapshot_id,
        "user_id": str(user_id),
        "label": clean_label,
        "target_role": simulation["target_role"],
        "skim_score": simulation["skim_score"],
        "visible_word_count": simulation["visible_word_count"],
        "missed_word_count": simulation["missed_word_count"],
        "snapshot": payload_to_store,
        "created_at": created_at,
    }


def list_saved_skim_snapshots(
    user_id: str,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Lists explicitly saved skim snapshots for a student without writing to disk."""
    target_db = db_path or Config.DATABASE_PATH
    if not target_db or not os.path.exists(target_db):
        return []

    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    try:
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='recruiter_skim_snapshots'"
        ).fetchone()
        if not table_exists:
            return []
        rows = conn.execute(
            """
            SELECT id, user_id, label, target_role, skim_score,
                   visible_word_count, missed_word_count, snapshot_json, created_at
            FROM recruiter_skim_snapshots
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT 25
            """,
            (str(user_id),),
        ).fetchall()
    finally:
        conn.close()

    results: List[Dict[str, Any]] = []
    for row in rows:
        try:
            snap = json.loads(row["snapshot_json"])
        except Exception:
            snap = {}
        results.append(
            {
                "id": row["id"],
                "label": row["label"],
                "target_role": row["target_role"],
                "skim_score": row["skim_score"],
                "visible_word_count": row["visible_word_count"],
                "missed_word_count": row["missed_word_count"],
                "snapshot": snap,
                "created_at": row["created_at"],
            }
        )
    return results


def delete_saved_skim_snapshot(
    *,
    user_id: str,
    snapshot_id: str,
    db_path: Optional[str] = None,
) -> bool:
    """Deletes an explicitly saved skim snapshot belonging to `user_id`."""
    target_db = db_path or Config.DATABASE_PATH
    if not os.path.exists(target_db):
        return False

    conn = get_skim_db_connection(db_path=db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM recruiter_skim_snapshots WHERE id = ? AND user_id = ?",
            (str(snapshot_id), str(user_id)),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()
