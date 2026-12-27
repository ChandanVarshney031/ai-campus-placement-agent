"""
Job Offer Scam & Phishing Risk Checker (#1939).

Runs a deterministic, zero-AI rule checklist against pasted job postings or
WhatsApp/Telegram recruitment messages:
- Upfront fees / registration deposits
- Free-mail sender domains posing as corporate HR
- Artificial urgency / bypass-interview lures
- Unrealistic daily/weekly pay promises
- Missing verifiable company details
- Early requests for sensitive identity/banking documents

Pasted text is NEVER stored unless the student explicitly opts in to save.
"""

from __future__ import annotations

import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import config
from db.connection import open_sqlite_connection


FREE_MAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "yahoo.com",
        "yahoo.co.in",
        "yahoo.in",
        "ymail.com",
        "hotmail.com",
        "outlook.com",
        "live.com",
        "rediffmail.com",
        "proton.me",
        "protonmail.com",
        "mail.com",
        "zohomail.in",
    }
)

SAFE_REPORTING_GUIDANCE: List[Dict[str, str]] = [
    {
        "title": "Verify with your Campus Training & Placement (T&P) Cell",
        "detail": "Confirm drive invitations directly through your official college placement portal or T&P coordinator before replying.",
    },
    {
        "title": "National Cyber Crime Reporting Portal (India)",
        "detail": "Report fee demands or phishing links at https://cybercrime.gov.in or call the 1930 cyber helpline.",
    },
    {
        "title": "Check official company career pages independently",
        "detail": "Type the company's official domain directly in your browser rather than clicking shortened links in WhatsApp/Telegram messages.",
    },
    {
        "title": "Do not transfer money or share KYC documents over chat",
        "detail": "Legitimate employers never ask for registration deposits, laptop fees, OTPs, or Aadhaar/PAN scans to schedule interviews.",
    },
]

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,}))\b")
_CORP_URL_RE = re.compile(
    r"(?:https?://[^\s]+|www\.[^\s]+|(?<![\w.@])(?:[A-Za-z0-9-]+\.)+(?:com|org|net|io|co|in|edu|gov|dev|ai|tech)\b(?:/[^\s]*)?)",
    re.IGNORECASE,
)
_SHORTENER_DOMAINS = ("bit.ly", "tinyurl.com", "t.me", "wa.me", "chat.whatsapp.com", "forms.gle", "shorturl.at")

_UPFRONT_FEE_RE = re.compile(
    r"(?:"
    r"\b(?:registration|processing|onboarding|training|security|refundable|kit|laptop|verification|enrollment)\s*"
    r"(?:fee|fees|charge|charges|deposit|amount)\b|"
    r"\bpay\s+(?:rs\.?|inr|₹|\$)\s*\d|"
    r"\b(?:gpay|phonepe|paytm|upi)\b[^.\n]{0,40}\b(?:fee|deposit|pay|send|transfer|₹|rs\.?)\b|"
    r"\bdeposit\b[^.\n]{0,30}\b(?:before\s+joining|offer\s+letter|slot)\b"
    r")",
    re.IGNORECASE,
)

_SENSITIVE_DOCS_RE = re.compile(
    r"(?:"
    r"\b(?:aadhaar|aadhar)\s*(?:card|number|copy|photo|front|back)?\b|"
    r"\bpan\s*card\b|"
    r"\bbank\s*(?:account\s*number|passbook|ifsc|pin|details)\b|"
    r"\b(?:debit|credit)\s*card\b|"
    r"\botp\b|"
    r"\bsend\s+(?:your\s+)?(?:kyc|passport|gov(?:ernment)?\s*id)\b"
    r")",
    re.IGNORECASE,
)

_URGENCY_RE = re.compile(
    r"(?:"
    r"\b(?:pay|confirm|register|send|reply|click)\b[^.\n]{0,35}\b(?:within\s+\d+\s*(?:min|mins|minutes|hour|hours|hrs)|immediately|today\s+only|urgent(?:ly)?)\b|"
    r"\b(?:last|only)\s+\d+\s*(?:seats?|slots?|openings?)\s*(?:left|remaining|only)\b|"
    r"\bhurry\b|\boffer\s+expires\s+(?:today|tonight|soon)\b|"
    r"\bdirect\s+joining\s+without\s+interview\b|\bno\s+interview\s+(?:required|needed)\b|"
    r"\binstant\s+offer\s+letter\b|\bping\s+(?:us\s+)?on\s+(?:whatsapp|telegram)\b|"
    r"\b(?:whatsapp|telegram)\s+(?:number|group|channel|link|id)\b[^.\n]{0,40}\b(?:offer|job|join|selection)\b"
    r")",
    re.IGNORECASE,
)

_UNREALISTIC_PAY_RE = re.compile(
    r"(?:"
    r"\b(?:earn|make|get)\s+(?:₹|rs\.?|inr|\$)\s*\d[\d,]*(?:\s*-\s*(?:₹|rs\.?|inr|\$)?\s*\d[\d,]*)?\s*(?:per\s+day|daily|/day|per\s+hour|/hr|weekly|per\s+week)\b|"
    r"\b100%\s*(?:job|placement)\s*guarantee\b|"
    r"\bguaranteed\s+(?:job|offer|salary|income)\b|"
    r"\bwork\s+(?:from\s+home|1-?2\s*hours?\s*daily)\b[^.\n]{0,50}\b(?:₹|rs\.?|inr|\$)\s*\d|"
    r"\b(?:3[0-9]|[4-9]\d)\s*lpa\b[^.\n]{0,40}\b(?:no\s+interview|fresher|part[\s-]time)\b"
    r")",
    re.IGNORECASE,
)

_COMPANY_ENTITY_RE = re.compile(
    r"\b(?:pvt\.?\s*ltd\.?|private\s+limited|limited|llp|inc\.?|corp\.?|technologies|solutions|systems|software|labs|infosys|tcs|wipro|accenture|google|microsoft|amazon|flipkart|zoho)\b",
    re.IGNORECASE,
)


def _extract_flags(text: str) -> List[Dict[str, Any]]:
    flags: List[Dict[str, Any]] = []

    m_fee = _UPFRONT_FEE_RE.search(text)
    if m_fee:
        flags.append(
            {
                "id": "upfront_fee",
                "label": "Upfront Fee or Deposit Request",
                "severity": "high",
                "weight": 40,
                "matched_excerpt": m_fee.group(0).strip(),
                "explanation": (
                    "Legitimate employers pay candidates and never require a registration, training, "
                    "kit, security, or refundable deposit before onboarding."
                ),
            }
        )

    m_docs = _SENSITIVE_DOCS_RE.search(text)
    if m_docs:
        flags.append(
            {
                "id": "sensitive_documents",
                "label": "Early Sensitive Document / Banking Request",
                "severity": "high",
                "weight": 35,
                "matched_excerpt": m_docs.group(0).strip(),
                "explanation": (
                    "Asking for Aadhaar, PAN, bank account numbers, card details, or OTPs over chat "
                    "to secure an interview or offer is a major identity-theft red flag."
                ),
            }
        )

    free_emails = []
    corp_emails = []
    for full_email, domain in _EMAIL_RE.findall(text):
        dom = domain.lower().strip(".")
        if dom in FREE_MAIL_DOMAINS:
            free_emails.append(full_email)
        else:
            corp_emails.append(full_email)

    if free_emails:
        flags.append(
            {
                "id": "free_mail_sender",
                "label": "Free Personal Email Domain",
                "severity": "medium",
                "weight": 25,
                "matched_excerpt": free_emails[0],
                "explanation": (
                    "Official company recruiters email from their verified corporate domain "
                    "(for example, @company.com), not free webmail accounts like Gmail or Yahoo."
                ),
            }
        )

    m_urg = _URGENCY_RE.search(text)
    if m_urg:
        flags.append(
            {
                "id": "urgency",
                "label": "Artificial Urgency or Unverified Messaging Lure",
                "severity": "medium",
                "weight": 25,
                "matched_excerpt": m_urg.group(0).strip(),
                "explanation": (
                    "Pressure to pay or click within hours, claims of 'no interview required', or redirects "
                    "to WhatsApp/Telegram groups are common pressure tactics used in job scams."
                ),
            }
        )

    m_pay = _UNREALISTIC_PAY_RE.search(text)
    if m_pay:
        flags.append(
            {
                "id": "unrealistic_pay",
                "label": "Unrealistic Pay or Guaranteed Placement Claim",
                "severity": "medium",
                "weight": 25,
                "matched_excerpt": m_pay.group(0).strip(),
                "explanation": (
                    "Promises of unusually high daily/hourly payouts or '100% guaranteed jobs' without a "
                    "real technical screening are typical task-scam or fake-offer lures."
                ),
            }
        )

    urls = [u.lower() for u in _CORP_URL_RE.findall(text)]
    non_shortener_urls = [
        u for u in urls
        if not any(sd in u for sd in _SHORTENER_DOMAINS) and not any(fd in u for fd in FREE_MAIL_DOMAINS)
    ]
    has_company_signal = bool(corp_emails or non_shortener_urls or _COMPANY_ENTITY_RE.search(text))
    if not has_company_signal:
        flags.append(
            {
                "id": "missing_company_details",
                "label": "Missing Verifiable Company Details",
                "severity": "medium",
                "weight": 20,
                "matched_excerpt": "(No official company website, corporate email, or legal entity found)",
                "explanation": (
                    "Genuine job postings identify the hiring organization with an official website, "
                    "corporate domain email, or verifiable career portal link."
                ),
            }
        )

    return flags


def analyze_job_scam_risk(
    message_text: str,
    *,
    ai_explainer: Optional[Callable[[str, List[Dict[str, Any]], str], str]] = None,
) -> Dict[str, Any]:
    """
    Analyze pasted job message/posting deterministically without storing text or
    making AI calls. Optional ``ai_explainer`` callback is invoked only if provided.
    """
    cleaned = (message_text or "").strip()
    if not cleaned:
        return {
            "ok": False,
            "error": "Please paste a job message, email, or posting text to check.",
            "risk_level": "low",
            "risk_score": 0,
            "flag_count": 0,
            "flags": [],
            "ai_used": False,
            "ai_explanation": "",
            "stored": False,
            "safe_reporting": SAFE_REPORTING_GUIDANCE,
        }

    flags = _extract_flags(cleaned)
    raw_score = sum(int(f["weight"]) for f in flags)
    risk_score = min(100, raw_score)

    has_high_flag = any(f["severity"] == "high" for f in flags)
    if risk_score >= 55 or (has_high_flag and len(flags) >= 2):
        risk_level = "high"
    elif risk_score >= 25 or has_high_flag:
        risk_level = "medium"
    else:
        risk_level = "low"

    if risk_level == "high":
        summary = (
            "High risk: multiple scam indicators were detected. Do not send money, OTPs, or "
            "identity documents, and verify independently before replying."
        )
    elif risk_level == "medium":
        summary = (
            "Medium risk: at least one caution sign was detected. Verify the recruiter via the "
            "company's official careers page or your college T&P cell before proceeding."
        )
    else:
        summary = (
            "Low risk based on rule checks: no common fee, free-mail, or sensitive-document red flags "
            "were detected. Always continue verifying offers through official channels."
        )

    ai_explanation = ""
    ai_used = False
    if ai_explainer is not None:
        try:
            ai_explanation = str(ai_explainer(cleaned, flags, risk_level) or "").strip()
            ai_used = bool(ai_explanation)
        except Exception:
            ai_explanation = ""
            ai_used = False

    return {
        "ok": True,
        "risk_level": risk_level,
        "risk_score": risk_score,
        "flag_count": len(flags),
        "flags": flags,
        "summary": summary,
        "ai_used": ai_used,
        "ai_explanation": ai_explanation,
        "stored": False,
        "safe_reporting": SAFE_REPORTING_GUIDANCE,
    }


def _open_scam_db(db_path: Optional[str] = None) -> sqlite3.Connection:
    target = str(db_path or getattr(config, "DATABASE_PATH", "placement_agent.db"))
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    conn = open_sqlite_connection(target)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS saved_scam_checks (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            message_preview TEXT NOT NULL,
            risk_level TEXT NOT NULL,
            risk_score INTEGER NOT NULL,
            flag_count INTEGER NOT NULL,
            flags_summary TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    return conn


def save_scam_check_result(
    student_id: str,
    message_text: str,
    analysis: Dict[str, Any],
    *,
    db_path: Optional[str] = None,
) -> str:
    """Persist a scam-check record ONLY when the student explicitly requests saving."""
    record_id = f"scam-{uuid.uuid4().hex[:12]}"
    preview = (message_text or "").strip()[:300]
    flags_summary = "; ".join(f["label"] for f in (analysis.get("flags") or []))
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = _open_scam_db(db_path)
    try:
        conn.execute(
            """
            INSERT INTO saved_scam_checks (
                id, student_id, message_preview, risk_level, risk_score,
                flag_count, flags_summary, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                student_id,
                preview,
                str(analysis.get("risk_level") or "low"),
                int(analysis.get("risk_score") or 0),
                int(analysis.get("flag_count") or 0),
                flags_summary,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return record_id


def list_saved_scam_checks(
    student_id: str,
    *,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return explicitly saved scam-check records for a student."""
    conn = _open_scam_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, message_preview, risk_level, risk_score, flag_count, flags_summary, created_at
            FROM saved_scam_checks
            WHERE student_id = ?
            ORDER BY created_at DESC
            LIMIT 25
            """,
            (student_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
