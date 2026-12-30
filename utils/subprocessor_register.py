"""Public subprocessor and vendor register for compliance and procurement.

Documents third-party processors (hosting, LLM, email) with purpose and region.
"""

from __future__ import annotations

from typing import Dict, List


SUBPROCESSOR_REGISTER: List[Dict[str, str]] = [
    {"vendor": "Vercel", "purpose": "Web hosting & serverless execution", "region": "Global / US"},
    {"vendor": "Google Gemini API", "purpose": "AI resume & interview analysis", "region": "US / Global"},
    {"vendor": "OpenAI API", "purpose": "Optional fallback AI analysis", "region": "US"},
    {"vendor": "SMTP / Email Provider", "purpose": "Transactional emails & digests", "region": "Global"},
]


def get_subprocessor_register() -> List[Dict[str, str]]:
    """Return a copy of the public subprocessor and vendor register."""
    return [dict(item) for item in SUBPROCESSOR_REGISTER]
