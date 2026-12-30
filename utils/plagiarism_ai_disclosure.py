"""Plagiarism self-check and AI-use disclosure statement builder."""
from __future__ import annotations

from typing import Dict


def build_ai_disclosure(tools_used: list[str], purpose: str) -> Dict[str, str]:
    tools = ", ".join(t.strip() for t in tools_used if t.strip()) or "AI assistant"
    return {
        "statement": f"AI Disclosure: {tools} was used to assist with {purpose.strip()}. All final content was reviewed and verified by the author.",
    }
