from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, Iterable, List, MutableMapping, Optional, Sequence, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.learning_resource_service import get_resources_for_skill
from utils.utc_datetime import utc_now_iso

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

QUESTIONS_PER_CHECKPOINT = 5
PASS_THRESHOLD_CORRECT = 4  # 4/5 (80%) suggests moving on; <= 3/5 suggests repeating week
_SESSION_RESULTS_KEY = "roadmap_week_checkpoint_results"

_SKILL_RESOURCE_MAP: Dict[str, str] = {
    "python": "Python",
    "javascript": "JavaScript",
    "js": "JavaScript",
    "typescript": "TypeScript",
    "react": "React",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "sql": "SQL",
    "postgresql": "PostgreSQL",
    "mysql": "SQL",
    "sqlite": "SQL",
    "git": "Git",
    "dsa": "Data Structures & Algorithms",
    "algorithms": "Data Structures & Algorithms",
    "data structures": "Data Structures & Algorithms",
    "system design": "System Design",
    "linux": "Linux",
    "aws": "AWS",
    "cloud": "AWS",
    "redis": "Redis",
}

_INTERNAL_PRACTICE_LINKS: Dict[str, Tuple[str, str]] = {
    "web": ("Web Fundamentals Practice", "/web-fundamentals"),
    "javascript": ("Web Fundamentals Practice", "/web-fundamentals"),
    "html": ("Web Fundamentals Practice", "/web-fundamentals"),
    "css": ("Web Fundamentals Practice", "/web-fundamentals"),
    "react": ("Web Fundamentals Practice", "/web-fundamentals"),
    "cloud": ("Cloud Fundamentals Practice", "/cloud-fundamentals"),
    "aws": ("Cloud Fundamentals Practice", "/cloud-fundamentals"),
    "docker": ("Cloud Fundamentals Practice", "/cloud-fundamentals"),
    "kubernetes": ("Skill Verification Quizzes", "/skills-assessment"),
    "python": ("Skill Verification Quizzes", "/skills-assessment"),
    "sql": ("Skill Verification Quizzes", "/skills-assessment"),
    "dsa": ("Skill Verification Quizzes", "/skills-assessment"),
    "git": ("Skill Verification Quizzes", "/skills-assessment"),
}


class RoadmapCheckpointError(Exception):
    """Raised when roadmap checkpoint quiz or submission validation fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _tokenize(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9\+\.#/]+", (text or "").lower())
        if len(tok) >= 2
    }


def load_checkpoint_question_pool(data_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """
    Load and normalize MCQ items across the local question bank files with zero AI calls.
    """
    base = Path(data_dir) if data_dir else DATA_DIR
    pool: List[Dict[str, Any]] = []

    # 1. Skill Verification Quizzes (python, sql, javascript, dsa, docker, git)
    svq_path = base / "skill_verification_quizzes.json"
    if svq_path.is_file():
        svq_data = json.loads(svq_path.read_text(encoding="utf-8"))
        for skill_group in svq_data.get("skills") or []:
            skey = str(skill_group.get("skill_key") or "").strip().lower()
            sname = str(skill_group.get("skill_name") or skey).strip()
            for q in skill_group.get("questions") or []:
                options = q.get("options") or []
                idx = q.get("correct_index")
                if len(options) >= 2 and isinstance(idx, int) and 0 <= idx < len(options):
                    pool.append(
                        {
                            "id": f"svq:{q['id']}",
                            "skill_key": skey,
                            "topic_label": sname,
                            "topic_tags": [skey, sname.lower()],
                            "question": str(q.get("question") or "").strip(),
                            "options": [str(o) for o in options],
                            "correct_index": idx,
                            "explanation": str(q.get("explanation") or "").strip(),
                            "resource_title": "",
                            "resource_url": "",
                        }
                    )

    # 2. Web Fundamentals Questions
    wf_path = base / "web_fundamentals_questions.json"
    if wf_path.is_file():
        wf_data = json.loads(wf_path.read_text(encoding="utf-8"))
        topic_titles = {
            str(t.get("key") or ""): str(t.get("title") or "")
            for t in (wf_data.get("topics") or [])
        }
        topic_to_skill = {
            "semantic_html": ("html", ["html", "semantic html", "accessibility", "frontend", "web"]),
            "css_layout": ("css", ["css", "flexbox", "grid", "layout", "frontend", "web"]),
            "js_closures_async": ("javascript", ["javascript", "closures", "async", "promises", "frontend", "web"]),
            "dom_rendering": ("javascript", ["dom", "rendering", "browser", "javascript", "frontend", "web"]),
        }
        for q in wf_data.get("questions") or []:
            choices = q.get("choices") or []
            idx = q.get("correct_index")
            tkey = str(q.get("topic") or "").strip()
            skey, tags = topic_to_skill.get(tkey, ("javascript", ["web", "frontend"]))
            if len(choices) >= 2 and isinstance(idx, int) and 0 <= idx < len(choices):
                pool.append(
                    {
                        "id": f"wf:{q['id']}",
                        "skill_key": skey,
                        "topic_label": topic_titles.get(tkey, "Web Fundamentals"),
                        "topic_tags": tags + [str(k).lower() for k in (q.get("key_concepts") or [])],
                        "question": str(q.get("question") or "").strip(),
                        "options": [str(c) for c in choices],
                        "correct_index": idx,
                        "explanation": str(q.get("model_answer") or q.get("explanation") or "").strip(),
                        "resource_title": "Web Fundamentals Practice",
                        "resource_url": "/web-fundamentals",
                    }
                )

    # 3. Cloud Fundamentals Questions
    cf_path = base / "cloud_fundamentals_questions.json"
    if cf_path.is_file():
        cf_data = json.loads(cf_path.read_text(encoding="utf-8"))
        topic_titles = {
            str(t.get("key") or ""): str(t.get("title") or "")
            for t in (cf_data.get("topics") or [])
        }
        topic_to_skill = {
            "cloud_models": ("aws", ["cloud", "aws", "cloud computing", "azure", "gcp"]),
            "virtual_machines": ("aws", ["cloud", "aws", "virtual machines", "linux", "compute"]),
            "containers": ("docker", ["docker", "containers", "kubernetes", "devops", "microservices"]),
            "serverless": ("aws", ["serverless", "aws", "cloud", "cloud computing"]),
            "storage": ("aws", ["storage", "s3", "cloud", "databases"]),
            "networking": ("linux", ["networking", "vpc", "dns", "cdn", "load balancer", "aws", "linux"]),
        }
        for q in cf_data.get("questions") or []:
            choices = q.get("choices") or []
            idx = q.get("correct_index")
            tkey = str(q.get("topic") or "").strip()
            skey, tags = topic_to_skill.get(tkey, ("aws", ["cloud"]))
            if len(choices) >= 2 and isinstance(idx, int) and 0 <= idx < len(choices):
                pool.append(
                    {
                        "id": f"cf:{q['id']}",
                        "skill_key": skey,
                        "topic_label": topic_titles.get(tkey, "Cloud Fundamentals"),
                        "topic_tags": tags + [str(k).lower() for k in (q.get("key_concepts") or [])],
                        "question": str(q.get("question") or "").strip(),
                        "options": [str(c) for c in choices],
                        "correct_index": idx,
                        "explanation": str(q.get("explanation") or "").strip(),
                        "resource_title": str(q.get("resource_title") or "Cloud Fundamentals Practice").strip(),
                        "resource_url": str(q.get("resource_url") or "/cloud-fundamentals").strip(),
                    }
                )

    # 4. Supplemental Roadmap Checkpoint Bank
    rcb_path = base / "roadmap_checkpoint_bank.json"
    if rcb_path.is_file():
        rcb_data = json.loads(rcb_path.read_text(encoding="utf-8"))
        for q in rcb_data.get("questions") or []:
            options = q.get("options") or []
            idx = q.get("correct_index")
            if len(options) >= 2 and isinstance(idx, int) and 0 <= idx < len(options):
                pool.append(
                    {
                        "id": f"rcb:{q['id']}",
                        "skill_key": str(q.get("skill_key") or "core engineering").strip().lower(),
                        "topic_label": str(q.get("skill_key") or "Core Engineering").title(),
                        "topic_tags": [str(t).lower() for t in (q.get("topic_tags") or [])],
                        "question": str(q.get("question") or "").strip(),
                        "options": [str(o) for o in options],
                        "correct_index": idx,
                        "explanation": str(q.get("explanation") or "").strip(),
                        "resource_title": str(q.get("resource_title") or "").strip(),
                        "resource_url": str(q.get("resource_url") or "").strip(),
                    }
                )

    return pool


def _normalize_resource_url(url: str) -> str:
    return (url or "").strip()


def resolve_resources_for_question(
    question: Dict[str, Any],
    week_skills: Sequence[str] = (),
    curated_resources: Sequence[Dict[str, Any]] = (),
) -> List[Dict[str, str]]:
    """Resolve matching learning resources for a checkpoint question."""
    links: List[Dict[str, str]] = []
    seen_urls: set[str] = set()

    def _add(title: str, url: str, rtype: str = "resource") -> None:
        clean_url = _normalize_resource_url(url)
        clean_title = (title or "").strip()
        if not clean_url or not clean_title or clean_url in seen_urls:
            return
        seen_urls.add(clean_url)
        links.append({"title": clean_title, "url": clean_url, "type": rtype})

    # 1. Explicit question resource link (from bank)
    if question.get("resource_url") and question.get("resource_title"):
        _add(question["resource_title"], question["resource_url"], "reference")

    # 2. Catalog lookup in data/learning_resources.json using question skill & week skills
    candidate_skills: List[str] = []
    skey = str(question.get("skill_key") or "").strip().lower()
    if skey:
        candidate_skills.append(_SKILL_RESOURCE_MAP.get(skey, skey))
    for ws in week_skills:
        low = str(ws or "").strip().lower()
        if low:
            candidate_skills.append(_SKILL_RESOURCE_MAP.get(low, ws))

    for skill_name in candidate_skills:
        for res in get_resources_for_skill(skill_name)[:2]:
            _add(
                str(res.get("title") or ""),
                str(res.get("link") or ""),
                str(res.get("type") or "guide"),
            )
        if len(links) >= 2:
            break

    # 3. Curated resources already attached to this roadmap week
    if len(links) < 2:
        for res in curated_resources or ():
            _add(
                str(res.get("title") or ""),
                str(res.get("link") or res.get("url") or ""),
                str(res.get("type") or "curated"),
            )
            if len(links) >= 2:
                break

    # 4. Practice hub link for this topic/skill
    if len(links) < 2 and skey in _INTERNAL_PRACTICE_LINKS:
        p_title, p_url = _INTERNAL_PRACTICE_LINKS[skey]
        _add(p_title, p_url, "practice")

    if not links:
        _add("Skill Verification & Topic Practice", "/skills-assessment", "practice")

    return links[:3]


def _score_question_for_week(
    question: Dict[str, Any],
    week_skills: Sequence[str],
    week_topics: Sequence[str],
) -> int:
    score = 0
    q_skill = str(question.get("skill_key") or "").lower()
    q_tags = {str(t).lower() for t in (question.get("topic_tags") or [])}
    q_tokens = _tokenize(question.get("question") or "") | q_tags | _tokenize(q_skill)

    norm_skills = [str(s or "").strip().lower() for s in week_skills if str(s or "").strip()]
    topics_text = " ".join(str(t or "") for t in week_topics).lower()
    topic_tokens = _tokenize(topics_text)

    for ws in norm_skills:
        canonical = _SKILL_RESOURCE_MAP.get(ws, ws).lower()
        if ws == q_skill or canonical == q_skill:
            score += 12
        elif ws in q_tags or any(ws in tag or tag in ws for tag in q_tags if len(tag) >= 2):
            score += 8
        elif ws in topics_text or ws in q_tokens:
            score += 5

    overlap = len(topic_tokens & q_tokens)
    score += min(overlap, 5) * 2

    # Slight preference when question bank entry carries direct reference resources
    if question.get("resource_url"):
        score += 1
    return score


def build_week_checkpoint_quiz(
    week_data: Dict[str, Any],
    *,
    include_answers: bool = False,
    data_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """
    Build a deterministic 5-question checkpoint quiz for a roadmap week with topics.
    Returns None when the week has no topics.
    """
    if not isinstance(week_data, dict):
        return None

    topics = [str(t).strip() for t in (week_data.get("topics") or []) if str(t).strip()]
    if not topics:
        return None

    skills = [str(s).strip() for s in (week_data.get("skills") or []) if str(s).strip()]
    curated_resources = list(week_data.get("curated_resources") or [])
    week_label = str(week_data.get("week") or week_data.get("week_label") or "Week").strip()
    week_id = str(week_data.get("week_id") or week_label.replace(" ", "_")).strip()

    pool = load_checkpoint_question_pool(data_dir=data_dir)
    if not pool:
        raise RoadmapCheckpointError("Checkpoint question bank is empty.", status_code=500)

    scored: List[Tuple[int, str, Dict[str, Any]]] = []
    for item in pool:
        sc = _score_question_for_week(item, skills, topics)
        scored.append((sc, item["id"], item))

    # Highest relevance first, spread across distinct topic_labels where scores tie
    scored.sort(key=lambda tup: (-tup[0], tup[1]))

    chosen: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    for _, qid, item in scored:
        if qid in seen_ids:
            continue
        seen_ids.add(qid)
        q_resources = resolve_resources_for_question(
            item,
            week_skills=skills,
            curated_resources=curated_resources,
        )
        entry: Dict[str, Any] = {
            "id": qid,
            "skill_key": item["skill_key"],
            "topic_label": item["topic_label"],
            "question": item["question"],
            "options": list(item["options"]),
            "resources": q_resources,
        }
        if include_answers:
            entry["correct_index"] = item["correct_index"]
            entry["explanation"] = item["explanation"]
        chosen.append(entry)
        if len(chosen) >= QUESTIONS_PER_CHECKPOINT:
            break

    return {
        "week_id": week_id,
        "week_label": week_label,
        "skills": skills,
        "topics": topics,
        "total_questions": len(chosen),
        "pass_mark": min(PASS_THRESHOLD_CORRECT, len(chosen)),
        "uses_ai": False,
        "questions": chosen,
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
        CREATE TABLE IF NOT EXISTS roadmap_week_checkpoints (
            student_id TEXT NOT NULL,
            analysis_id TEXT NOT NULL,
            week_id TEXT NOT NULL,
            week_label TEXT NOT NULL,
            score INTEGER NOT NULL,
            total_questions INTEGER NOT NULL,
            percentage REAL NOT NULL,
            passed INTEGER NOT NULL,
            recommendation TEXT NOT NULL,
            recommendation_message TEXT NOT NULL,
            question_ids_json TEXT NOT NULL,
            answers_json TEXT NOT NULL,
            missed_questions_json TEXT NOT NULL,
            submitted_at TEXT NOT NULL,
            PRIMARY KEY (student_id, analysis_id, week_id)
        )
        """
    )
    conn.commit()
    return conn


def _row_to_result_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "analysis_id": str(row["analysis_id"]),
        "week_id": str(row["week_id"]),
        "week_label": str(row["week_label"]),
        "score": int(row["score"]),
        "total_questions": int(row["total_questions"]),
        "percentage": float(row["percentage"]),
        "passed": bool(row["passed"]),
        "recommendation": str(row["recommendation"]),
        "recommendation_message": str(row["recommendation_message"]),
        "question_ids": json.loads(row["question_ids_json"] or "[]"),
        "answers": json.loads(row["answers_json"] or "{}"),
        "missed_questions": json.loads(row["missed_questions_json"] or "[]"),
        "submitted_at": str(row["submitted_at"]),
    }


def get_stored_checkpoints(
    *,
    analysis_id: str,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Return stored checkpoint results keyed by week_id for this analysis and student/session."""
    clean_aid = str(analysis_id or "").strip() or "default"
    owner = str(student_id or "").strip()

    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            rows = conn.execute(
                """
                SELECT * FROM roadmap_week_checkpoints
                WHERE student_id = ? AND analysis_id = ?
                ORDER BY submitted_at DESC
                """,
                (owner, clean_aid),
            ).fetchall()
            return {str(r["week_id"]): _row_to_result_dict(r) for r in rows}
        finally:
            conn.close()

    if session_store is not None:
        all_saved = session_store.get(_SESSION_RESULTS_KEY)
        if isinstance(all_saved, dict):
            bucket = all_saved.get(clean_aid)
            if isinstance(bucket, dict):
                return copy.deepcopy(bucket)
    return {}


def grade_and_save_checkpoint_submission(
    *,
    payload: Dict[str, Any],
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data_dir: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Grade a 5-question roadmap checkpoint purely from the local question bank,
    suggest repeating or moving on, link missed questions to resources, and persist the result.
    """
    if not isinstance(payload, dict):
        raise RoadmapCheckpointError("Invalid checkpoint submission payload.")

    analysis_id = str(payload.get("analysis_id") or "").strip() or "default"
    week_label = str(payload.get("week_label") or payload.get("week") or "").strip()
    week_id = str(payload.get("week_id") or week_label.replace(" ", "_")).strip()
    if not week_id:
        raise RoadmapCheckpointError("week_id is required.")

    raw_answers = payload.get("answers")
    if not isinstance(raw_answers, dict) or not raw_answers:
        raise RoadmapCheckpointError("Please answer all checkpoint questions before submitting.")

    pool = load_checkpoint_question_pool(data_dir=data_dir)
    pool_by_id = {q["id"]: q for q in pool}

    question_ids = payload.get("question_ids")
    if not isinstance(question_ids, list) or not question_ids:
        question_ids = list(raw_answers.keys())

    week_skills = [str(s).strip() for s in (payload.get("skills") or []) if str(s).strip()]
    curated_resources = list(payload.get("curated_resources") or [])

    score = 0
    graded_count = 0
    clean_answers: Dict[str, Optional[int]] = {}
    missed_questions: List[Dict[str, Any]] = []

    for qid in question_ids:
        q_item = pool_by_id.get(str(qid))
        if not q_item:
            raise RoadmapCheckpointError(f"Unknown checkpoint question ID: {qid}")

        raw_choice = raw_answers.get(str(qid))
        selected_idx: Optional[int]
        try:
            selected_idx = int(raw_choice) if raw_choice is not None and raw_choice != "" else None
        except (TypeError, ValueError):
            selected_idx = None

        if selected_idx is None:
            raise RoadmapCheckpointError("Please answer all checkpoint questions before submitting.")

        graded_count += 1
        clean_answers[str(qid)] = selected_idx
        correct_idx = int(q_item["correct_index"])
        options = list(q_item["options"])

        if selected_idx == correct_idx:
            score += 1
        else:
            selected_text = (
                options[selected_idx] if 0 <= selected_idx < len(options) else "No answer"
            )
            correct_text = options[correct_idx] if 0 <= correct_idx < len(options) else ""
            missed_questions.append(
                {
                    "id": q_item["id"],
                    "topic_label": q_item["topic_label"],
                    "question": q_item["question"],
                    "selected_index": selected_idx,
                    "selected_answer": selected_text,
                    "correct_index": correct_idx,
                    "correct_answer": correct_text,
                    "explanation": q_item["explanation"],
                    "resources": resolve_resources_for_question(
                        q_item,
                        week_skills=week_skills,
                        curated_resources=curated_resources,
                    ),
                }
            )

    if graded_count == 0:
        raise RoadmapCheckpointError("No valid checkpoint questions were submitted.")

    percentage = round((score / graded_count) * 100.0, 1)
    pass_mark = min(PASS_THRESHOLD_CORRECT, graded_count)
    passed = score >= pass_mark
    recommendation = "move_on" if passed else "repeat_week"
    if passed:
        recommendation_message = (
            f"Strong checkpoint result ({score}/{graded_count}, {percentage}%). "
            "You understood this week's concepts and are ready to move on to the next week."
        )
    else:
        recommendation_message = (
            f"Scored {score}/{graded_count} ({percentage}%). "
            f"Review the resources linked for your {len(missed_questions)} missed question(s) and "
            "repeat this week's key topics before moving on."
        )

    now_iso = utc_now_iso()
    result = {
        "analysis_id": analysis_id,
        "week_id": week_id,
        "week_label": week_label or week_id.replace("_", " "),
        "score": score,
        "total_questions": graded_count,
        "percentage": percentage,
        "passed": passed,
        "recommendation": recommendation,
        "recommendation_message": recommendation_message,
        "question_ids": [str(q) for q in question_ids],
        "answers": clean_answers,
        "missed_questions": missed_questions,
        "submitted_at": now_iso,
    }

    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            conn.execute(
                """
                INSERT INTO roadmap_week_checkpoints (
                    student_id, analysis_id, week_id, week_label, score, total_questions,
                    percentage, passed, recommendation, recommendation_message,
                    question_ids_json, answers_json, missed_questions_json, submitted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(student_id, analysis_id, week_id) DO UPDATE SET
                    week_label = excluded.week_label,
                    score = excluded.score,
                    total_questions = excluded.total_questions,
                    percentage = excluded.percentage,
                    passed = excluded.passed,
                    recommendation = excluded.recommendation,
                    recommendation_message = excluded.recommendation_message,
                    question_ids_json = excluded.question_ids_json,
                    answers_json = excluded.answers_json,
                    missed_questions_json = excluded.missed_questions_json,
                    submitted_at = excluded.submitted_at
                """,
                (
                    owner,
                    analysis_id,
                    week_id,
                    result["week_label"],
                    score,
                    graded_count,
                    percentage,
                    int(passed),
                    recommendation,
                    recommendation_message,
                    json.dumps(result["question_ids"]),
                    json.dumps(clean_answers),
                    json.dumps(missed_questions),
                    now_iso,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    elif session_store is not None:
        all_saved = session_store.get(_SESSION_RESULTS_KEY)
        if not isinstance(all_saved, dict):
            all_saved = {}
        bucket = all_saved.get(analysis_id)
        if not isinstance(bucket, dict):
            bucket = {}
        bucket[week_id] = result
        all_saved[analysis_id] = bucket
        session_store[_SESSION_RESULTS_KEY] = all_saved

    return result


def attach_checkpoints_to_roadmap(
    plan: Optional[Iterable[Dict[str, Any]]],
    *,
    analysis_id: str,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data_dir: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Attach a 5-question checkpoint quiz (`checkpoint_quiz`) and any saved result
    (`checkpoint_result`) to every week in `plan` that has topics.
    """
    saved_map = get_stored_checkpoints(
        analysis_id=analysis_id,
        student_id=student_id,
        session_store=session_store,
        db_path=db_path,
    )
    if not plan:
        return saved_map

    for wk in plan:
        if not isinstance(wk, dict):
            continue
        quiz = build_week_checkpoint_quiz(wk, include_answers=False, data_dir=data_dir)
        wk["checkpoint_quiz"] = quiz
        if quiz is not None:
            wk["checkpoint_result"] = saved_map.get(quiz["week_id"])
        else:
            wk["checkpoint_result"] = None

    return saved_map
