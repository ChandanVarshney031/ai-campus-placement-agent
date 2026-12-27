import difflib
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

try:
    from config import Config
except Exception:
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))
        MAX_RESUME_VERSIONS_PER_USER = max(1, int(os.getenv("MAX_RESUME_VERSIONS_PER_USER", "10")))

from db.connection import open_sqlite_connection
DEFAULT_MAX_RESUME_VERSIONS = 10

SECTION_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "key": "summary",
        "label": "Summary",
        "heading_re": re.compile(r"^(?:summary|professional\s+summary|objective|career\s+objective|profile)\b[:\- ]*$", re.IGNORECASE),
        "inline_re": re.compile(r"^\s*(?:summary|objective|profile)\b", re.IGNORECASE),
    },
    {
        "key": "skills",
        "label": "Skills",
        "heading_re": re.compile(r"^(?:skills|technical\s+skills|core\s+competencies|tech\s+stack|technologies)\b[:\- ]*$", re.IGNORECASE),
        "inline_re": re.compile(r"^\s*(?:skills|technical\s+skills|technologies)\b", re.IGNORECASE),
    },
    {
        "key": "experience",
        "label": "Experience",
        "heading_re": re.compile(r"^(?:experience|work\s+experience|professional\s+experience|internships?|employment)\b[:\- ]*$", re.IGNORECASE),
        "inline_re": re.compile(r"^\s*(?:experience|work\s+experience|internships?)\b", re.IGNORECASE),
    },
    {
        "key": "projects",
        "label": "Projects",
        "heading_re": re.compile(r"^(?:projects|academic\s+projects|personal\s+projects|key\s+projects)\b[:\- ]*$", re.IGNORECASE),
        "inline_re": re.compile(r"^\s*(?:projects|academic\s+projects|personal\s+projects)\b", re.IGNORECASE),
    },
    {
        "key": "education",
        "label": "Education",
        "heading_re": re.compile(r"^(?:education|academics|academic\s+background|qualifications)\b[:\- ]*$", re.IGNORECASE),
        "inline_re": re.compile(r"^\s*(?:education|academics|qualifications)\b", re.IGNORECASE),
    },
]

EXPERIENCE_ACTION_VERBS_RE = re.compile(
    r"\b(?:built|developed|designed|architected|implemented|optimized|engineered|scaled|reduced|increased|launched|deployed|led|automated)\b",
    re.IGNORECASE,
)
EDUCATION_SIGNALS_RE = re.compile(
    r"\b(?:b\.?tech|b\.?e|bachelor|master|m\.?tech|mca|bca|bsc|msc|university|college|institute|cgpa|gpa|20\d{2})\b",
    re.IGNORECASE,
)

TRACKED_RESUME_KEYWORDS = frozenset(
    {
        "python",
        "java",
        "c++",
        "c#",
        "javascript",
        "typescript",
        "go",
        "rust",
        "sql",
        "mysql",
        "postgresql",
        "mongodb",
        "redis",
        "react",
        "next.js",
        "angular",
        "node.js",
        "express",
        "flask",
        "fastapi",
        "django",
        "spring boot",
        "docker",
        "kubernetes",
        "aws",
        "gcp",
        "azure",
        "git",
        "ci/cd",
        "github actions",
        "linux",
        "rest",
        "graphql",
        "grpc",
        "microservices",
        "tensorflow",
        "pytorch",
        "scikit-learn",
        "pandas",
        "numpy",
        "system design",
        "unit testing",
        "pytest",
    }
)

QUANTIFIED_IMPACT_RE = re.compile(
    r"(\b\d+(?:\.\d+)?\s*%|\b\d+(?:,\d{3})*(?:\.\d+)?\s*(?:x|ms|s|sec|mins|hours|users|requests|qps|rps|records|mb|gb)\b|\$\s*\d+|\₹\s*\d+)",
    re.IGNORECASE,
)


class ResumeDiffError(Exception):
    """Raised when resume version storage or comparison inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_resume_versions_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS resume_versions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            version_label TEXT NOT NULL,
            target_company TEXT NOT NULL DEFAULT '',
            target_role TEXT NOT NULL DEFAULT '',
            resume_text TEXT NOT NULL,
            word_count INTEGER NOT NULL,
            ats_score REAL NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_resume_versions_user ON resume_versions(user_id, created_at)"
    )
    return conn


def extract_resume_keywords(text: str) -> List[str]:
    lowered = (text or "").lower()
    matched: List[str] = []
    for kw in sorted(TRACKED_RESUME_KEYWORDS):
        escaped = re.escape(kw)
        if re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", lowered):
            matched.append(kw)
    return matched


def compute_heuristic_resume_score(resume_text: str) -> float:
    """
    Computes a deterministic 0–100 ATS/readiness score when the user does not
    pass an explicit score from an existing analysis run:
      - Standard section coverage (Summary, Skills, Experience, Education, Projects): up to 35 pts
      - Technical keyword density: up to 30 pts
      - Quantified impact metrics (%, latency, scale): up to 20 pts
      - Scannable word-count window (180–750 words): up to 15 pts
    """
    text = (resume_text or "").strip()
    lowered = text.lower()
    words = [w for w in text.split() if w]
    word_count = len(words)

    sections_found = sum(
        1
        for sec in ("summary", "skills", "experience", "education", "projects")
        if re.search(rf"(?m)^\s*{sec}\b", lowered)
    )
    section_pts = min(35.0, sections_found * 7.0)

    kw_count = len(extract_resume_keywords(text))
    kw_pts = min(30.0, kw_count * 2.5)

    metric_matches = len(QUANTIFIED_IMPACT_RE.findall(text))
    metric_pts = min(20.0, metric_matches * 4.0)

    if 180 <= word_count <= 750:
        length_pts = 15.0
    elif 80 <= word_count < 180:
        length_pts = 9.0
    elif word_count > 750:
        length_pts = 10.0
    else:
        length_pts = 4.0

    return round(min(100.0, section_pts + kw_pts + metric_pts + length_pts), 1)


def get_max_resume_versions(max_versions: Optional[int] = None) -> int:
    """Returns the configured maximum number of saved resume versions per account."""
    if max_versions is not None:
        return max(1, int(max_versions))
    configured = getattr(Config, "MAX_RESUME_VERSIONS_PER_USER", DEFAULT_MAX_RESUME_VERSIONS)
    try:
        return max(1, int(configured))
    except (TypeError, ValueError):
        return DEFAULT_MAX_RESUME_VERSIONS


def _extract_section_blocks(resume_text: str) -> Dict[str, str]:
    """Splits resume text into section blocks keyed by canonical section key."""
    blocks: Dict[str, List[str]] = {cfg["key"]: [] for cfg in SECTION_DEFINITIONS}
    current_key: Optional[str] = None

    for raw_line in (resume_text or "").splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue

        matched_key = None
        for cfg in SECTION_DEFINITIONS:
            if cfg["heading_re"].match(stripped):
                matched_key = cfg["key"]
                break
        if matched_key is None:
            for cfg in SECTION_DEFINITIONS:
                if cfg["inline_re"].match(stripped) and len(stripped.split()) <= 5:
                    matched_key = cfg["key"]
                    break

        if matched_key is not None:
            current_key = matched_key
            continue

        if current_key is not None:
            blocks[current_key].append(stripped)

    return {k: "\n".join(lines).strip() for k, lines in blocks.items()}


def compute_section_scores(resume_text: str) -> Dict[str, float]:
    """Computes deterministic 0-100 section scores for core resume sections."""
    text = (resume_text or "").strip()
    if not text:
        return {cfg["key"]: 0.0 for cfg in SECTION_DEFINITIONS}

    blocks = _extract_section_blocks(text)
    scores: Dict[str, float] = {}

    for cfg in SECTION_DEFINITIONS:
        key = cfg["key"]
        block = blocks.get(key, "")
        has_heading = bool(block) or bool(re.search(rf"(?mi)^\s*{key}\b", text))
        if not has_heading:
            scores[key] = 0.0
            continue

        words = block.split()
        word_count = len(words)
        section_score = 35.0  # Section heading present

        if key == "summary":
            section_score += min(45.0, word_count * 2.5)
            if extract_resume_keywords(block):
                section_score += 20.0
        elif key == "skills":
            kw_count = len(extract_resume_keywords(block or text))
            section_score += min(45.0, kw_count * 7.5)
            section_score += min(20.0, word_count * 1.5)
        elif key in ("experience", "projects"):
            kw_count = len(extract_resume_keywords(block))
            verbs = len(EXPERIENCE_ACTION_VERBS_RE.findall(block))
            metrics = len(QUANTIFIED_IMPACT_RE.findall(block))
            section_score += min(25.0, word_count * 0.8)
            section_score += min(15.0, kw_count * 5.0)
            section_score += min(15.0, verbs * 5.0)
            section_score += min(10.0, metrics * 5.0)
        elif key == "education":
            edu_hits = len(EDUCATION_SIGNALS_RE.findall(block))
            section_score += min(35.0, edu_hits * 12.0)
            section_score += min(30.0, word_count * 2.5)

        scores[key] = round(min(100.0, section_score), 1)

    return scores


def _serialize_version_row(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    text = item.get("resume_text") or ""
    keywords = extract_resume_keywords(text)
    item["keywords"] = keywords
    item["detected_keywords"] = list(keywords)
    item["keyword_count"] = len(keywords)
    item["section_scores"] = compute_section_scores(text)
    return item


def _fetch_owned_version(
    conn: sqlite3.Connection,
    user_id: str,
    version_id: str,
    action: str = "access",
) -> sqlite3.Row:
    """Fetches a resume version row and strictly verifies owner user_id."""
    clean_user = str(user_id or "").strip()
    clean_id = str(version_id or "").strip()
    if not clean_user:
        raise ResumeDiffError("User account ID is required.", status_code=401)

    row = conn.execute(
        "SELECT * FROM resume_versions WHERE id = ?",
        (clean_id,),
    ).fetchone()
    if not row:
        raise ResumeDiffError("Resume revision not found.", status_code=404)
    if str(row["user_id"]) != clean_user:
        raise ResumeDiffError(
            f"Access denied: only the owner can {action} this resume version.",
            status_code=403,
        )
    return row


def count_resume_versions(
    user_id: str,
    db_path: Optional[str] = None,
) -> int:
    clean_user = str(user_id or "").strip()
    if not clean_user:
        return 0
    conn = get_resume_versions_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM resume_versions WHERE user_id = ?",
            (clean_user,),
        ).fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def save_resume_version(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
    max_versions: Optional[int] = None,
) -> Dict[str, Any]:
    clean_user = str(user_id or "").strip()
    if not clean_user:
        raise ResumeDiffError("User account ID is required.", status_code=401)
    if not isinstance(payload, dict):
        raise ResumeDiffError("Invalid resume version payload.")

    version_label = str(payload.get("version_label") or "").strip()
    if not version_label:
        raise ResumeDiffError("Version label is required (e.g., 'v1 - Baseline' or 'v2 - Tailored for Google').")

    resume_text = str(payload.get("resume_text") or "").replace("\r\n", "\n").strip()
    if len(resume_text) < 30:
        raise ResumeDiffError("Resume text must contain at least 30 characters.")

    limit = get_max_resume_versions(max_versions)
    if count_resume_versions(clean_user, db_path=db_path) >= limit:
        raise ResumeDiffError(
            f"Resume version limit reached (maximum {limit} versions per account). "
            "Rename or delete an existing version before saving another.",
            status_code=400,
        )

    raw_score = payload.get("ats_score")
    if raw_score is not None and str(raw_score).strip() != "":
        try:
            score_val = float(raw_score)
        except (TypeError, ValueError) as exc:
            raise ResumeDiffError("ATS score must be a numeric value between 0 and 100.") from exc
        if not (0.0 <= score_val <= 100.0):
            raise ResumeDiffError("ATS score must be between 0 and 100.")
        ats_score = round(score_val, 1)
    else:
        ats_score = compute_heuristic_resume_score(resume_text)

    word_count = len([w for w in resume_text.split() if w])
    target_company = str(payload.get("target_company") or "").strip()[:120]
    target_role = str(payload.get("target_role") or "").strip()[:120]
    notes = str(payload.get("notes") or "").strip()[:1000]

    version_id = f"rev-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_resume_versions_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO resume_versions (
                id, user_id, version_label, target_company, target_role,
                resume_text, word_count, ats_score, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                user_id,
                version_label[:120],
                target_company,
                target_role,
                resume_text[:20000],
                word_count,
                ats_score,
                notes,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM resume_versions WHERE id = ? AND user_id = ?",
            (version_id, user_id),
        ).fetchone()
        return _serialize_version_row(row)
    finally:
        conn.close()


def list_resume_versions(
    user_id: str,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    conn = get_resume_versions_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM resume_versions
            WHERE user_id = ?
            ORDER BY created_at ASC
            """,
            (user_id,),
        ).fetchall()
        return [_serialize_version_row(r) for r in rows]
    finally:
        conn.close()


def rename_resume_version(
    user_id: str,
    version_id: str,
    new_label: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Renames a saved resume version after enforcing strict owner-only access."""
    clean_label = str(new_label or "").strip()
    if not clean_label:
        raise ResumeDiffError("Version label is required.", status_code=400)

    conn = get_resume_versions_db_connection(db_path)
    try:
        _fetch_owned_version(conn, user_id, version_id, action="rename")
        conn.execute(
            "UPDATE resume_versions SET version_label = ? WHERE id = ? AND user_id = ?",
            (clean_label[:120], str(version_id).strip(), str(user_id).strip()),
        )
        conn.commit()
        updated_row = _fetch_owned_version(conn, user_id, version_id, action="read")
        return _serialize_version_row(updated_row)
    finally:
        conn.close()


def delete_resume_version(
    user_id: str,
    version_id: str,
    db_path: Optional[str] = None,
) -> bool:
    clean_user = str(user_id or "").strip()
    clean_id = str(version_id or "").strip()
    if not clean_user:
        raise ResumeDiffError("User account ID is required.", status_code=401)

    conn = get_resume_versions_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT user_id FROM resume_versions WHERE id = ?",
            (clean_id,),
        ).fetchone()
        if not row:
            return False
        if str(row["user_id"]) != clean_user:
            raise ResumeDiffError(
                "Access denied: only the owner can delete this resume version.",
                status_code=403,
            )
        cursor = conn.execute(
            "DELETE FROM resume_versions WHERE id = ? AND user_id = ?",
            (clean_id, clean_user),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def compare_resume_versions(
    user_id: str,
    base_version_id: str,
    target_version_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Compares any two saved resume revisions (`base_version_id` -> `target_version_id`)
    and computes:
      - Side-by-side line diff rows (`equal`, `added`, `removed`, `modified`)
      - Added & removed line counts
      - Per-section score comparison and higher-scoring version indicator
      - Detected keywords (`shared_keywords`, `gained_keywords`, `lost_keywords`)
      - Word-count delta and ATS / readiness score delta
    """
    clean_base_id = (base_version_id or "").strip()
    clean_target_id = (target_version_id or "").strip()
    if not clean_base_id or not clean_target_id:
        raise ResumeDiffError("Both 'base_version_id' and 'target_version_id' are required.")

    conn = get_resume_versions_db_connection(db_path)
    try:
        try:
            base_row = _fetch_owned_version(conn, user_id, clean_base_id, action="compare")
        except ResumeDiffError as exc:
            if exc.status_code == 404:
                raise ResumeDiffError("Base resume revision not found.", status_code=404) from exc
            raise
        try:
            target_row = _fetch_owned_version(conn, user_id, clean_target_id, action="compare")
        except ResumeDiffError as exc:
            if exc.status_code == 404:
                raise ResumeDiffError("Target resume revision not found.", status_code=404) from exc
            raise
    finally:
        conn.close()

    base = _serialize_version_row(base_row)
    target = _serialize_version_row(target_row)

    base_lines = base["resume_text"].splitlines()
    target_lines = target["resume_text"].splitlines()

    matcher = difflib.SequenceMatcher(None, base_lines, target_lines)
    split_rows: List[Dict[str, Any]] = []
    added_lines_count = 0
    removed_lines_count = 0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                split_rows.append(
                    {
                        "type": "equal",
                        "base_line_num": i1 + offset + 1,
                        "base_text": base_lines[i1 + offset],
                        "target_line_num": j1 + offset + 1,
                        "target_text": target_lines[j1 + offset],
                    }
                )
        elif tag == "delete":
            for offset in range(i2 - i1):
                removed_lines_count += 1
                split_rows.append(
                    {
                        "type": "removed",
                        "base_line_num": i1 + offset + 1,
                        "base_text": base_lines[i1 + offset],
                        "target_line_num": None,
                        "target_text": "",
                    }
                )
        elif tag == "insert":
            for offset in range(j2 - j1):
                added_lines_count += 1
                split_rows.append(
                    {
                        "type": "added",
                        "base_line_num": None,
                        "base_text": "",
                        "target_line_num": j1 + offset + 1,
                        "target_text": target_lines[j1 + offset],
                    }
                )
        elif tag == "replace":
            span = max(i2 - i1, j2 - j1)
            for offset in range(span):
                has_left = (i1 + offset) < i2
                has_right = (j1 + offset) < j2
                if has_left:
                    removed_lines_count += 1
                if has_right:
                    added_lines_count += 1
                split_rows.append(
                    {
                        "type": "modified" if (has_left and has_right) else ("removed" if has_left else "added"),
                        "base_line_num": (i1 + offset + 1) if has_left else None,
                        "base_text": base_lines[i1 + offset] if has_left else "",
                        "target_line_num": (j1 + offset + 1) if has_right else None,
                        "target_text": target_lines[j1 + offset] if has_right else "",
                    }
                )

    base_kw_set = set(base["keywords"])
    target_kw_set = set(target["keywords"])
    gained_keywords = sorted(target_kw_set - base_kw_set)
    lost_keywords = sorted(base_kw_set - target_kw_set)
    shared_keywords = sorted(base_kw_set & target_kw_set)

    base_sections = base["section_scores"]
    target_sections = target["section_scores"]
    section_comparison: List[Dict[str, Any]] = []
    section_score_deltas: Dict[str, float] = {}
    for cfg in SECTION_DEFINITIONS:
        sec_key = cfg["key"]
        b_score = float(base_sections.get(sec_key, 0.0))
        t_score = float(target_sections.get(sec_key, 0.0))
        s_delta = round(t_score - b_score, 1)
        section_score_deltas[sec_key] = s_delta
        section_comparison.append(
            {
                "section": sec_key,
                "label": cfg["label"],
                "base_score": b_score,
                "target_score": t_score,
                "delta": s_delta,
                "delta_formatted": f"{s_delta:+.1f}",
                "better": "target" if s_delta > 0 else ("base" if s_delta < 0 else "tie"),
            }
        )

    word_count_delta = int(target["word_count"]) - int(base["word_count"])
    score_delta = round(float(target["ats_score"]) - float(base["ats_score"]), 1)

    if score_delta > 0:
        winner = "target"
        higher_id = target["id"]
        higher_label = target["version_label"]
    elif score_delta < 0:
        winner = "base"
        higher_id = base["id"]
        higher_label = base["version_label"]
    else:
        winner = "tie"
        higher_id = target["id"]
        higher_label = "Tie"

    return {
        "base_version": {
            "id": base["id"],
            "version_label": base["version_label"],
            "target_company": base["target_company"],
            "target_role": base["target_role"],
            "word_count": base["word_count"],
            "ats_score": base["ats_score"],
            "section_scores": base_sections,
            "keywords": base["keywords"],
            "detected_keywords": base["detected_keywords"],
            "created_at": base["created_at"],
        },
        "target_version": {
            "id": target["id"],
            "version_label": target["version_label"],
            "target_company": target["target_company"],
            "target_role": target["target_role"],
            "word_count": target["word_count"],
            "ats_score": target["ats_score"],
            "section_scores": target_sections,
            "keywords": target["keywords"],
            "detected_keywords": target["detected_keywords"],
            "created_at": target["created_at"],
        },
        "section_comparison": section_comparison,
        "metrics": {
            "score_delta": score_delta,
            "score_delta_formatted": f"{score_delta:+.1f}",
            "winner": winner,
            "higher_scoring_version_id": higher_id,
            "higher_scoring_version_label": higher_label,
            "word_count_delta": word_count_delta,
            "word_count_delta_formatted": f"{word_count_delta:+d}",
            "added_lines": added_lines_count,
            "removed_lines": removed_lines_count,
            "base_keywords": base["keywords"],
            "target_keywords": target["keywords"],
            "shared_keywords": shared_keywords,
            "gained_keywords": gained_keywords,
            "lost_keywords": lost_keywords,
            "section_score_deltas": section_score_deltas,
        },
        "split_diff_rows": split_rows,
    }
