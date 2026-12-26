"""
Job-Description-Targeted Mock Interview Service (#987)
======================================================
Allows students to paste a job description (or pick a saved JD) on the
interview start screen and generate 8 to 10 tailored Technical and Behavioral
questions mapped explicitly to the JD's responsibilities and required skills.

Safety & Quality Guarantees:
1. Rejects overly long or empty JD inputs cleanly before any AI call (`MAX_JD_LENGTH = 6000`).
2. Strips personal contact details (emails, phone numbers, addresses, gov IDs,
   personal profile links, and named recruiter/contact lines) before calling
   the AI model.
3. Each generated question explicitly states which JD requirement it targets.
4. Keeps existing mock interview scoring criteria completely unchanged.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from utils.prompt_security import (
    encapsulate_untrusted_input,
    sanitize_untrusted_text,
)
from utils.resume_pii_service import REDACTION_TOKENS, pii_service

logger = logging.getLogger(__name__)

MIN_JD_LENGTH = 20
MAX_JD_LENGTH = 6000
MIN_JD_QUESTIONS = 8
MAX_JD_QUESTIONS = 10
DEFAULT_JD_QUESTIONS = 8

_LINKEDIN_GITHUB_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in|github\.com)/[^\s,;)>\"']+",
    re.IGNORECASE,
)
_PHONE_EXTRA_RE = re.compile(
    r"(?:\+?\d{1,3}[\s.-]?)?\d{5}[\s.-]\d{5}\b|(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b"
)
_PERSONAL_CONTACT_LINE_RE = re.compile(
    r"(?im)^\s*(?:contact(?:\s+person|\s+name|\s+details)?|recruiter(?:\s+name)?|hr(?:\s+name|\s+contact)?|hiring\s+manager|point\s+of\s+contact|poc|whatsapp|telegram)\s*[:\-–—]\s*[^\n]+$",
)
_CONTACT_EMAIL_OR_CALL_RE = re.compile(
    r"(?i)\b(?:reach\s+out\s+to|contact|send\s+(?:your\s+)?cv\s+to|email\s+to|call)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\b"
)


class JDInterviewError(Exception):
    """Raised when JD validation, length bounds, or generation inputs fail."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def validate_jd_text(raw_jd: Any) -> str:
    """Validates presence and strict character length limits on pasted/saved JDs."""
    text = str(raw_jd or "").strip()
    if len(text) < MIN_JD_LENGTH:
        raise JDInterviewError(
            f"Please provide a job description of at least {MIN_JD_LENGTH} characters.",
            status_code=400,
        )
    if len(text) > MAX_JD_LENGTH:
        raise JDInterviewError(
            f"Job description is too long ({len(text)} characters). Maximum allowed length is {MAX_JD_LENGTH} characters.",
            status_code=400,
        )
    return text


def normalize_question_count(raw_count: Any) -> int:
    try:
        count = int(raw_count if raw_count is not None else DEFAULT_JD_QUESTIONS)
    except (TypeError, ValueError) as exc:
        raise JDInterviewError(
            f"Question count must be between {MIN_JD_QUESTIONS} and {MAX_JD_QUESTIONS}.",
            status_code=400,
        ) from exc
    if count < MIN_JD_QUESTIONS or count > MAX_JD_QUESTIONS:
        raise JDInterviewError(
            f"Question count must be between {MIN_JD_QUESTIONS} and {MAX_JD_QUESTIONS}.",
            status_code=400,
        )
    return count


def strip_jd_personal_details(jd_text: str) -> Tuple[str, Dict[str, Any]]:
    """
    Removes personal contact details and injection patterns from JD text before
    it is dispatched to any AI model.
    """
    pii_res = pii_service.redact_pii(
        jd_text,
        redact_emails=True,
        redact_phones=True,
        redact_gov_ids=True,
        redact_addresses=True,
    )
    cleaned = pii_res["redacted_text"]
    counts = dict(pii_res.get("redaction_counts") or {})
    counts.setdefault("urls", 0)
    counts.setdefault("contact_lines", 0)

    cleaned, phone_extra_subs = _PHONE_EXTRA_RE.subn(REDACTION_TOKENS["phone"], cleaned)
    counts["phones"] = counts.get("phones", 0) + phone_extra_subs

    cleaned, url_subs = _LINKEDIN_GITHUB_URL_RE.subn(REDACTION_TOKENS["url"], cleaned)
    counts["urls"] += url_subs

    cleaned, line_subs = _PERSONAL_CONTACT_LINE_RE.subn("[REDACTED_CONTACT]", cleaned)
    counts["contact_lines"] += line_subs

    cleaned, call_subs = _CONTACT_EMAIL_OR_CALL_RE.subn("contact [REDACTED_CONTACT]", cleaned)
    counts["contact_lines"] += call_subs

    cleaned = sanitize_untrusted_text(cleaned, max_length=MAX_JD_LENGTH)
    total_redacted = sum(counts.values())
    return cleaned, {
        "total_redactions": total_redacted,
        "redaction_counts": counts,
    }


def extract_jd_requirements(sanitized_jd: str) -> List[Dict[str, str]]:
    """
    Extracts concise responsibility and required-skill targets from a sanitized
    job description so every question maps back to concrete JD items.
    """
    requirements: List[Dict[str, str]] = []
    seen: set[str] = set()
    current_category = "Responsibility"

    for raw_line in sanitized_jd.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()

        if any(hdr in low for hdr in ("required skill", "qualifications", "must have", "tech stack", "skills")):
            current_category = "Required Skill"
        elif any(hdr in low for hdr in ("responsibilit", "what you'll do", "role overview", "day to day")):
            current_category = "Responsibility"

        if line.startswith("[REDACTED_") and line.endswith("]"):
            continue

        cleaned_bullet = re.sub(r"^[\-\*\u2022•\d.)]+\s*", "", line).strip()
        if len(cleaned_bullet) < 8 or len(cleaned_bullet) > 160:
            continue
        if cleaned_bullet.endswith(":") and len(cleaned_bullet.split()) <= 4:
            continue

        # Categorize line more specifically when keywords clearly indicate skill vs responsibility
        cat = current_category
        if any(k in cleaned_bullet.lower() for k in ("proficiency", "experience with", "knowledge of", "strong in", "skills:")):
            cat = "Required Skill"

        norm_key = cleaned_bullet.lower()
        if norm_key not in seen:
            seen.add(norm_key)
            requirements.append({"requirement": cleaned_bullet, "category": cat})

    if not requirements:
        # Fallback: split on sentences or commas
        for chunk in re.split(r"[.\n;]+", sanitized_jd):
            cand = chunk.strip()
            if 12 <= len(cand) <= 140 and cand.lower() not in seen:
                seen.add(cand.lower())
                requirements.append({"requirement": cand, "category": "Required Skill"})
            if len(requirements) >= 10:
                break

    if not requirements:
        requirements.append(
            {
                "requirement": "Core responsibilities and technical requirements listed in the role",
                "category": "Responsibility",
            }
        )
    return requirements[:12]


def _default_ai_json_generator(prompt: str, temperature: float = 0.3) -> Any:
    from utils.gemini import generate_json_response

    return generate_json_response(prompt=prompt, temperature=temperature)


def _normalize_ai_questions(
    raw_ai: Any,
    requirements: List[Dict[str, str]],
    target_count: int,
    difficulty: str,
) -> List[Dict[str, Any]]:
    raw_list: List[Any] = []
    if isinstance(raw_ai, dict):
        raw_list = raw_ai.get("questions") or raw_ai.get("items") or []
    elif isinstance(raw_ai, list):
        raw_list = raw_ai

    normalized: List[Dict[str, Any]] = []
    seen_q: set[str] = set()
    req_count = len(requirements)

    for idx, item in enumerate(raw_list):
        if len(normalized) >= target_count:
            break
        if isinstance(item, str):
            q_text = item.strip()
            q_type = "Behavioral" if idx % 3 == 2 else "Technical"
            target_req = requirements[idx % req_count]["requirement"]
            req_cat = requirements[idx % req_count]["category"]
        elif isinstance(item, dict):
            q_text = str(item.get("question") or "").strip()
            raw_type = str(item.get("type") or "").strip().lower()
            q_type = "Behavioral" if raw_type in ("behavioral", "behavioural") else "Technical"
            target_req = str(item.get("target_requirement") or "").strip() or requirements[idx % req_count]["requirement"]
            req_cat = str(item.get("requirement_category") or "").strip() or requirements[idx % req_count]["category"]
        else:
            continue

        if not q_text or q_text.lower() in seen_q:
            continue
        seen_q.add(q_text.lower())

        normalized.append(
            {
                "index": len(normalized),
                "type": q_type,
                "is_behavioral": q_type == "Behavioral",
                "difficulty": difficulty,
                "question": q_text,
                "target_requirement": target_req[:160],
                "requirement_category": req_cat[:40],
                "jd_mode": True,
            }
        )

    # Top up deterministically up to target_count ensuring mix of Technical + Behavioral
    behav_count = sum(1 for q in normalized if q["type"] == "Behavioral")
    tech_count = sum(1 for q in normalized if q["type"] == "Technical")

    fallback_idx = 0
    while len(normalized) < target_count:
        req = requirements[fallback_idx % req_count]
        req_text = req["requirement"]
        req_cat = req["category"]

        # Guarantee at least 3 technical and 2-3 behavioral questions
        if behav_count < 3 and (tech_count >= 5 or fallback_idx % 3 == 2):
            q_type = "Behavioral"
            q_text = (
                f"Tell me about a time you took ownership of work closely related to '{req_text}' — "
                "what challenges came up and how did you handle tradeoffs?"
            )
            behav_count += 1
        else:
            q_type = "Technical"
            q_text = (
                f"Walk through your practical technical approach, edge cases, and design choices for the JD requirement: '{req_text}'."
            )
            tech_count += 1

        fallback_idx += 1
        if q_text.lower() in seen_q:
            q_text = f"{q_text} (Scenario #{fallback_idx})"
        seen_q.add(q_text.lower())
        normalized.append(
            {
                "index": len(normalized),
                "type": q_type,
                "is_behavioral": q_type == "Behavioral",
                "difficulty": difficulty,
                "question": q_text,
                "target_requirement": req_text[:160],
                "requirement_category": req_cat[:40],
                "jd_mode": True,
            }
        )

    # Re-index sequentially
    for i, q in enumerate(normalized):
        q["index"] = i
    return normalized


def generate_jd_interview_questions(
    *,
    job_description: str,
    role_title: str = "",
    company_name: str = "",
    question_count: Any = DEFAULT_JD_QUESTIONS,
    difficulty: str = "Intermediate",
    ai_generator: Optional[Callable[[str], Any]] = None,
) -> Dict[str, Any]:
    """
    Validates JD bounds, strips PII/contact info, invokes the AI generator (with
    deterministic fallback if needed), and returns 8-10 mixed Technical and
    Behavioral questions linked to concrete JD requirements.
    """
    validated_jd = validate_jd_text(job_description)
    count = normalize_question_count(question_count)

    sanitized_jd, redaction_summary = strip_jd_personal_details(validated_jd)
    requirements = extract_jd_requirements(sanitized_jd)

    safe_role = sanitize_untrusted_text(role_title or "Target Role", max_length=100)
    safe_company = sanitize_untrusted_text(company_name or "Target Company", max_length=100)
    enclosed_jd = encapsulate_untrusted_input(sanitized_jd, document_type="job_description")

    prompt = (
        f"You are preparing a realistic {difficulty}-level mock interview for the role '{safe_role}' at '{safe_company}'.\n"
        f"Generate exactly {count} interview questions based ONLY on the responsibilities and required skills inside the sanitized job description below.\n"
        f"Include a balanced mix of Technical and Behavioral questions (roughly 60% Technical, 40% Behavioral).\n"
        "Return strict JSON matching:\n"
        '{"questions": [{"type": "Technical" | "Behavioral", "target_requirement": "<specific JD requirement>", "requirement_category": "Required Skill" | "Responsibility", "question": "<interview question>"}]}\n\n'
        "Extracted Requirements Summary:\n"
        + "\n".join(f"- [{r['category']}] {r['requirement']}" for r in requirements)
        + f"\n\n{enclosed_jd}\n"
    )

    caller = ai_generator or _default_ai_json_generator
    raw_ai: Any = None
    used_fallback = False
    try:
        raw_ai = caller(prompt)
        if isinstance(raw_ai, str):
            raw_ai = json.loads(raw_ai)
    except Exception as exc:
        logger.warning(f"JD interview question generation fell back to deterministic mode: {exc}")
        raw_ai = None
        used_fallback = True

    questions = _normalize_ai_questions(raw_ai, requirements, count, difficulty)
    if raw_ai is None:
        used_fallback = True

    return {
        "questions": questions,
        "question_count": len(questions),
        "extracted_requirements": requirements,
        "redaction_summary": redaction_summary,
        "used_fallback": used_fallback,
        "prompt_length": len(prompt),
    }
