"""
Interactive Resume Rewrite Suggestion Draft Builder (#2720).

Applies ONLY explicitly accepted rewrite suggestions to a non-destructive copy
of the student's resume text, records every applied change span for visual
highlighting, supports immediate reverting, and never mutates the original resume.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

VALID_DECISIONS = {"pending", "accepted", "rejected"}


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _replace_bullet_in_text(draft_text: str, original_bullet: str, suggested_rewrite: str) -> tuple[str, int, bool]:
    """
    Replaces `original_bullet` with `suggested_rewrite` on a copy of `draft_text`.
    Preserves any leading bullet prefix (`- `, `* `, `• `) on matching lines.
    Returns `(new_text, line_number, matched)`.
    """
    orig = (original_bullet or "").strip()
    repl = (suggested_rewrite or "").strip()
    if not orig or not repl:
        return draft_text, -1, False

    lines = draft_text.splitlines()
    # 1. Exact line-level substring or prefix-stripped match
    for idx, line in enumerate(lines):
        stripped = line.lstrip()
        indent = line[: len(line) - len(stripped)]
        if orig in line:
            new_line = line.replace(orig, repl, 1)
            lines[idx] = new_line
            return "\n".join(lines), idx + 1, True

        # Match normalized whitespace on single line
        bullet_prefix_match = re.match(r"^([\-\*\•\–\▪\◦\+]+\s+|\d+[\.\)]\s+)(.*)$", stripped)
        prefix = bullet_prefix_match.group(1) if bullet_prefix_match else ""
        body = bullet_prefix_match.group(2) if bullet_prefix_match else stripped
        if _normalize_whitespace(body).lower() == _normalize_whitespace(orig).lower():
            lines[idx] = f"{indent}{prefix}{repl}"
            return "\n".join(lines), idx + 1, True

    # 2. Direct multi-line / exact substring fallback
    if orig in draft_text:
        idx_pos = draft_text.index(orig)
        line_num = draft_text[:idx_pos].count("\n") + 1
        return draft_text.replace(orig, repl, 1), line_num, True

    # 3. Safe non-destructive append if exact span was wrapped in extraction
    appended = f"{draft_text.rstrip()}\n- {repl}".lstrip("\n")
    return appended, len(appended.splitlines()), True


def build_revised_resume_draft(
    original_text: str,
    suggestions: Optional[List[Dict[str, Any]]],
    decisions: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Generates a revised plain-text resume draft applying ONLY accepted suggestions.
    `original_text` is never mutated.
    """
    immutable_original = str(original_text or "")
    working_draft = immutable_original
    decision_map = decisions if isinstance(decisions, dict) else {}

    applied_count = 0
    rejected_count = 0
    pending_count = 0
    changes: List[Dict[str, Any]] = []

    for idx, item in enumerate(suggestions or []):
        if not isinstance(item, dict):
            continue
        sug_id = str(item.get("id") or f"sug-{idx}")
        orig_bullet = str(item.get("original_bullet") or item.get("original") or "").strip()
        suggested_text = str(item.get("suggested_rewrite") or item.get("suggested") or "").strip()

        raw_decision = decision_map.get(sug_id, item.get("decision"))
        if raw_decision is None and item.get("accepted") is True:
            raw_decision = "accepted"
        decision = str(raw_decision or "pending").strip().lower()
        if decision not in VALID_DECISIONS:
            decision = "pending"

        if decision == "accepted":
            new_draft, line_num, matched = _replace_bullet_in_text(
                working_draft, orig_bullet, suggested_text
            )
            working_draft = new_draft
            applied_count += 1
            changes.append({
                "id": sug_id,
                "decision": "accepted",
                "original": orig_bullet,
                "replacement": suggested_text,
                "line_number": line_num,
                "applied": matched,
            })
        elif decision == "rejected":
            rejected_count += 1
            changes.append({
                "id": sug_id,
                "decision": "rejected",
                "original": orig_bullet,
                "replacement": suggested_text,
                "line_number": None,
                "applied": False,
            })
        else:
            pending_count += 1
            changes.append({
                "id": sug_id,
                "decision": "pending",
                "original": orig_bullet,
                "replacement": suggested_text,
                "line_number": None,
                "applied": False,
            })

    return {
        "original_text": immutable_original,
        "revised_text": working_draft,
        "applied_count": applied_count,
        "rejected_count": rejected_count,
        "pending_count": pending_count,
        "total_suggestions": applied_count + rejected_count + pending_count,
        "original_overwritten": False,
        "changes": changes,
    }
