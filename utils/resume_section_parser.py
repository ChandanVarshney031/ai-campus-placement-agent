import re
from typing import Any, Dict, List, Optional

from config import Config
from utils.resume_heading_normalizer import (
    SECTION_SYNONYMS,
    match_section_heading,
)
from utils.unassigned_blocks_service import extract_unassigned_resume_blocks

MAX_PASTED_RESUME_CHARS = int(getattr(Config, "MAX_PASTED_RESUME_CHARS", 15000))
MIN_PASTED_RESUME_CHARS = int(getattr(Config, "MIN_PASTED_RESUME_CHARS", 100))

# LinkedIn "Save to PDF" specific markers & sidebar headings
LINKEDIN_FOOTER_RE = re.compile(r"^\s*Page\s+\d+\s+of\s+\d+\s*$", re.IGNORECASE)
LINKEDIN_URL_RE = re.compile(r"www\.linkedin\.com/in/[a-zA-Z0-9_-]+", re.IGNORECASE)
LINKEDIN_SIDEBAR_HEADERS = {
    "contact": "contact",
    "top skills": "skills",
    "skills": "skills",
    "languages": "languages",
    "certifications": "certifications",
    "honors-awards": "honors",
    "publications": "publications",
}

CANONICAL_SECTION_ALIASES: Dict[str, List[str]] = {
    key: list(SECTION_SYNONYMS[key])
    for key in ("summary", "skills", "experience", "education", "projects")
}


class ResumeParseValidationError(Exception):
    """Raised when pasted resume text or file content violates size/length constraints."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def validate_pasted_resume_text(
    raw_text: str,
    max_chars: Optional[int] = None,
    min_chars: Optional[int] = None,
) -> str:
    """
    Validates pasted resume text against minimum and maximum character limits.
    Cleanly rejects empty, invisible-character-only, and non-string inputs (#2079).
    """
    upper_bound = int(max_chars if max_chars is not None else MAX_PASTED_RESUME_CHARS)
    lower_bound = int(min_chars if min_chars is not None else MIN_PASTED_RESUME_CHARS)

    if raw_text is not None and not isinstance(raw_text, str):
        raise ResumeParseValidationError("Resume text must be a plain text string.")

    cleaned = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned or not re.sub(r"[\s\ufeff\u200b-\u200d\u2060]+", "", cleaned):
        raise ResumeParseValidationError("Please upload a resume file or paste your resume text.")

    if len(cleaned) < lower_bound:
        raise ResumeParseValidationError(
            f"Pasted resume text is too short ({len(cleaned)} characters). "
            f"Please provide at least {lower_bound} characters."
        )

    if len(cleaned) > upper_bound:
        raise ResumeParseValidationError(
            f"Pasted resume text exceeds the maximum allowed length of {upper_bound:,} characters "
            f"(received {len(cleaned):,} characters). Please shorten the text and try again."
        )

    return cleaned


def detect_linkedin_pdf_layout(text: str) -> bool:
    """
    Detects whether extracted text originates from LinkedIn's 'Save to PDF' export
    by checking for characteristic markers (Top Skills, Page X of Y, linkedin.com/in/).
    """
    sample = text or ""
    has_linkedin_url = bool(LINKEDIN_URL_RE.search(sample))
    has_page_footer = bool(
        re.search(r"(?m)^\s*Page\s+\d+\s+of\s+\d+\s*$", sample, re.IGNORECASE)
    )
    has_top_skills = bool(re.search(r"(?m)^\s*Top\s+Skills\s*$", sample, re.IGNORECASE))
    has_experience = bool(re.search(r"(?m)^\s*Experience\s*$", sample, re.IGNORECASE))
    has_education = bool(re.search(r"(?m)^\s*Education\s*$", sample, re.IGNORECASE))

    score = sum([has_linkedin_url, has_page_footer, has_top_skills, has_experience, has_education])
    return score >= 3 or (has_top_skills and (has_experience or has_education))


def _match_heading(line: str) -> Optional[str]:
    """
    Matches a standalone heading line (including letter-spaced, decorated, or
    synonym headings) to a canonical section key.
    """
    matched = match_section_heading(
        line,
        allowed_sections=("summary", "skills", "experience", "education", "projects"),
        allow_inline_colon=False,
    )
    return matched[0] if matched else None


def _normalize_linkedin_lines(raw_text: str) -> List[str]:
    """
    Cleans LinkedIn 'Save to PDF' artifacts:
      - Removes 'Page 1 of 2' footers
      - Separates interleaved left-sidebar headings ('Contact', 'Top Skills', 'Languages')
        when PyPDF2 merges sidebar and main column lines
    """
    cleaned_lines: List[str] = []
    for raw_line in (raw_text or "").replace("\r\n", "\n").splitlines():
        line = raw_line.strip()
        if not line:
            cleaned_lines.append("")
            continue
        if LINKEDIN_FOOTER_RE.match(line):
            continue

        # Handle cases where PyPDF2 concatenates sidebar label + main heading on one line
        # e.g., "Top Skills Experience" -> split into separate heading lines
        split_tokens = re.split(
            r"\s+(?=(?:Experience|Education|Summary|Top Skills|Skills|Projects|Certifications)\b)",
            line,
        )
        for token in split_tokens:
            t = token.strip()
            if t:
                cleaned_lines.append(t)

    return cleaned_lines


def parse_resume_sections(raw_text: str) -> Dict[str, Any]:
    """
    Extracts structured sections (`header`, `summary`, `skills`, `experience`,
    `education`, `projects`) from either standard single-column resumes or
    LinkedIn 'Save to PDF' exports so students can preview and correct them
    before launching AI analysis.
    """
    is_linkedin = detect_linkedin_pdf_layout(raw_text)
    lines = _normalize_linkedin_lines(raw_text)

    buckets: Dict[str, List[str]] = {
        "header": [],
        "summary": [],
        "skills": [],
        "experience": [],
        "education": [],
        "projects": [],
    }

    current_section = "header"
    for line in lines:
        if not line:
            if buckets[current_section] and buckets[current_section][-1] != "":
                buckets[current_section].append("")
            continue

        matched_key = _match_heading(line)
        if matched_key is not None:
            current_section = matched_key
            continue

        buckets[current_section].append(line)

    sections: Dict[str, str] = {
        key: "\n".join(val).strip() for key, val in buckets.items()
    }

    detected_names = [
        key
        for key in ("summary", "skills", "experience", "education", "projects")
        if sections.get(key)
    ]

    warnings: List[str] = []
    for required_sec in ("experience", "education", "skills"):
        if not sections.get(required_sec):
            warnings.append(
                f"Section '{required_sec.title()}' was not automatically detected — "
                "you can paste or move text into it below before running analysis."
            )

    return {
        "source_format": "linkedin_pdf" if is_linkedin else "standard_resume",
        "is_linkedin_pdf": is_linkedin,
        "detected_sections": detected_names,
        "sections": sections,
        "warnings": warnings,
        "unassigned_blocks": extract_unassigned_resume_blocks(raw_text),
    }


def assemble_resume_from_sections(sections: Dict[str, Any], fallback_text: str = "") -> str:
    """
    Reconstructs clean, canonical single-column resume text from user-reviewed
    preview sections so downstream ATS scoring and Gemini agents evaluate the
    exact corrected structure.
    """
    if not isinstance(sections, dict):
        return (fallback_text or "").strip()

    ordered_blocks: List[str] = []
    header_text = (sections.get("header") or "").strip()
    if header_text:
        ordered_blocks.append(header_text)

    section_titles = [
        ("summary", "SUMMARY"),
        ("skills", "SKILLS"),
        ("experience", "EXPERIENCE"),
        ("projects", "PROJECTS"),
        ("education", "EDUCATION"),
    ]
    for key, heading in section_titles:
        content = (sections.get(key) or "").strip()
        if content:
            ordered_blocks.append(f"{heading}\n{content}")

    assembled = "\n\n".join(ordered_blocks).strip()
    return assembled if assembled else (fallback_text or "").strip()
