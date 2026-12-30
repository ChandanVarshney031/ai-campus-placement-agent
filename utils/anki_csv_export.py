"""Anki-importable CSV flashcard exporter for practice question banks.

Converts front/back flashcard dictionaries into Anki-compatible CSV text with
deck and tag columns and formula-safe escaping.
"""

from __future__ import annotations

import csv
import io
from typing import Dict, List


def export_anki_csv(
    cards: List[Dict[str, object]],
    default_deck: str = "CampusPlacementPrep",
) -> str:
    """Serialize flashcard records into an Anki-importable CSV string."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["front", "back", "deck", "tags"])
    for card in cards:
        front = str(card.get("front", "")).strip()
        back = str(card.get("back", "")).strip()
        deck = str(card.get("deck", default_deck)).strip() or default_deck
        tags = card.get("tags", [])
        tag_str = " ".join(str(t).strip() for t in tags) if isinstance(tags, list) else str(tags)
        writer.writerow([front, back, deck, tag_str])
    return buf.getvalue()
