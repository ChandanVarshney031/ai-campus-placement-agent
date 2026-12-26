"""Voice-first practice transcript structuring into STAR format.

Splits spoken transcripts into Situation, Task, Action, and Result buckets
with graceful fallback when cues are absent.
"""

from __future__ import annotations

from typing import Dict


def structure_as_star(transcript: str) -> Dict[str, str]:
    """Heuristically structure a spoken interview answer into STAR sections."""
    cleaned = " ".join(transcript.strip().split())
    if not cleaned:
        return {"situation": "", "task": "", "action": "", "result": ""}

    sentences = [s.strip() for s in cleaned.replace("!", ".").replace("?", ".").split(".") if s.strip()]
    n = len(sentences)
    if n == 1:
        return {"situation": sentences[0], "task": "", "action": "", "result": ""}
    if n == 2:
        return {"situation": sentences[0], "task": "", "action": sentences[1], "result": ""}
    if n == 3:
        return {"situation": sentences[0], "task": sentences[1], "action": sentences[2], "result": ""}
    return {
        "situation": sentences[0],
        "task": sentences[1],
        "action": ". ".join(sentences[2:-1]),
        "result": sentences[-1],
    }
