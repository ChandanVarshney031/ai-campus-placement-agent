"""
Lifecycle Cover-Letter & Thank-You-Note Generator Service.
==========================================================
Generates tailored cover letters and post-interview thank-you notes prefilled
with company/role/JD context, tone options, and follow-up send-tracking.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from utils.database import get_db_connection

VALID_TONES = ("professional", "enthusiastic", "concise")


def _ensure_send_log_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS outreach_send_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT NOT NULL,
            app_id TEXT NOT NULL,
            doc_type TEXT NOT NULL,
            tone TEXT NOT NULL,
            sent_at TEXT NOT NULL,
            UNIQUE(student_id, app_id, doc_type)
        )
        """
    )
    conn.commit()


def generate_lifecycle_outreach(
    company_name: str,
    role_title: str,
    doc_type: str = "cover_letter",
    tone: str = "professional",
    job_description: str = "",
) -> Dict[str, str]:
    """Generates a cover letter or thank-you note tailored to company, role, JD, and tone."""
    comp = (company_name or "Hiring Team").strip()
    role = (role_title or "Software Engineer").strip()
    clean_tone = (tone or "professional").strip().lower()
    if clean_tone not in VALID_TONES:
        clean_tone = "professional"

    jd_snippet = (job_description or "").strip()[:160]
    jd_ref = f" aligned with your focus on {jd_snippet}..." if jd_snippet else ""

    if doc_type == "thank_you":
        greeting = f"Dear {comp} Interview Team,"
        if clean_tone == "enthusiastic":
            body = (
                f"Thank you so much for the engaging conversation about the {role} role at {comp}! "
                f"Learning more about your team's work{jd_ref} made me even more excited about the opportunity to contribute."
            )
        elif clean_tone == "concise":
            body = (
                f"Thank you for your time today discussing the {role} position at {comp}. "
                f"I remain very interested in bringing my skills to your team."
            )
        else:
            body = (
                f"Thank you for taking the time to speak with me regarding the {role} position at {comp}. "
                f"Our discussion{jd_ref} reinforced my enthusiasm for contributing to your engineering goals."
            )
        content = f"{greeting}\n\n{body}\n\nBest regards,\n[Your Name]"
    else:
        greeting = f"Dear {comp} Hiring Team,"
        if clean_tone == "enthusiastic":
            body = (
                f"I am thrilled to apply for the {role} position at {comp}! "
                f"My hands-on project experience{jd_ref} prepares me to make an immediate impact on your team."
            )
        elif clean_tone == "concise":
            body = (
                f"Please accept my application for the {role} role at {comp}. "
                f"My background in software engineering aligns closely with your requirements."
            )
        else:
            body = (
                f"I am writing to express my strong interest in the {role} position at {comp}. "
                f"With a solid foundation in computer science and practical project delivery{jd_ref}, "
                f"I am eager to contribute to your team."
            )
        content = f"{greeting}\n\n{body}\n\nSincerely,\n[Your Name]"

    return {
        "doc_type": doc_type,
        "tone": clean_tone,
        "company_name": comp,
        "role_title": role,
        "content": content,
    }


def mark_outreach_sent(
    student_id: str,
    app_id: str,
    doc_type: str = "thank_you",
    tone: str = "professional",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db_connection(db_path) as conn:
        _ensure_send_log_table(conn)
        conn.execute(
            """
            INSERT INTO outreach_send_log (student_id, app_id, doc_type, tone, sent_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(student_id, app_id, doc_type)
            DO UPDATE SET tone = excluded.tone, sent_at = excluded.sent_at
            """,
            (student_id.strip(), str(app_id), doc_type, tone, now_iso),
        )
        conn.commit()
    return {"app_id": str(app_id), "doc_type": doc_type, "sent_at": now_iso}
