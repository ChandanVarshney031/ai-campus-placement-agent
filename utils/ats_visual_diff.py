"""Parser-eye ATS rendering visual diff between two resume versions.

Compares what an ATS parser extracts from v1 vs v2 of a resume: detected
sections, keyword deltas, formatting risk flags, and parser confidence trend.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Set


CANONICAL_SECTIONS = (
    "contact",
    "summary",
    "education",
    "experience",
    "projects",
    "skills",
    "certifications",
    "achievements",
)


@dataclass(frozen=True)
class ATSParseSnapshot:
    """Structured representation of what an ATS parser extracted from a resume."""

    version_label: str
    sections_found: List[str] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    formatting_flags: List[str] = field(default_factory=list)
    parser_confidence: float = 0.0
    word_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ATSVisualDiff:
    """Side-by-side ATS parser comparison between two resume versions."""

    from_version: str
    to_version: str
    sections_added: List[str]
    sections_removed: List[str]
    sections_unchanged: List[str]
    keywords_added: List[str]
    keywords_removed: List[str]
    flags_resolved: List[str]
    flags_introduced: List[str]
    confidence_from: float
    confidence_to: float
    confidence_delta: float
    word_count_delta: int
    summary: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _normalize_items(items: List[str]) -> Set[str]:
    return {" ".join(item.strip().lower().split()) for item in items if item and item.strip()}


def compute_parser_confidence(snapshot: ATSParseSnapshot) -> float:
    """Estimate a 0-100 ATS parser confidence score from a snapshot."""
    if snapshot.parser_confidence > 0:
        return round(min(100.0, max(0.0, snapshot.parser_confidence)), 2)

    sections = _normalize_items(snapshot.sections_found)
    core_sections = {"contact", "education", "experience", "skills"}
    section_score = (len(sections & core_sections) / len(core_sections)) * 45.0
    extra_sections = min(15.0, len(sections - core_sections) * 5.0)
    keyword_score = min(25.0, len(_normalize_items(snapshot.keywords)) * 1.5)
    flag_penalty = min(35.0, len(_normalize_items(snapshot.formatting_flags)) * 7.0)
    return round(min(100.0, max(0.0, section_score + extra_sections + keyword_score - flag_penalty)), 2)


def diff_ats_snapshots(v1: ATSParseSnapshot, v2: ATSParseSnapshot) -> ATSVisualDiff:
    """Compare two ATS parse snapshots and return a structured visual diff."""
    s1 = _normalize_items(v1.sections_found)
    s2 = _normalize_items(v2.sections_found)
    k1 = _normalize_items(v1.keywords)
    k2 = _normalize_items(v2.keywords)
    f1 = _normalize_items(v1.formatting_flags)
    f2 = _normalize_items(v2.formatting_flags)

    conf_from = compute_parser_confidence(v1)
    conf_to = compute_parser_confidence(v2)
    conf_delta = round(conf_to - conf_from, 2)

    sections_added = sorted(s2 - s1)
    sections_removed = sorted(s1 - s2)
    sections_unchanged = sorted(s1 & s2)
    keywords_added = sorted(k2 - k1)
    keywords_removed = sorted(k1 - k2)
    flags_resolved = sorted(f1 - f2)
    flags_introduced = sorted(f2 - f1)

    parts: List[str] = []
    if conf_delta > 0:
        parts.append(f"Parser confidence improved by +{conf_delta} points.")
    elif conf_delta < 0:
        parts.append(f"Parser confidence dropped by {conf_delta} points.")
    else:
        parts.append("Parser confidence remained unchanged.")

    if keywords_added:
        parts.append(f"Added {len(keywords_added)} keyword(s).")
    if flags_resolved:
        parts.append(f"Resolved {len(flags_resolved)} formatting flag(s).")
    if flags_introduced:
        parts.append(f"Introduced {len(flags_introduced)} new formatting flag(s).")

    return ATSVisualDiff(
        from_version=v1.version_label,
        to_version=v2.version_label,
        sections_added=sections_added,
        sections_removed=sections_removed,
        sections_unchanged=sections_unchanged,
        keywords_added=keywords_added,
        keywords_removed=keywords_removed,
        flags_resolved=flags_resolved,
        flags_introduced=flags_introduced,
        confidence_from=conf_from,
        confidence_to=conf_to,
        confidence_delta=conf_delta,
        word_count_delta=int(v2.word_count) - int(v1.word_count),
        summary=" ".join(parts),
    )


def build_confidence_trend(snapshots: List[ATSParseSnapshot]) -> List[Dict[str, Any]]:
    """Build an ordered parser-confidence trend series across resume versions."""
    trend: List[Dict[str, Any]] = []
    prev_conf: float | None = None
    for snap in snapshots:
        conf = compute_parser_confidence(snap)
        delta = round(conf - prev_conf, 2) if prev_conf is not None else 0.0
        trend.append(
            {
                "version_label": snap.version_label,
                "parser_confidence": conf,
                "delta": delta,
                "sections_count": len(_normalize_items(snap.sections_found)),
                "keywords_count": len(_normalize_items(snap.keywords)),
                "formatting_flags_count": len(_normalize_items(snap.formatting_flags)),
            }
        )
        prev_conf = conf
    return trend


def render_side_by_side_rows(v1: ATSParseSnapshot, v2: ATSParseSnapshot) -> List[Dict[str, Any]]:
    """Generate side-by-side section rows suitable for UI table rendering."""
    s1 = _normalize_items(v1.sections_found)
    s2 = _normalize_items(v2.sections_found)
    all_sections = [s for s in CANONICAL_SECTIONS if s in (s1 | s2)]
    all_sections.extend(sorted((s1 | s2) - set(CANONICAL_SECTIONS)))

    rows: List[Dict[str, Any]] = []
    for sec in all_sections:
        in_v1 = sec in s1
        in_v2 = sec in s2
        if in_v1 and in_v2:
            status = "unchanged"
        elif in_v2:
            status = "added"
        else:
            status = "removed"
        rows.append(
            {
                "section": sec.title(),
                "present_in_v1": in_v1,
                "present_in_v2": in_v2,
                "status": status,
            }
        )
    return rows
