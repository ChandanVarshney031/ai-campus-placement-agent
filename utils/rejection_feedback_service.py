from __future__ import annotations

import re
from typing import Any, Dict, List


class RejectionFeedbackError(Exception):
    """Raised when post-rejection feedback email inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


ROUND_OPTIONS: Dict[str, str] = {
    "screening": "Recruiter / Resume Screening",
    "online_assessment": "Online Assessment / Coding Test",
    "technical_round_1": "Technical Interview (Round 1)",
    "technical_round_2": "Technical / System Design Interview (Round 2+)",
    "final_loop": "Final / Hiring Manager Interview Loop",
    "hr_round": "HR / Culture Fit Discussion",
}

TONES: Dict[str, Dict[str, str]] = {
    "gracious_humble": {
        "label": "Gracious & Growth-Focused",
        "salutation": "Dear {recipient},",
        "signoff": "Warm regards,",
    },
    "concise_neutral": {
        "label": "Concise & Brief",
        "salutation": "Hi {recipient},",
        "signoff": "Best regards,",
    },
}

GUIDANCE: Dict[str, Any] = {
    "reply_not_guaranteed": {
        "headline": "A Reply Is Not Guaranteed",
        "summary": (
            "Many companies prohibit sharing individual evaluation notes due to HR policy, legal guidelines, "
            "or high hiring volume. Getting no reply is completely normal and not a reflection on you. "
            "Send one polite note—never push or send repeated follow-ups if they cannot respond."
        ),
    },
    "when_to_send": [
        {
            "window": "Wait 24–48 hours first",
            "detail": (
                "Give yourself a day after receiving the rejection so your message sounds calm, grateful, "
                "and forward-looking rather than rushed or emotional."
            ),
        },
        {
            "window": "Send within 3–5 business days",
            "detail": (
                "Reach out during normal weekday working hours while your interview round is still fresh "
                "in the recruiter's or interviewer's memory."
            ),
        },
        {
            "window": "One ask only — no chasing",
            "detail": (
                "If you do not receive a response after sending this single request, move forward graciously "
                "to your next applications."
            ),
        },
    ],
    "tone_guidance": [
        "Accept the outcome upfront without debating scores, questioning fairness, or asking to reconsider.",
        "Keep your email short (under 150 words) and ask for just one or two pointers to work on.",
        "Explicitly say you understand if policy prevents them from sharing detailed feedback.",
        "Send the recruiter version to your HR/talent contact and the interviewer version only if you already spoke with or thanked that interviewer directly.",
    ],
}

_ARGUMENTATIVE_PATTERNS: List[re.Pattern[str]] = [
    re.compile(
        r"\b(?:unfair|biased|rigged|discriminat\w*|incompetent|clueless|unqualified)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:wrong\s+decision|made\s+a\s+mistake|bad\s+decision|reconsider\s+(?:the\s+|my\s+)?rejection|appeal\s+this)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:you\s+missed|you\s+ignored|you\s+didn'?t\s+(?:even\s+)?(?:read|look|listen|understand)|why\s+did\s+you\s+reject)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:i\s+deserve|should\s+have\s+passed|clearly\s+better\s+than)\b",
        re.IGNORECASE,
    ),
]


def contains_argumentative_or_accusing_language(text: str) -> bool:
    """Return True if text accuses, blames, or argues with an interview decision."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _ARGUMENTATIVE_PATTERNS)


def get_rejection_feedback_guidance() -> Dict[str, Any]:
    """Return curated tone, timing, and reply-expectation guidance."""
    return {
        **GUIDANCE,
        "round_options": dict(ROUND_OPTIONS),
        "tones": {k: {"label": v["label"]} for k, v in TONES.items()},
    }


def _resolve_round_label(payload: Dict[str, Any]) -> str:
    custom_round = str(payload.get("round") or "").strip()
    round_key = str(payload.get("round_key") or "").strip().lower()
    if custom_round:
        return ROUND_OPTIONS.get(custom_round.lower(), custom_round)
    if round_key and round_key in ROUND_OPTIONS:
        return ROUND_OPTIONS[round_key]
    return ""


def _build_draft_payload(subject: str, body: str, audience: str, title: str) -> Dict[str, Any]:
    word_count = len([w for w in body.split() if w])
    return {
        "audience": audience,
        "title": title,
        "subject": subject,
        "body": body,
        "word_count": word_count,
    }


def generate_rejection_feedback_drafts(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generate polite, non-argumentative post-rejection feedback request drafts for:
      1. Recruiter / Talent team
      2. Interviewer

    Guarantees both versions are generated from the entered fields and never accuse
    or argue with the hiring decision.
    """
    if not isinstance(payload, dict):
        raise RejectionFeedbackError("Invalid feedback request payload.")

    company = str(payload.get("company") or "").strip()
    if not company:
        raise RejectionFeedbackError("Company name is required.")

    role = str(payload.get("role") or "").strip()
    if not role:
        raise RejectionFeedbackError("Role title is required.")

    round_label = _resolve_round_label(payload)
    if not round_label:
        raise RejectionFeedbackError("Interview round is required.")

    discussion_topic = str(payload.get("discussion_topic") or "").strip()

    for field_label, val in (
        ("round", round_label),
        ("discussion topic", discussion_topic),
    ):
        if contains_argumentative_or_accusing_language(val):
            raise RejectionFeedbackError(
                f"Your {field_label} contains phrasing that argues with or accuses the hiring team. "
                "Keep the message gracious and focused purely on learning."
            )

    student_name = str(payload.get("student_name") or "").strip() or "[Your Name]"
    recruiter_name = str(payload.get("recruiter_name") or "").strip() or "Hiring Team"
    interviewer_name = str(payload.get("interviewer_name") or "").strip() or "Interviewer"

    tone_key = str(payload.get("tone") or "gracious_humble").strip().lower()
    if tone_key not in TONES:
        tone_key = "gracious_humble"
    tone_cfg = TONES[tone_key]

    topic_clause = (
        f" (especially around {discussion_topic})" if discussion_topic else ""
    )

    recruiter_subject = f"Thank you & quick feedback request – {role} ({company})"
    recruiter_body = "\n\n".join(
        [
            tone_cfg["salutation"].format(recipient=recruiter_name),
            (
                f"Thank you for updating me regarding the {role} role at {company} and for "
                f"coordinating the {round_label}. While I am sorry not to be moving forward this time, "
                "I sincerely appreciate the time you and the team invested."
            ),
            (
                f"As I continue preparing for upcoming roles, I would be grateful for any brief, "
                f"high-level feedback you are able to share from my {round_label}{topic_clause}—"
                "even one skill or interview area to focus on would be genuinely helpful. "
                "I completely understand if company policy or your schedule prevents sharing individual notes."
            ),
            "Thank you again for your time, and I wish you and the team all the best.",
            f"{tone_cfg['signoff']}\n{student_name}",
        ]
    )

    interviewer_subject = f"Thank you for speaking with me – {role} at {company}"
    interviewer_body = "\n\n".join(
        [
            tone_cfg["salutation"].format(recipient=interviewer_name),
            (
                f"Thank you very much for taking the time to speak with me during the {round_label} "
                f"for the {role} position at {company}. I genuinely enjoyed learning about your team's work"
                f"{topic_clause}."
            ),
            (
                "I understand the team decided to move forward with other candidates, and I respect that "
                "decision. If you happen to have a spare moment, I would deeply value one or two short "
                "pointers on where I can strengthen my technical depth or communication for future interviews. "
                "Please feel no pressure to reply if your policy or workload does not allow it."
            ),
            "Thank you again for the conversation and your guidance.",
            f"{tone_cfg['signoff']}\n{student_name}",
        ]
    )

    for text in (recruiter_subject, recruiter_body, interviewer_subject, interviewer_body):
        if contains_argumentative_or_accusing_language(text):
            raise RejectionFeedbackError(
                "Generated draft failed non-accusatory safety check.",
                status_code=500,
            )

    return {
        "company": company,
        "role": role,
        "round_label": round_label,
        "tone": tone_key,
        "tone_label": tone_cfg["label"],
        "accuses_or_argues": False,
        "reply_not_guaranteed": True,
        "recruiter_version": _build_draft_payload(
            subject=recruiter_subject,
            body=recruiter_body,
            audience="recruiter",
            title="Version 1: For the Recruiter / Talent Team",
        ),
        "interviewer_version": _build_draft_payload(
            subject=interviewer_subject,
            body=interviewer_body,
            audience="interviewer",
            title="Version 2: For the Interviewer",
        ),
    }
