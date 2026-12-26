"""Plain-language (ELI5) glossary mapper for technical placement feedback.

Maps common jargon terms to student-friendly explanations when ELI5 mode is enabled.
"""

from __future__ import annotations

from typing import Dict


ELI5_GLOSSARY: Dict[str, str] = {
    "big-o": "a simple way to describe how fast your code slows down as input grows",
    "normalization": "organizing database tables so you do not store the same fact twice",
    "ats parsing": "how hiring software reads your resume to pull out skills and experience",
    "latency": "how long it takes for a system to reply after you ask it something",
    "indexing": "like a book's table of contents so a database finds rows faster",
}


def explain_terms(text: str, enabled: bool = True) -> Dict[str, object]:
    """Find technical terms in text and return plain-language explanations."""
    if not enabled:
        return {"enabled": False, "explanations": {}}
    lower = text.lower()
    matched = {
        term: desc
        for term, desc in ELI5_GLOSSARY.items()
        if term in lower
    }
    return {"enabled": True, "explanations": matched}
