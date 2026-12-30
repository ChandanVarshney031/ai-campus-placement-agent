"""Inbound email ingestion parser for campus drive notices."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict


DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b")
CTC_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(LPA|lpa|lakhs?)\b")
URL_RE = re.compile(r"https?://\S+")


@dataclass(frozen=True)
class ParsedDriveNotice:
    subject: str
    sender: str
    company_hint: str
    deadline_hint: str | None
    ctc_hint: str | None
    apply_url: str | None


def parse_drive_email(subject: str, body: str, sender: str = "") -> ParsedDriveNotice:
    combined = f"{subject}\n{body}"
    date_match = DATE_RE.search(combined)
    ctc_match = CTC_RE.search(combined)
    url_match = URL_RE.search(body)
    company_hint = subject.split("-")[0].split(":")[0].strip() if subject.strip() else "Unknown"
    return ParsedDriveNotice(
        subject=subject.strip(),
        sender=sender.strip(),
        company_hint=company_hint,
        deadline_hint=date_match.group(1) if date_match else None,
        ctc_hint=ctc_match.group(0) if ctc_match else None,
        apply_url=url_match.group(0) if url_match else None,
    )


def to_tracker_payload(notice: ParsedDriveNotice) -> Dict[str, object]:
    return {
        "company": notice.company_hint,
        "title": notice.subject,
        "deadline": notice.deadline_hint,
        "ctc": notice.ctc_hint,
        "apply_url": notice.apply_url,
        "source_sender": notice.sender,
    }
