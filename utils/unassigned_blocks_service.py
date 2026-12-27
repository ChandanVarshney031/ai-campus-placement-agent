"""Deterministic detector for unassigned / unrecognised resume text blocks (#2951).

Collects text blocks under unrecognised headings (or orphaned multi-column
sections that did not match canonical ATS headings) so students and developers
can inspect parser blind spots in a collapsible "Not recognised" area.

Guarantees:
- 100% deterministic / rule-based: never invokes an AI client and never causes
  resume text to be sent to the AI a second time.
- Returns raw plain strings cleanly separated from HTML presentation so Jinja2
  autoescaping always escapes untrusted characters.
"""

from __future__ import annotations

from collections import Counter
import re
from typing import Any, Dict, List, Optional, Tuple
import unicodedata

from utils.resume_heading_normalizer import (
    DIVIDER_LINE_RE,
    match_section_heading,
    normalize_heading_text,
)

CANONICAL_ALLOWED_SECTIONS: Tuple[str, ...] = (
    "summary",
    "contact_info",
    "education",
    "skills",
    "experience",
    "projects",
    "certifications",
)

# Common resume headings that are not yet part of canonical ATS buckets
KNOWN_UNMAPPED_HEADINGS = frozenset({
    "volunteering",
    "volunteer work",
    "volunteer experience",
    "open source",
    "open source contributions",
    "leadership",
    "leadership experience",
    "co curricular",
    "co-curricular",
    "co curricular leadership",
    "community",
    "community involvement",
    "hobbies",
    "hobbies & interests",
    "hobbies and interests",
    "interests",
    "personal interests",
    "languages",
    "spoken languages",
    "references",
    "military service",
    "patents",
    "research",
    "research experience",
    "research interests",
    "hackathons",
    "hackathons & competitions",
    "competitions",
    "coursework",
    "relevant coursework",
    "key initiatives",
    "initiatives",
    "teaching experience",
    "presentations",
    "conferences",
    "side projects",
    "side quests",
    "additional information",
    "additional details",
    "miscellaneous",
    "other",
    "custom section",
    "affiliations",
    "memberships",
    "fellowships",
    "grants",
    "speaking engagements",
    "workshops",
    "seminars",
})

# Sub-field labels inside Experience / Project entries (not section headings)
_ENTRY_SUBLABELS = frozenset({
    "tech stack",
    "stack",
    "tools",
    "technologies",
    "role",
    "client",
    "duration",
    "period",
    "team size",
    "outcome",
    "impact",
    "responsibilities",
    "description",
    "link",
    "github",
    "url",
    "email",
    "phone",
    "location",
    "gpa",
    "cgpa",
    "coursework",
    "live demo",
    "repo",
})

_BULLET_PREFIX_RE = re.compile(r"^\s*(?:[-*•▪▫▸▹►▻➢➤+]|\d+[.)])\s+")
_MARKDOWN_HEADING_RE = re.compile(r"^\s*#{1,6}\s+\S")
_DECORATED_HEADING_RE = re.compile(r"^\s*(?:\[.*\]|[★◆✦●═─]{1,}.*[★◆✦●═─]{1,})\s*$")
_YEAR_OR_DATE_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_TRAILING_COLON_RE = re.compile(r"^\s*([^:\n]{2,55}?)\s*:\s*$")

UNASSIGNED_EXPLANATION = (
    "These text blocks could not be assigned to standard resume sections "
    "(such as Summary, Education, Skills, Experience, Projects, or Certifications) "
    "because of unusual headings or column formatting. Your resume text was not "
    "sent to the AI again; consider renaming headings to standard ATS titles "
    "if you want this content scored under a dedicated section."
)


def _deinterleave_two_column_lines(text: str) -> str:
    """Pure-Python equivalent of column un-interleaving for pipe-delimited layouts."""
    if not text:
        return ""
    lines = text.splitlines()
    pipe_indices = []
    for line in lines:
        if line.count("|") == 1:
            idx = line.find("|")
            if idx >= 8:
                pipe_indices.append(idx)

    if len(pipe_indices) < 3:
        return text

    modal_idx, count = Counter(pipe_indices).most_common(1)[0]
    if count < 3:
        return text

    top_lines: List[str] = []
    left_col: List[str] = []
    right_col: List[str] = []
    in_columns = False

    for line in lines:
        split_pos = None
        for p in range(modal_idx - 4, modal_idx + 5):
            if p < len(line) and line[p] == "|":
                split_pos = p
                break
        if split_pos is not None:
            in_columns = True
            l_part = line[:split_pos].strip()
            r_part = line[split_pos + 1 :].strip()
            if l_part:
                left_col.append(l_part)
            if r_part:
                right_col.append(r_part)
        elif not in_columns:
            top_lines.append(line)
        else:
            left_col.append(line)

    return "\n".join(top_lines) + "\n\n" + "\n".join(left_col) + "\n\n" + "\n".join(right_col)


def _looks_like_contact_or_sentence(stripped: str) -> bool:
    lowered = stripped.lower()
    if "@" in stripped or "http://" in lowered or "https://" in lowered or "www." in lowered:
        return True
    if stripped.endswith(".") and not re.search(r"(?:[A-Za-z]\.){2,}$", stripped):
        return True
    if "," in stripped:
        return True
    return False


def _has_following_body(lines: List[str], idx: int) -> bool:
    """Return True if at least one non-empty, non-divider line follows before EOF."""
    j = idx + 1
    while j < len(lines):
        nxt = lines[j].strip()
        if not nxt or DIVIDER_LINE_RE.match(nxt):
            j += 1
            continue
        return True
    return False


def _is_unrecognised_heading(
    lines: List[str],
    idx: int,
    current_section: Optional[str],
) -> bool:
    """Determine conservatively whether ``lines[idx]`` is an unrecognised section heading."""
    raw = lines[idx]
    stripped = raw.strip()
    if not stripped or len(stripped) > 75:
        return False
    if DIVIDER_LINE_RE.match(stripped) or _BULLET_PREFIX_RE.match(raw):
        return False
    if _looks_like_contact_or_sentence(stripped):
        return False
    if _YEAR_OR_DATE_RE.search(stripped):
        return False

    # Already a recognized canonical section heading? Never treat as unrecognized.
    if match_section_heading(
        stripped,
        allowed_sections=CANONICAL_ALLOWED_SECTIONS,
        allow_inline_colon=True,
    ) is not None:
        return False

    if not _has_following_body(lines, idx):
        return False

    prev_blank = idx == 0 or not lines[idx - 1].strip() or bool(DIVIDER_LINE_RE.match(lines[idx - 1].strip()))
    norm = normalize_heading_text(stripped)
    words = norm.split() if norm else stripped.lower().split()
    if not words or len(words) > 6:
        return False

    # 1. Markdown heading (e.g. "## Side Quests")
    if _MARKDOWN_HEADING_RE.match(stripped):
        return True

    # 2. Setext underlined heading (line followed immediately by --- or ===)
    if idx + 1 < len(lines) and DIVIDER_LINE_RE.match(lines[idx + 1].strip()):
        return True

    # 3. Decorated / bracketed heading (e.g. "[ VOLUNTEERING ]", "★ CLUBS ★")
    if _DECORATED_HEADING_RE.match(stripped) and sum(c.isalpha() for c in stripped) >= 3:
        return True

    # 4. Known unmapped section names (case-insensitive)
    if norm in KNOWN_UNMAPPED_HEADINGS:
        return True

    # 5. Standalone colon heading (e.g. "Volunteer Work:") when not a sub-field label
    colon_match = _TRAILING_COLON_RE.match(stripped)
    if colon_match and prev_blank:
        label_norm = normalize_heading_text(colon_match.group(1))
        if label_norm and label_norm not in _ENTRY_SUBLABELS and len(label_norm.split()) <= 5:
            return True

    # 6. Standalone ALL-CAPS heading preceded by blank line / section break
    alpha_chars = [c for c in stripped if c.isalpha()]
    if (
        prev_blank
        and len(alpha_chars) >= 4
        and stripped == stripped.upper()
        and any(c.isupper() for c in alpha_chars)
        and len(words) <= 6
    ):
        return True

    # 7. Title-case short standalone label followed by content/bullets when NOT inside
    # projects/experience (where project titles like "Distributed Queue Monitor" live)
    if (
        prev_blank
        and current_section not in ("projects", "experience", None)
        and 1 <= len(words) <= 4
        and sum(c.isalpha() for c in stripped) >= 4
        and stripped[0].isupper()
        and not any(tok in stripped for tok in ("|", "@", "(", ")"))
    ):
        next_non_empty = ""
        for k in range(idx + 1, len(lines)):
            candidate = lines[k].strip()
            if candidate and not DIVIDER_LINE_RE.match(candidate):
                next_non_empty = candidate
                break
        if next_non_empty and (_BULLET_PREFIX_RE.match(next_non_empty) or len(next_non_empty.split()) >= 5):
            return True

    return False


def extract_unassigned_resume_blocks(raw_text: str) -> Dict[str, Any]:
    """Scan extracted resume text deterministically for unassigned text blocks.

    Returns a dictionary containing:
    - ``has_unassigned`` (bool)
    - ``count`` (int)
    - ``blocks`` (list of dicts with ``heading``, ``text``, ``raw_block``, ``reason``,
      ``source``, and ``line_start``)
    - ``explanation`` (str)
    - ``summary_message`` (str)
    - ``ai_reused`` (bool, always ``False``)
    - ``deterministic_only`` (bool, always ``True``)
    """
    if not raw_text or not str(raw_text).strip():
        return {
            "has_unassigned": False,
            "count": 0,
            "blocks": [],
            "explanation": "",
            "summary_message": "",
            "ai_reused": False,
            "deterministic_only": True,
        }

    normalized_text = unicodedata.normalize("NFKC", str(raw_text)).replace("\r\n", "\n").replace("\r", "\n")
    deinterleaved = _deinterleave_two_column_lines(normalized_text.strip())
    lines = deinterleaved.splitlines()

    blocks: List[Dict[str, Any]] = []
    current_section: Optional[str] = None
    active_heading: Optional[str] = None
    active_line_start: Optional[int] = None
    active_lines: List[str] = []

    def _flush_active_block() -> None:
        nonlocal active_heading, active_line_start, active_lines
        if active_heading is None:
            return
        body_lines = list(active_lines)
        while body_lines and (not body_lines[0].strip() or DIVIDER_LINE_RE.match(body_lines[0].strip())):
            body_lines.pop(0)
        while body_lines and (not body_lines[-1].strip() or DIVIDER_LINE_RE.match(body_lines[-1].strip())):
            body_lines.pop()
        body_text = "\n".join(body_lines).strip()
        clean_heading = re.sub(r"^\s*#{1,6}\s+", "", active_heading).strip()
        if body_text:
            blocks.append({
                "heading": clean_heading,
                "text": body_text,
                "raw_block": f"{active_heading}\n{body_text}".strip(),
                "reason": (
                    f"Unrecognised heading '{clean_heading}' did not match standard ATS sections."
                ),
                "source": "unrecognised_heading",
                "line_start": active_line_start or 1,
            })
        active_heading = None
        active_line_start = None
        active_lines = []

    idx = 0
    while idx < len(lines):
        raw_line = lines[idx]
        stripped = raw_line.strip()

        matched = match_section_heading(
            raw_line,
            allowed_sections=CANONICAL_ALLOWED_SECTIONS,
            allow_inline_colon=True,
        )
        if matched is not None:
            _flush_active_block()
            current_section = matched[0]
            # Consume trailing divider underline if present
            if idx + 1 < len(lines) and DIVIDER_LINE_RE.match(lines[idx + 1].strip()):
                idx += 1
            idx += 1
            continue

        if _is_unrecognised_heading(lines, idx, current_section):
            _flush_active_block()
            current_section = None
            active_heading = stripped
            active_line_start = idx + 1
            active_lines = []
            if idx + 1 < len(lines) and DIVIDER_LINE_RE.match(lines[idx + 1].strip()):
                idx += 1
            idx += 1
            continue

        if active_heading is not None:
            active_lines.append(raw_line)

        idx += 1

    _flush_active_block()

    count = len(blocks)
    return {
        "has_unassigned": count > 0,
        "count": count,
        "blocks": blocks,
        "explanation": UNASSIGNED_EXPLANATION if count > 0 else "",
        "summary_message": (
            f"{count} unassigned text block{'s' if count != 1 else ''} "
            "could not be mapped to a standard resume section."
            if count > 0
            else ""
        ),
        "ai_reused": False,
        "deterministic_only": True,
    }


__all__ = [
    "CANONICAL_ALLOWED_SECTIONS",
    "KNOWN_UNMAPPED_HEADINGS",
    "UNASSIGNED_EXPLANATION",
    "extract_unassigned_resume_blocks",
]
