"""Relieving-letter and experience-letter request email template pack."""
from __future__ import annotations

from typing import Dict


def render_exit_document_request(
    doc_type: str,
    employee_name: str,
    employee_id: str,
    last_working_day: str,
) -> Dict[str, str]:
    label = "Relieving Letter" if doc_type.strip().lower() == "relieving" else "Experience Letter"
    subject = f"Request for {label} — {employee_name} ({employee_id})"
    body = (
        f"Dear HR Team,\n\n"
        f"I hope you are doing well. I am writing to formally request my {label.lower()}. "
        f"My employee ID is {employee_id} and my last working day is {last_working_day}.\n\n"
        f"Please let me know if any additional formalities are required.\n\n"
        f"Best regards,\n{employee_name}"
    )
    return {"subject": subject, "body": body}
