from __future__ import annotations

from datetime import date, datetime
import re
from typing import Any, Dict, List, Optional


class OfferExtensionError(Exception):
    """Raised when offer deadline extension draft inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


EXTENSION_LENGTH_TIPS: List[Dict[str, str]] = [
    {
        "id": "standard",
        "window_label": "3–5 business days",
        "recommended_for": "Reviewing compensation, benefits, or family logistics",
        "summary": (
            "The safest and most commonly approved extension window. Recruiters can usually "
            "approve 3–5 business days quickly when you give a specific date."
        ),
    },
    {
        "id": "one_week",
        "window_label": "5–7 business days (1 week)",
        "recommended_for": "Wrapping up late-stage or final interview loops",
        "summary": (
            "Standard during busy campus placement seasons when another final round is about to wrap up. "
            "Keep your explanation focused on making an informed, wholehearted decision."
        ),
    },
    {
        "id": "two_weeks",
        "window_label": "Up to 2 weeks (upper realistic limit)",
        "recommended_for": "Scheduled semester exams, relocation checks, or pending timelines",
        "summary": (
            "Most teams hesitate beyond two weeks unless there is a clear academic or logistics milestone. "
            "If you need longer, ask to discuss your situation directly rather than sending an open-ended ask."
        ),
    },
    {
        "id": "lead_time",
        "window_label": "Ask 2–3 business days before expiry",
        "recommended_for": "Timing your extension email",
        "summary": (
            "Send your request as early as possible—ideally 2–3 business days before the current deadline—"
            "so the recruiter has time to align with the hiring manager."
        ),
    },
]

WHAT_NOT_TO_SAY: List[Dict[str, str]] = [
    {
        "title": "Never promise or guarantee acceptance",
        "avoid_example": "\"If you extend until Friday, I promise I will definitely accept.\"",
        "why_it_hurts": (
            "Making a binding verbal promise that you might later reverse damages trust with recruiters "
            "and your campus placement cell."
        ),
        "better_alternative": (
            "Express genuine enthusiasm for the role and ask for time so you can decide thoughtfully."
        ),
    },
    {
        "title": "Avoid naming competing companies or starting a bidding war",
        "avoid_example": "\"Company X is interviewing me and pays more, so I need to wait.\"",
        "why_it_hurts": (
            "Dropping competitor names too early sounds transactional and can make the team feel like a backup."
        ),
        "better_alternative": (
            "Reference 'completing pre-scheduled final conversations' without naming specific companies."
        ),
    },
    {
        "title": "Do not ask for an open-ended extension",
        "avoid_example": "\"Could you give me some extra time to decide?\"",
        "why_it_hurts": (
            "Open-ended requests force the recruiter to chase you for a timeline and are harder to approve."
        ),
        "better_alternative": "Always propose a concrete new date (for example, Friday, May 22).",
    },
    {
        "title": "Do not wait until the deadline day",
        "avoid_example": "Emailing two hours before the offer expires.",
        "why_it_hurts": (
            "Hiring managers may be unavailable on short notice, leaving little room for sign-off."
        ),
        "better_alternative": "Reach out at least 2–3 business days ahead of your deadline.",
    },
]

DO_CHECKLIST: List[str] = [
    "Thank the recruiter and team warmly before making any ask.",
    "Propose one specific new decision date (not vague phrasing like 'a few more days').",
    "Share an optional, brief reason only if it adds helpful context.",
    "Compare offers side-by-side first so you know what decision criteria matter most.",
    "Never promise acceptance in writing while you are still deciding.",
]

REASON_OPTIONS: Dict[str, Dict[str, Any]] = {
    "none": {
        "label": "No specific reason (optional — keep brief & neutral)",
        "sentence": "",
    },
    "ongoing_processes": {
        "label": "Completing pre-scheduled interviews to decide thoughtfully",
        "sentence": (
            "I am currently wrapping up a few pre-scheduled final conversations and want to review all "
            "options carefully before making a long-term commitment."
        ),
    },
    "family_relocation": {
        "label": "Discussing offer terms and relocation with family",
        "sentence": (
            "I would like a little more time to carefully review the compensation and relocation details "
            "with my family before giving my final response."
        ),
    },
    "academic_commitments": {
        "label": "Academic exams or project submission schedule",
        "sentence": (
            "With upcoming academic assessments and project deadlines this week, a brief extension would "
            "allow me to review the offer details with full focus."
        ),
    },
    "custom": {
        "label": "Custom brief reason",
        "sentence": "",
    },
}

TONES: Dict[str, Dict[str, str]] = {
    "warm_professional": {
        "label": "Warm & Professional",
        "salutation": "Dear {recipient},",
        "signoff": "Warm regards,",
    },
    "concise_direct": {
        "label": "Concise & Direct",
        "salutation": "Hi {recipient},",
        "signoff": "Best regards,",
    },
}

_PROMISE_PATTERNS: List[re.Pattern[str]] = [
    re.compile(
        r"\b(?:i|we)\s+(?:will|shall|promise|guarantee|commit|pledge|assure\s+you)"
        r"(?:\s+that\s+(?:i|we)(?:\s+will)?)?"
        r"(?:\s+(?:definitely|certainly|surely|absolutely|100%))?"
        r"(?:\s+to)?\s+(?:accept|sign|join)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:promise|guarantee|commitment)\s+(?:to\s+|of\s+)?(?:accept|acceptance|sign|signing|join)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bdefinitely\s+(?:accept|sign|join)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\byou\s+have\s+my\s+word\b",
        re.IGNORECASE,
    ),
]


def contains_acceptance_promise(text: str) -> bool:
    """Return True if text contains wording that promises or guarantees offer acceptance."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _PROMISE_PATTERNS)


def _parse_iso_date(raw: str) -> Optional[date]:
    cleaned = (raw or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return None
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").date()
    except ValueError:
        return None


def format_readable_date(raw: str) -> str:
    """Format an ISO YYYY-MM-DD date nicely (e.g. May 22, 2026) or return trimmed text."""
    cleaned = (raw or "").strip()
    parsed = _parse_iso_date(cleaned)
    if parsed is None:
        return cleaned
    return parsed.strftime("%B %-d, %Y") if hasattr(parsed, "strftime") else parsed.isoformat()


def assess_extension_window(days: Optional[int]) -> Dict[str, Any]:
    """Classify the requested extension duration against placement norms."""
    if days is None:
        return {
            "days": None,
            "level": "info",
            "label": "Specific new date included",
            "note": (
                "Most recruiters comfortably approve 3–7 business days when given a concrete calendar date."
            ),
        }
    if days <= 7:
        return {
            "days": days,
            "level": "ideal",
            "label": f"{days}-day extension (standard & reasonable)",
            "note": (
                "Requests of up to one week are routine and widely considered reasonable."
            ),
        }
    if days <= 14:
        return {
            "days": days,
            "level": "moderate",
            "label": f"{days}-day extension (moderate — up to 2 weeks)",
            "note": (
                "Extensions between 1 and 2 weeks are often workable when paired with a brief, factual reason."
            ),
        }
    return {
        "days": days,
        "level": "caution",
        "label": f"{days}-day extension (longer than typical 2-week window)",
        "note": (
            "Extensions beyond two weeks may be harder to approve; consider requesting 5–7 business days "
            "or confirming whether an interim check-in works."
        ),
    }


def get_offer_extension_guidance() -> Dict[str, Any]:
    """Return structured tips, what-not-to-say guidance, checklist, reasons, and tones."""
    return {
        "extension_tips": EXTENSION_LENGTH_TIPS,
        "what_not_to_say": WHAT_NOT_TO_SAY,
        "do_checklist": DO_CHECKLIST,
        "reason_options": {
            key: {"label": cfg["label"], "sentence": cfg["sentence"]}
            for key, cfg in REASON_OPTIONS.items()
        },
        "tones": {
            key: {"label": cfg["label"]}
            for key, cfg in TONES.items()
        },
        "comparison_links": [
            {"label": "Offer Decision Matrix", "url": "/offer-matrix"},
            {"label": "Compare Offers Breakdown", "url": "/offers/compare"},
        ],
    }


def generate_offer_extension_draft(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generate an editable, polite offer decision deadline extension email draft.

    Guarantees that:
      - The draft contains the proposed new decision date and an explicit thank-you.
      - Optional reason text never leaks promises of acceptance.
    """
    if not isinstance(payload, dict):
        raise OfferExtensionError("Invalid offer extension request payload.")

    company = str(payload.get("company") or "").strip()
    if not company:
        raise OfferExtensionError("Company name is required.")

    role = str(payload.get("role") or "").strip()
    if not role:
        raise OfferExtensionError("Role title is required.")

    raw_proposed_date = str(payload.get("proposed_new_date") or "").strip()
    if not raw_proposed_date:
        raise OfferExtensionError("Proposed new decision date is required.")

    raw_current_deadline = str(payload.get("current_deadline") or "").strip()

    parsed_new = _parse_iso_date(raw_proposed_date)
    parsed_current = _parse_iso_date(raw_current_deadline)

    requested_days: Optional[int] = None
    if parsed_new and parsed_current:
        if parsed_new <= parsed_current:
            raise OfferExtensionError(
                "Proposed new decision date must be after the current offer deadline."
            )
        requested_days = (parsed_new - parsed_current).days

    proposed_date_display = format_readable_date(raw_proposed_date)
    current_deadline_display = (
        format_readable_date(raw_current_deadline) if raw_current_deadline else ""
    )

    student_name = str(payload.get("student_name") or "").strip() or "[Your Name]"
    recipient_raw = str(payload.get("recipient_name") or "").strip()
    recipient = recipient_raw if recipient_raw else "Hiring Team"

    tone_key = str(payload.get("tone") or "warm_professional").strip().lower()
    if tone_key not in TONES:
        tone_key = "warm_professional"
    tone_cfg = TONES[tone_key]

    reason_key = str(payload.get("reason_key") or "none").strip().lower()
    if reason_key not in REASON_OPTIONS:
        reason_key = "none"

    custom_reason = str(payload.get("custom_reason") or "").strip()
    if contains_acceptance_promise(custom_reason):
        raise OfferExtensionError(
            "Do not promise or guarantee offer acceptance in your extension reason; "
            "keep the message enthusiastic yet uncommitted while you decide."
        )

    if reason_key == "custom":
        reason_sentence = custom_reason
        if reason_sentence and reason_sentence[-1] not in ".!?":
            reason_sentence += "."
    else:
        reason_sentence = REASON_OPTIONS[reason_key]["sentence"]

    salutation = tone_cfg["salutation"].format(recipient=recipient)
    signoff = tone_cfg["signoff"]

    if current_deadline_display:
        ask_sentence = (
            f"My current response deadline is {current_deadline_display}, and I would like to "
            f"respectfully ask if it would be possible to extend my decision deadline to "
            f"{proposed_date_display}."
        )
    else:
        ask_sentence = (
            f"I would like to respectfully ask if it would be possible to extend my offer "
            f"decision deadline to {proposed_date_display}."
        )

    paragraphs: List[str] = [
        salutation,
        (
            f"Thank you very much for extending the offer for the {role} position at {company}. "
            "I sincerely appreciate the time you and the team spent speaking with me, and I am "
            "genuinely enthusiastic about the role and the work your team is doing."
        ),
    ]

    middle_parts = [ask_sentence]
    if reason_sentence:
        middle_parts.append(reason_sentence)
    paragraphs.append(" ".join(middle_parts))

    paragraphs.append(
        f"I want to ensure I give this opportunity careful consideration so that I can make a "
        f"thoughtful, confident decision. Please let me know if {proposed_date_display} works for "
        f"your hiring timeline. Thank you again for your time, flexibility, and consideration."
    )
    paragraphs.append(f"{signoff}\n{student_name}")

    subject = f"Offer Decision Deadline Extension Request – {role} ({company})"
    body = "\n\n".join(paragraphs)

    if contains_acceptance_promise(subject) or contains_acceptance_promise(body):
        raise OfferExtensionError(
            "Generated draft violated non-commitment safety check.",
            status_code=500,
        )

    assessment = assess_extension_window(requested_days)
    word_count = len([w for w in body.split() if w])

    return {
        "subject": subject,
        "body": body,
        "company": company,
        "role": role,
        "proposed_new_date": raw_proposed_date,
        "proposed_new_date_display": proposed_date_display,
        "current_deadline": raw_current_deadline,
        "current_deadline_display": current_deadline_display,
        "reason_key": reason_key,
        "tone": tone_key,
        "extension_assessment": assessment,
        "promises_acceptance": False,
        "word_count": word_count,
    }
