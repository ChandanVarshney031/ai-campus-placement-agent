"""
Language & English Test Proficiency Checker (#2429)
=================================================
Detects the resume's languages section and English/language test claims using
deterministic rules:
  1. Flags vague proficiency labels ('fluent', 'good', 'basic', 'proficient',
     etc.) or bare language lists that lack a verifiable scale or score.
  2. Accepts clear formats using CEFR levels (A1-C2), Native/Mother Tongue,
     or standardized test names with valid scores and recent years.
  3. Warns about expired test scores (IELTS / TOEFL / PTE / Duolingo > 2 years
     old) or unverifiable test claims missing a score, year, or valid range.
  4. Provides copy-ready example rewrites and a standard section template.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from utils.utc_datetime import utc_now

_LANGUAGES_HEADER_RE = re.compile(
    r"^\s*(?:[#*_\-~=]+\s*)?(?:languages(?:\s+known|\s+spoken)?|spoken\s+languages|language\s+proficiency|english\s+proficiency)\b\s*[:\-–—]?\s*(.*)$",
    re.IGNORECASE,
)

_OTHER_SECTION_HEADER_RE = re.compile(
    r"^\s*(?:[#*_\-~=]+\s*)?(?:summary|objective|profile|education|academics|skills|technical\s+skills|experience|work\s+experience|internships?|projects|certifications?|awards|achievements|declaration|hobbies|interests|references|publications)\b[:\s]*$",
    re.IGNORECASE,
)

_CEFR_RE = re.compile(
    r"(?:\bCEFR\s*[:\-]?\s*(?:A1|A2|B1|B2|C1|C2)\b|\b(?:A1|A2|B1|B2|C1|C2)\s*(?:\(\s*CEFR\s*\)|\s+CEFR|\b))",
    re.IGNORECASE,
)
_CEFR_CODE_RE = re.compile(r"\b(?:A1|A2|B1|B2|C1|C2)\b")
_NATIVE_RE = re.compile(r"\b(?:native|mother\s+tongue|bilingual)\b", re.IGNORECASE)
_ILR_RE = re.compile(r"\b(?:ILR\s*(?:Level\s*)?[0-5](?:\+)?)\b", re.IGNORECASE)
_JLPT_RE = re.compile(r"\bJLPT\s*N[1-5]\b", re.IGNORECASE)

_VAGUE_WORDS_RE = re.compile(
    r"\b(?:fluent|fluency|good|excellent|basic|intermediate|advanced|proficient|working\s+knowledge|working\s+proficiency|professional\s+working|conversational|elementary|strong\s+communication|moderate|expert)\b",
    re.IGNORECASE,
)

_TEST_PATTERNS: Tuple[Dict[str, Any], ...] = (
    {
        "name": "IELTS",
        "regex": re.compile(r"\bIELTS\b", re.IGNORECASE),
        "min_score": 0.0,
        "max_score": 9.0,
        "validity_years": 2,
        "sample_score": "7.5",
    },
    {
        "name": "TOEFL",
        "regex": re.compile(r"\bTOEFL(?:\s+iBT|\s+PBT)?\b", re.IGNORECASE),
        "min_score": 0.0,
        "max_score": 120.0,
        "validity_years": 2,
        "sample_score": "104",
    },
    {
        "name": "PTE",
        "regex": re.compile(r"\bPTE(?:\s+Academic)?\b", re.IGNORECASE),
        "min_score": 10.0,
        "max_score": 90.0,
        "validity_years": 2,
        "sample_score": "72",
    },
    {
        "name": "Duolingo English Test",
        "regex": re.compile(r"\b(?:Duolingo(?:\s+English\s+Test)?|DET)\b", re.IGNORECASE),
        "min_score": 10.0,
        "max_score": 160.0,
        "validity_years": 2,
        "sample_score": "130",
    },
)

_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")

RECOMMENDED_FORMAT_GUIDE = "Language — CEFR Level (or Test Name + Score, Year), e.g., English — CEFR C1 (IELTS 7.5, 2025)"

SAMPLE_VAGUE_RESUME = """Aarav Kulkarni
aarav@example.edu | github.com/aaravk

SKILLS
Python, SQL, Flask, Git

LANGUAGES KNOWN
English - Fluent
Hindi - Good
IELTS qualified (2021)
"""


def extract_languages_section(resume_text: str) -> List[str]:
    """
    Extracts candidate language entries from the Languages section (plus any
    standalone standardized English test lines anywhere in the resume).
    """
    if not resume_text or not isinstance(resume_text, str):
        return []

    lines: List[str] = []
    in_section = False

    for raw_line in resume_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue

        header_match = _LANGUAGES_HEADER_RE.match(stripped)
        if header_match:
            in_section = True
            trailing = (header_match.group(1) or "").strip()
            if trailing:
                lines.append(trailing)
            continue

        if in_section:
            if _OTHER_SECTION_HEADER_RE.match(stripped):
                in_section = False
            else:
                cleaned = re.sub(r"^[\-\*\u2022•]+\s*", "", stripped).strip()
                if cleaned:
                    lines.append(cleaned)
                continue

        # Even outside the Languages section, inspect standardized English test claims
        if any(spec["regex"].search(stripped) for spec in _TEST_PATTERNS):
            cleaned = re.sub(r"^[\-\*\u2022•]+\s*", "", stripped).strip()
            if cleaned and cleaned not in lines:
                lines.append(cleaned)

    return lines


def _split_language_segments(line: str) -> List[str]:
    """Splits multi-language single lines like 'English - Fluent, Hindi - Native' safely."""
    # Do not split inside parentheses like '(IELTS 7.5, 2025)'
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    for ch in line:
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and ch in (";", "|", ","):
            seg = "".join(buf).strip()
            if seg:
                parts.append(seg)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts or [line.strip()]


def _has_verified_scale(segment: str) -> bool:
    if _CEFR_CODE_RE.search(segment) and (
        _CEFR_RE.search(segment)
        or re.search(r"[:\-–—(]\s*(?:A1|A2|B1|B2|C1|C2)\b", segment)
    ):
        return True
    if _ILR_RE.search(segment) or _JLPT_RE.search(segment):
        return True
    return False


def _guess_language_name(segment: str) -> str:
    cleaned = re.sub(r"\(.*?\)", "", segment)
    cleaned = _VAGUE_WORDS_RE.sub("", cleaned)
    cleaned = re.sub(r"[:\-–—]", " ", cleaned)
    words = [w for w in cleaned.split() if w.isalpha() and len(w) > 1]
    if words:
        return words[0].capitalize()
    return "English"


def _analyze_test_mentions(
    segment: str,
    *,
    reference_year: int,
) -> Tuple[List[Dict[str, Any]], bool]:
    """Checks standardized English test claims for score, validity window, and year."""
    flags: List[Dict[str, Any]] = []
    has_valid_test = False

    for spec in _TEST_PATTERNS:
        m = spec["regex"].search(segment)
        if not m:
            continue

        test_name = spec["name"]
        after_test = segment[m.end():]
        years = [int(y) for y in _YEAR_RE.findall(segment)]
        year_set = {str(y) for y in years}

        # Extract candidate numeric scores after the test keyword (excluding 4-digit years)
        candidate_nums: List[float] = []
        for num_str in _NUMBER_RE.findall(after_test):
            if num_str in year_set or (len(num_str) == 4 and num_str.startswith(("19", "20"))):
                continue
            try:
                candidate_nums.append(float(num_str))
            except ValueError:
                pass

        if not candidate_nums:
            flags.append(
                {
                    "kind": "unverifiable_test",
                    "severity": "warning",
                    "matched_text": segment,
                    "message": f"{test_name} is mentioned without a numeric score.",
                    "example_rewrite": f"English — CEFR C1 ({test_name} {spec['sample_score']}, {reference_year})",
                }
            )
            continue

        score_val = candidate_nums[0]
        if score_val < spec["min_score"] or score_val > spec["max_score"]:
            flags.append(
                {
                    "kind": "unverifiable_test",
                    "severity": "warning",
                    "matched_text": segment,
                    "message": (
                        f"{test_name} score '{score_val:g}' is outside the valid scale "
                        f"({spec['min_score']:g}-{spec['max_score']:g})."
                    ),
                    "example_rewrite": f"English — CEFR C1 ({test_name} {spec['sample_score']}, {reference_year})",
                }
            )
            continue

        if not years:
            flags.append(
                {
                    "kind": "unverifiable_test",
                    "severity": "warning",
                    "matched_text": segment,
                    "message": f"{test_name} {score_val:g} is missing the test year, so recruiters cannot tell whether the score is current.",
                    "example_rewrite": f"English — CEFR C1 ({test_name} {score_val:g}, {reference_year})",
                }
            )
            has_valid_test = True
            continue

        test_year = max(years)
        if test_year > reference_year + 1:
            flags.append(
                {
                    "kind": "unverifiable_test",
                    "severity": "warning",
                    "matched_text": segment,
                    "message": f"{test_name} year '{test_year}' is in the future relative to {reference_year}.",
                    "example_rewrite": f"English — CEFR C1 ({test_name} {score_val:g}, {reference_year})",
                }
            )
            has_valid_test = True
            continue

        if (reference_year - test_year) > spec["validity_years"]:
            flags.append(
                {
                    "kind": "expired_test",
                    "severity": "warning",
                    "matched_text": segment,
                    "message": (
                        f"{test_name} {score_val:g} ({test_year}) is over {spec['validity_years']} years old "
                        f"and likely expired; note expiry or refresh with a recent CEFR/test result."
                    ),
                    "example_rewrite": f"English — CEFR C1 ({test_name} {score_val:g}, {test_year} - expired; re-taking or listing CEFR C1)",
                }
            )
            has_valid_test = True
            continue

        has_valid_test = True

    return flags, has_valid_test


def check_language_proficiency(
    resume_text: str,
    *,
    reference_year: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Checks resume languages section & English test claims deterministically.
    Returns structured flags with copyable example rewrites.
    """
    ref_year = reference_year if reference_year is not None else utc_now().year
    section_lines = extract_languages_section(resume_text)

    if not section_lines:
        return {
            "section_detected": False,
            "entries_checked": 0,
            "passed": True,
            "flag_count": 0,
            "flags": [],
            "copyable_rewrites": [],
            "recommended_format": RECOMMENDED_FORMAT_GUIDE,
            "recommended_section_template": (
                "LANGUAGES & TEST SCORES\n"
                f"English — CEFR C1 (IELTS 7.5, {ref_year})\n"
                "Hindi — Native"
            ),
        }

    flags: List[Dict[str, Any]] = []
    segments: List[str] = []
    for line in section_lines:
        segments.extend(_split_language_segments(line))

    for seg in segments:
        test_flags, has_valid_test = _analyze_test_mentions(seg, reference_year=ref_year)
        flags.extend(test_flags)

        has_scale = _has_verified_scale(seg) or _NATIVE_RE.search(seg) is not None or has_valid_test
        if has_scale:
            continue

        vague_match = _VAGUE_WORDS_RE.search(seg)
        lang_name = _guess_language_name(seg)
        if vague_match:
            word = vague_match.group(0)
            suggested_level = "C1" if word.lower() in ("fluent", "fluency", "advanced", "excellent", "proficient", "expert") else "B2"
            rewrite = (
                f"{lang_name} — CEFR {suggested_level} (IELTS 7.5, {ref_year})"
                if lang_name.lower() == "english"
                else f"{lang_name} — CEFR {suggested_level}"
            )
            flags.append(
                {
                    "kind": "vague_proficiency",
                    "severity": "warning",
                    "matched_text": seg,
                    "message": (
                        f"'{word}' is subjective without a proficiency scale or standardized test score."
                    ),
                    "example_rewrite": rewrite,
                }
            )
        elif not test_flags:
            rewrite = (
                f"{lang_name} — CEFR C1 (IELTS 7.5, {ref_year})"
                if lang_name.lower() == "english"
                else f"{lang_name} — Native (or CEFR B2)"
            )
            flags.append(
                {
                    "kind": "missing_scale",
                    "severity": "info",
                    "matched_text": seg,
                    "message": (
                        f"Language '{seg}' has no CEFR level, Native designation, or test score + year."
                    ),
                    "example_rewrite": rewrite,
                }
            )

    copyable_rewrites: List[str] = []
    for flag in flags:
        rw = flag["example_rewrite"]
        if rw not in copyable_rewrites:
            copyable_rewrites.append(rw)

    return {
        "section_detected": True,
        "entries_checked": len(segments),
        "passed": len(flags) == 0,
        "flag_count": len(flags),
        "flags": flags,
        "copyable_rewrites": copyable_rewrites,
        "recommended_format": RECOMMENDED_FORMAT_GUIDE,
        "recommended_section_template": (
            "LANGUAGES & TEST SCORES\n"
            f"English — CEFR C1 (IELTS 7.5, {ref_year})\n"
            "Hindi — Native"
        ),
    }
