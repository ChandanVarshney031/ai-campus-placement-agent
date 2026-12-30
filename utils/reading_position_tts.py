"""Reading-position memory and TTS chunking helpers for long prep guides."""
from __future__ import annotations

from typing import Dict, List


def compute_reading_progress(char_offset: int, total_chars: int) -> float:
    if total_chars <= 0:
        return 0.0
    clamped = max(0, min(char_offset, total_chars))
    return round((clamped / total_chars) * 100.0, 2)


def chunk_for_tts(text: str, max_chars: int = 220) -> List[str]:
    words = text.split()
    if not words:
        return []
    chunks: List[str] = []
    current: List[str] = []
    length = 0
    for word in words:
        add_len = len(word) + (1 if current else 0)
        if current and length + add_len > max_chars:
            chunks.append(" ".join(current))
            current = [word]
            length = len(word)
        else:
            current.append(word)
            length += add_len
    if current:
        chunks.append(" ".join(current))
    return chunks
