from __future__ import annotations

import copy
import json
import os
import re
import sqlite3
from typing import Any, Dict, List, MutableMapping, Optional
from urllib.parse import quote_plus
import uuid

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

_SESSION_SAVED_KEY = "saved_boolean_job_searches"

BOARD_OPERATOR_DOCS: Dict[str, Dict[str, Any]] = {
    "linkedin": {
        "board_name": "LinkedIn",
        "syntax_summary": (
            "LinkedIn supports uppercase AND, OR, NOT, quotation marks for exact phrases, "
            "and parentheses for grouping. It does not support the minus (-) operator or lowercase boolean words."
        ),
        "operators": [
            {"token": "\"...\"", "meaning": "Matches the exact multi-word job title, skill, or location phrase."},
            {"token": "AND", "meaning": "Requires both sides to appear (must be uppercase on LinkedIn)."},
            {"token": "OR", "meaning": "Matches any of the grouped skills so listings missing one keyword still appear."},
            {"token": "NOT", "meaning": "Excludes unwanted seniority or role types (replaces '-' on LinkedIn)."},
            {"token": "(...)", "meaning": "Controls operator precedence across grouped OR/NOT terms."},
        ],
    },
    "indeed": {
        "board_name": "Indeed",
        "syntax_summary": (
            "Indeed supports title: for matching the job title specifically, uppercase OR inside parentheses, "
            "quotation marks for exact phrases, minus (-) immediately before an excluded term (no space), "
            "and the dedicated location ('l=') filter parameter."
        ),
        "operators": [
            {"token": "title:\"role\"", "meaning": "Restricts the primary role phrase to job titles rather than body text."},
            {"token": "OR / (...)", "meaning": "Includes roles matching any listed skill inside the parentheses."},
            {"token": "-\"term\"", "meaning": "Excludes unwanted titles or words (must have zero space after '-')."},
            {"token": "Where (l=)", "meaning": "Applies the location filter directly in Indeed's location field / URL parameter."},
        ],
    },
    "google_jobs": {
        "board_name": "Google Jobs",
        "syntax_summary": (
            "Google Search & Google Jobs support exact quotes, intitle: to match role names in listings, "
            "uppercase OR inside parentheses, location phrases, and minus (-) with no space to exclude terms."
        ),
        "operators": [
            {"token": "intitle:\"role\"", "meaning": "Focuses Google results on pages/postings whose title contains the target role."},
            {"token": "OR / (...)", "meaning": "Broadens results across any of your alternative skills."},
            {"token": "-\"term\"", "meaning": "Removes listings containing excluded seniority or contract terms (no space after '-')."},
            {"token": "\"location\"", "meaning": "Biases results toward openings in your target city or remote setting."},
        ],
    },
}


class BooleanSearchError(Exception):
    """Raised when Boolean job search inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _validate_clean_phrase(raw: Any, field_name: str, *, max_len: int = 120) -> str:
    text = " ".join(str(raw if raw is not None else "").strip().split())
    if not text:
        return ""
    if len(text) > max_len:
        raise BooleanSearchError(f"{field_name} must be {max_len} characters or fewer.")
    if '"' in text:
        raise BooleanSearchError(
            f"{field_name} should not contain quotation marks; quotes are added automatically."
        )
    if not re.search(r"[A-Za-z0-9]", text):
        raise BooleanSearchError(f"{field_name} must include letters or numbers.")
    return text


def parse_term_list(raw: Any, field_name: str, *, max_items: int = 15, max_item_len: int = 60) -> List[str]:
    """Parse comma- or newline-separated skill/exclusion terms with deduplication."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        candidates = [str(item) for item in raw]
    elif isinstance(raw, str):
        candidates = re.split(r"[,\n;]+", raw)
    else:
        raise BooleanSearchError(f"{field_name} must be text or a list of terms.")

    cleaned: List[str] = []
    seen_lower: set[str] = set()
    for part in candidates:
        trimmed = " ".join(part.strip().split())
        if not trimmed:
            continue
        validated = _validate_clean_phrase(trimmed, field_name, max_len=max_item_len)
        low = validated.lower()
        if low not in seen_lower:
            seen_lower.add(low)
            cleaned.append(validated)

    if len(cleaned) > max_items:
        raise BooleanSearchError(f"{field_name} supports at most {max_items} terms at once.")
    return cleaned


def _quote_term(term: str) -> str:
    return f'"{term}"'


def _format_minus_exclusions(exclusions: List[str]) -> str:
    if not exclusions:
        return ""
    parts = [f'-"{term}"' if " " in term else f"-{term}" for term in exclusions]
    return " ".join(parts)


def generate_boolean_job_searches(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generate validated Boolean search strings for LinkedIn, Indeed, and Google Jobs
    along with documented operator explanations and launch URLs.
    """
    if not isinstance(payload, dict):
        raise BooleanSearchError("Invalid search generator payload.")

    target_role = _validate_clean_phrase(payload.get("target_role"), "Target role", max_len=100)
    if not target_role:
        raise BooleanSearchError("Target role is required (for example, 'Software Engineer').")

    skills = parse_term_list(payload.get("skills"), "Skills", max_items=15, max_item_len=60)
    location = _validate_clean_phrase(payload.get("location"), "Location", max_len=80)
    exclusions = parse_term_list(
        payload.get("exclusions"), "Excluded terms", max_items=15, max_item_len=60
    )

    skills_mode = str(payload.get("skills_mode") or "any").strip().lower()
    if skills_mode not in ("any", "all"):
        raise BooleanSearchError("Skills matching mode must be 'any' (OR) or 'all' (AND).")

    # Detect self-contradictory exclusions (e.g. excluding target role or an included skill)
    included_lower = {target_role.lower()} | {s.lower() for s in skills}
    for ex in exclusions:
        if ex.lower() in included_lower:
            raise BooleanSearchError(
                f"Excluded term '{ex}' conflicts with your target role or included skills."
            )

    skill_joiner = " OR " if skills_mode == "any" else " AND "

    # 1. LinkedIn Boolean Query (strictly uppercase AND / OR / NOT, no '-')
    li_clauses: List[str] = [_quote_term(target_role)]
    if skills:
        if len(skills) == 1:
            li_clauses.append(_quote_term(skills[0]))
        else:
            li_clauses.append("(" + skill_joiner.join(_quote_term(s) for s in skills) + ")")
    if location:
        li_clauses.append(_quote_term(location))

    linkedin_query = " AND ".join(li_clauses)
    if exclusions:
        if len(exclusions) == 1:
            linkedin_query += f" NOT {_quote_term(exclusions[0])}"
        else:
            linkedin_query += " NOT (" + " OR ".join(_quote_term(e) for e in exclusions) + ")"

    li_url = f"https://www.linkedin.com/jobs/search/?keywords={quote_plus(linkedin_query)}"
    if location:
        li_url += f"&location={quote_plus(location)}"

    # 2. Indeed Boolean Query (`title:"..."`, uppercase OR, `-term`, `l=location`)
    ind_clauses: List[str] = [f"title:{_quote_term(target_role)}"]
    if skills:
        if len(skills) == 1:
            ind_clauses.append(_quote_term(skills[0]))
        else:
            ind_clauses.append("(" + skill_joiner.join(_quote_term(s) for s in skills) + ")")
    if location:
        ind_clauses.append(_quote_term(location))
    ind_minus = _format_minus_exclusions(exclusions)
    if ind_minus:
        ind_clauses.append(ind_minus)
    indeed_query = " ".join(ind_clauses)
    indeed_url = f"https://www.indeed.com/jobs?q={quote_plus(indeed_query)}"
    if location:
        indeed_url += f"&l={quote_plus(location)}"

    # 3. Google Jobs Boolean Query (`intitle:"..."`, uppercase OR / space AND, `-term`, location)
    g_clauses: List[str] = [f"intitle:{_quote_term(target_role)}"]
    if skills:
        if len(skills) == 1:
            g_clauses.append(_quote_term(skills[0]))
        else:
            g_clauses.append("(" + skill_joiner.join(_quote_term(s) for s in skills) + ")")
    if location:
        g_clauses.append(_quote_term(location))
    if ind_minus:
        g_clauses.append(ind_minus)
    google_jobs_query = " ".join(g_clauses)
    google_url_q = f"{google_jobs_query} jobs" + (f" in {location}" if location else "")
    google_url = f"https://www.google.com/search?q={quote_plus(google_url_q)}&ibp=htl;jobs"

    return {
        "inputs": {
            "target_role": target_role,
            "skills": skills,
            "location": location,
            "exclusions": exclusions,
            "skills_mode": skills_mode,
        },
        "variants": {
            "linkedin": {
                **BOARD_OPERATOR_DOCS["linkedin"],
                "query": linkedin_query,
                "launch_url": li_url,
            },
            "indeed": {
                **BOARD_OPERATOR_DOCS["indeed"],
                "query": indeed_query,
                "location_filter": location,
                "launch_url": indeed_url,
            },
            "google_jobs": {
                **BOARD_OPERATOR_DOCS["google_jobs"],
                "query": google_jobs_query,
                "launch_url": google_url,
            },
        },
    }


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    resolved = db_path or Config.DATABASE_PATH
    parent = os.path.dirname(resolved)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS saved_boolean_searches (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            label TEXT NOT NULL,
            target_role TEXT NOT NULL,
            skills_json TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            exclusions_json TEXT NOT NULL,
            skills_mode TEXT NOT NULL DEFAULT 'any',
            linkedin_query TEXT NOT NULL,
            indeed_query TEXT NOT NULL,
            google_jobs_query TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_sbs_student ON saved_boolean_searches(student_id, created_at)"
    )
    conn.commit()
    return conn


def _row_to_saved_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": str(row["id"]),
        "label": str(row["label"]),
        "target_role": str(row["target_role"]),
        "skills": json.loads(row["skills_json"] or "[]"),
        "location": str(row["location"] or ""),
        "exclusions": json.loads(row["exclusions_json"] or "[]"),
        "skills_mode": str(row["skills_mode"] or "any"),
        "linkedin_query": str(row["linkedin_query"]),
        "indeed_query": str(row["indeed_query"]),
        "google_jobs_query": str(row["google_jobs_query"]),
        "created_at": str(row["created_at"]),
    }


def get_saved_boolean_searches(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return saved Boolean search string sets scoped to the current student or session."""
    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            rows = conn.execute(
                "SELECT * FROM saved_boolean_searches WHERE student_id = ? ORDER BY created_at DESC",
                (owner,),
            ).fetchall()
            return [_row_to_saved_dict(r) for r in rows]
        finally:
            conn.close()

    if session_store is not None and isinstance(session_store.get(_SESSION_SAVED_KEY), list):
        return copy.deepcopy(session_store[_SESSION_SAVED_KEY])
    return []


def save_boolean_search(
    *,
    payload: Dict[str, Any],
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate, generate, and persist a Boolean search string set for the student/session."""
    generated = generate_boolean_job_searches(payload)
    inp = generated["inputs"]
    vars_map = generated["variants"]

    custom_label = str(payload.get("label") or "").strip()
    if custom_label:
        label = _validate_clean_phrase(custom_label, "Search label", max_len=100)
    else:
        loc_part = f" ({inp['location']})" if inp["location"] else ""
        label = f"{inp['target_role']}{loc_part}"

    search_id = uuid.uuid4().hex[:16]
    now_iso = utc_now_iso()
    record = {
        "id": search_id,
        "label": label,
        "target_role": inp["target_role"],
        "skills": inp["skills"],
        "location": inp["location"],
        "exclusions": inp["exclusions"],
        "skills_mode": inp["skills_mode"],
        "linkedin_query": vars_map["linkedin"]["query"],
        "indeed_query": vars_map["indeed"]["query"],
        "google_jobs_query": vars_map["google_jobs"]["query"],
        "created_at": now_iso,
    }

    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            conn.execute(
                """
                INSERT INTO saved_boolean_searches (
                    id, student_id, label, target_role, skills_json, location,
                    exclusions_json, skills_mode, linkedin_query, indeed_query,
                    google_jobs_query, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["id"],
                    owner,
                    record["label"],
                    record["target_role"],
                    json.dumps(record["skills"]),
                    record["location"],
                    json.dumps(record["exclusions"]),
                    record["skills_mode"],
                    record["linkedin_query"],
                    record["indeed_query"],
                    record["google_jobs_query"],
                    now_iso,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    elif session_store is not None:
        existing = session_store.get(_SESSION_SAVED_KEY)
        if not isinstance(existing, list):
            existing = []
        existing.insert(0, record)
        session_store[_SESSION_SAVED_KEY] = existing

    saved_list = get_saved_boolean_searches(
        student_id=student_id,
        session_store=session_store,
        db_path=db_path,
    )
    return {"record": record, "saved": saved_list, "generated": generated}


def delete_saved_boolean_search(
    *,
    search_id: str,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Delete a saved Boolean search owned by the current student/session."""
    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            cur = conn.execute(
                "DELETE FROM saved_boolean_searches WHERE id = ? AND student_id = ?",
                (search_id, owner),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise BooleanSearchError("Saved search not found.", status_code=404)
        finally:
            conn.close()
    elif session_store is not None:
        existing = session_store.get(_SESSION_SAVED_KEY)
        if not isinstance(existing, list):
            raise BooleanSearchError("Saved search not found.", status_code=404)
        filtered = [item for item in existing if item.get("id") != search_id]
        if len(filtered) == len(existing):
            raise BooleanSearchError("Saved search not found.", status_code=404)
        session_store[_SESSION_SAVED_KEY] = filtered
    else:
        raise BooleanSearchError("Saved search not found.", status_code=404)

    return get_saved_boolean_searches(
        student_id=student_id,
        session_store=session_store,
        db_path=db_path,
    )
