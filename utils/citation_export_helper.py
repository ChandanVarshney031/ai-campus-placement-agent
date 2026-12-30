"""Citation export helper for BibTeX entries for research-track students."""
from __future__ import annotations

from typing import Dict


def format_bibtex(cite_key: str, title: str, author: str, year: int, venue: str = "") -> str:
    lines = [
        f"@inproceedings{{{cite_key},",
        f"  title = {{{title}}},",
        f"  author = {{{author}}},",
        f"  year = {{{year}}},",
    ]
    if venue.strip():
        lines.append(f"  booktitle = {{{venue.strip()}}},")
    lines.append("}")
    return "\n".join(lines)
