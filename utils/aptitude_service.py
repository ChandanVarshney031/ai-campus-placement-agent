"""
Timed Aptitude Practice & Diagnostic Service (#426)
===================================================
Provides timed aptitude and coding practice assessments across:
- Quantitative Aptitude
- Logical Reasoning
- Verbal Ability
- Basic Data Structures

Features:
1. Curated original question bank loaded from data/aptitude_questions.json.
2. Topic choices & Difficulty selector (Easy, Medium, Hard, Mixed).
3. Strict question validation verifying every question has exactly one correct option.
4. Client sanitization (answers/explanations omitted during test taking).
5. Accurate scoring, topic-wise diagnostic breakdowns, and explanation generation.
6. Identification of weakest topics (<60% accuracy or lowest score) at the end.
7. Integration with SQLite persistence and per-student attempt tracking.
"""

import os
import json
import uuid
import random
import logging
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Constants
DEFAULT_TIME_LIMIT_SECONDS = 600  # 10 minutes default
DEFAULT_TEST_QUESTIONS = 10
WEAK_TOPIC_THRESHOLD_PCT = 60.0

VALID_CATEGORIES = {
    "all": "Comprehensive Drive Test (All Categories)",
    "quantitative": "Quantitative Aptitude",
    "logical_reasoning": "Logical Reasoning",
    "verbal_ability": "Verbal Ability",
    "data_structures": "Basic Data Structures",
}
# Backward-compatibility alias
APTITUDE_CATEGORIES = VALID_CATEGORIES

VALID_DIFFICULTIES = {"all", "easy", "medium", "hard"}

CATEGORY_ALIASES = {
    "basic_data_structures": "data_structures",
    "dsa": "data_structures",
    "data_structure": "data_structures",
    "coding": "data_structures",
    "quant": "quantitative",
    "quantitative_aptitude": "quantitative",
    "logical": "logical_reasoning",
    "reasoning": "logical_reasoning",
    "verbal": "verbal_ability",
}

QUESTIONS_FILE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "aptitude_questions.json"
)

# In-memory cached questions
_CACHED_QUESTIONS: Optional[List[Dict[str, Any]]] = None


def normalize_category_name(category: Optional[str]) -> str:
    """Normalizes category name resolving common aliases."""
    raw = (category or "all").strip().lower().replace("-", "_").replace(" ", "_")
    if raw in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[raw]
    if raw in VALID_CATEGORIES:
        return raw
    return "all"


def validate_question_has_single_correct_option(question: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Validation check: Verifies that a question has:
    1. Valid non-empty question statement.
    2. List of options with at least 2 distinct choices.
    3. Exactly ONE option matching the specified answer (case-insensitive).
    4. Non-empty explanation.
    """
    if not isinstance(question, dict):
        return False, "Question must be a dictionary."

    q_text = question.get("question")
    if not q_text or not str(q_text).strip():
        return False, "Question text is required."

    options = question.get("options")
    if not isinstance(options, list) or len(options) < 2:
        return False, f"Question '{question.get('id', 'unknown')}' must have at least 2 options."

    cleaned_options = [str(opt).strip() for opt in options]
    if any(not opt for opt in cleaned_options):
        return False, f"Question '{question.get('id', 'unknown')}' has empty option strings."

    lower_options = [opt.lower() for opt in cleaned_options]
    if len(set(lower_options)) != len(lower_options):
        return False, f"Question '{question.get('id', 'unknown')}' contains duplicate options: {options}."

    answer = question.get("answer")
    if answer is None or not str(answer).strip():
        return False, f"Question '{question.get('id', 'unknown')}' must specify a correct answer."

    cleaned_answer = str(answer).strip().lower()
    matching_indices = [idx for idx, opt in enumerate(lower_options) if opt == cleaned_answer]

    if len(matching_indices) == 0:
        return False, f"Question '{question.get('id', 'unknown')}' answer '{answer}' is not in options: {options}."
    elif len(matching_indices) > 1:
        return False, f"Question '{question.get('id', 'unknown')}' has multiple options matching answer '{answer}'."

    explanation = question.get("explanation")
    if not explanation or not str(explanation).strip():
        return False, f"Question '{question.get('id', 'unknown')}' must include an explanation."

    return True, "Valid question with exactly one correct option."


def validate_question(question: Dict[str, Any]) -> bool:
    """Convenience boolean helper for validate_question_has_single_correct_option."""
    is_valid, _ = validate_question_has_single_correct_option(question)
    return is_valid


def load_aptitude_questions(force_reload: bool = False) -> List[Dict[str, Any]]:
    """
    Loads curated aptitude and data structure questions from data/aptitude_questions.json.
    Validates each loaded question to ensure exactly one correct option exists.
    Returns list of valid question dictionaries with fallback defaults if missing.
    """
    global _CACHED_QUESTIONS
    if _CACHED_QUESTIONS is not None and not force_reload:
        return _CACHED_QUESTIONS

    if os.path.exists(QUESTIONS_FILE_PATH):
        try:
            with open(QUESTIONS_FILE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and len(data) > 0:
                    valid_list = []
                    for q in data:
                        ok, msg = validate_question_has_single_correct_option(q)
                        if ok:
                            valid_list.append(q)
                        else:
                            logger.warning(f"Excluding invalid question from bank: {msg}")
                    if valid_list:
                        _CACHED_QUESTIONS = valid_list
                        return _CACHED_QUESTIONS
        except Exception as e:
            logger.error(f"Error loading aptitude questions from {QUESTIONS_FILE_PATH}: {e}")

    # Minimal fallback in case file is temporarily missing
    _CACHED_QUESTIONS = [
        {
            "id": "quant_fallback_01",
            "category": "quantitative",
            "category_label": "Quantitative Aptitude",
            "topic": "Time and Work",
            "difficulty": "medium",
            "question": "A can complete a task in 10 days and B in 15 days. How many days will they take working together?",
            "options": ["5 days", "6 days", "7 days", "8 days"],
            "answer": "6 days",
            "explanation": "Combined 1-day work = 1/10 + 1/15 = 5/30 = 1/6. Therefore, together they take 6 days."
        },
        {
            "id": "logical_fallback_01",
            "category": "logical_reasoning",
            "category_label": "Logical Reasoning",
            "topic": "Blood Relations",
            "difficulty": "easy",
            "question": "A is B's brother. C is B's mother. How is C related to A?",
            "options": ["Mother", "Aunt", "Sister", "Grandmother"],
            "answer": "Mother",
            "explanation": "Since A and B are siblings and C is B's mother, C is also A's mother."
        },
        {
            "id": "verbal_fallback_01",
            "category": "verbal_ability",
            "category_label": "Verbal Ability",
            "topic": "Synonyms",
            "difficulty": "easy",
            "question": "Choose the word most nearly synonymous with 'TRANSIENT':",
            "options": ["Permanent", "Ephemeral", "Enduring", "Perpetual"],
            "answer": "Ephemeral",
            "explanation": "'Transient' and 'Ephemeral' both mean lasting for a very short time."
        },
        {
            "id": "dsa_fallback_01",
            "category": "data_structures",
            "category_label": "Basic Data Structures",
            "topic": "Arrays and Strings",
            "difficulty": "easy",
            "question": "What is the worst-case time complexity to access an element by its index in a contiguous array?",
            "options": ["O(1)", "O(log n)", "O(n)", "O(n log n)"],
            "answer": "O(1)",
            "explanation": "Arrays store elements in contiguous memory locations, allowing O(1) index access via direct address arithmetic."
        }
    ]
    return _CACHED_QUESTIONS


def get_question_by_id(question_id: str) -> Optional[Dict[str, Any]]:
    """Retrieves a single aptitude question by its ID."""
    all_q = load_aptitude_questions()
    for q in all_q:
        if q.get("id") == question_id:
            return q
    return None


def get_questions_by_category(category: str) -> List[Dict[str, Any]]:
    """Filters questions by category ('quantitative', 'logical_reasoning', 'verbal_ability', 'data_structures')."""
    clean_cat = normalize_category_name(category)
    all_q = load_aptitude_questions()
    if clean_cat == "all":
        return all_q
    return [q for q in all_q if q.get("category", "").lower() == clean_cat]


def get_available_topics() -> Dict[str, List[str]]:
    """Returns a dictionary mapping each category to its unique subtopics."""
    all_q = load_aptitude_questions()
    topics_map: Dict[str, List[str]] = {}
    for cat in VALID_CATEGORIES:
        if cat == "all":
            continue
        topics_map[cat] = sorted(list(set(
            q.get("topic", "General") for q in all_q if q.get("category") == cat
        )))
    return topics_map


def get_supported_difficulties() -> List[str]:
    """Returns supported difficulty levels."""
    return ["all", "easy", "medium", "hard"]


def validate_all_questions_in_bank(force_reload: bool = False) -> Dict[str, Any]:
    """
    Audits every question in the question bank, asserting that every question has exactly one correct option.
    Returns status and list of invalid questions if any.
    """
    questions = load_aptitude_questions(force_reload=force_reload)
    invalid_questions = []

    for q in questions:
        ok, msg = validate_question_has_single_correct_option(q)
        if not ok:
            invalid_questions.append({
                "id": q.get("id", "unknown"),
                "reason": msg
            })

    return {
        "valid": len(invalid_questions) == 0,
        "total_questions": len(questions),
        "invalid_count": len(invalid_questions),
        "invalid_questions": invalid_questions
    }


def generate_aptitude_test_set(
    category: str = "all",
    num_questions: int = DEFAULT_TEST_QUESTIONS,
    time_limit_seconds: Optional[int] = None,
    difficulty: Optional[str] = None,
    topic: Optional[str] = None,
    student_id: Optional[str] = None,
    exclude_recent_sessions: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generates a timed practice question set by topic choice and difficulty.
    Validates that every selected question has exactly one correct option.
    Sanitizes question payloads by removing correct answers and explanations before sending to client.

    Parameters:
        category: "all", "quantitative", "logical_reasoning", "verbal_ability", "data_structures"
        num_questions: Number of questions requested (default 10)
        time_limit_seconds: Optional custom time limit (defaults to 60s per question)
        difficulty: "all", "easy", "medium", "hard"
        topic: Optional specific subtopic name (e.g. "Arrays", "Time and Work")

    Returns:
        Dict containing test_id, category, difficulty, time_limit_seconds, total_questions, and questions list.
    """
    clean_cat = normalize_category_name(category)
    clean_diff = (difficulty or "all").strip().lower()
    if clean_diff not in VALID_DIFFICULTIES:
        clean_diff = "all"

    all_questions = load_aptitude_questions()

    # Step 1: Filter by category
    if clean_cat == "all":
        candidate_pool = all_questions
    else:
        candidate_pool = [q for q in all_questions if q.get("category", "").lower() == clean_cat]
        if not candidate_pool:
            candidate_pool = all_questions

    # Step 2: Filter by specific subtopic if specified
    if topic and str(topic).strip().lower() != "all":
        clean_top = str(topic).strip().lower()
        topic_matched = [q for q in candidate_pool if clean_top in q.get("topic", "").lower()]
        if topic_matched:
            candidate_pool = topic_matched

    # Step 3: Filter by difficulty selector
    if clean_diff != "all":
        diff_matched = [q for q in candidate_pool if q.get("difficulty", "").lower() == clean_diff]
        # If enough questions match the requested difficulty, use them
        if len(diff_matched) >= num_questions:
            candidate_pool = diff_matched
        elif diff_matched:
            # Prioritize matching difficulty questions, then fill from remainder
            chosen_diff = diff_matched
            remaining_needed = num_questions - len(chosen_diff)
            other_pool = [q for q in candidate_pool if q not in chosen_diff]
            additional = random.sample(other_pool, min(len(other_pool), remaining_needed)) if other_pool else []
            candidate_pool = chosen_diff + additional

    # Step 4: Sample questions (excluding last N sessions per student when student_id is supplied #2943)
    def _pick_from_pool(pool_items: List[Dict[str, Any]], k_count: int) -> List[Dict[str, Any]]:
        if k_count <= 0 or not pool_items:
            return []
        if student_id:
            from utils.practice_question_history_service import select_non_repeating_questions

            return select_non_repeating_questions(
                student_id=student_id,
                practice_scope="aptitude",
                candidates=pool_items,
                count=k_count,
                exclude_recent_sessions=exclude_recent_sessions,
                record_selection=False,
                db_path=db_path,
            )
        return random.sample(pool_items, min(len(pool_items), k_count))

    if clean_cat == "all" and not topic and clean_diff == "all":
        # Balanced sampling across all 4 categories
        active_cats = ["quantitative", "logical_reasoning", "verbal_ability", "data_structures"]
        chosen = []
        target_each = max(1, num_questions // len(active_cats))

        for c in active_cats:
            c_pool = [q for q in candidate_pool if q.get("category") == c]
            if c_pool:
                chosen.extend(_pick_from_pool(c_pool, min(len(c_pool), target_each)))

        # Fill remaining if needed
        remaining_needed = num_questions - len(chosen)
        if remaining_needed > 0:
            already_chosen_ids = {q["id"] for q in chosen}
            pool_remaining = [q for q in candidate_pool if q["id"] not in already_chosen_ids]
            if pool_remaining:
                chosen.extend(_pick_from_pool(pool_remaining, min(len(pool_remaining), remaining_needed)))
    else:
        k = min(len(candidate_pool), num_questions)
        chosen = _pick_from_pool(candidate_pool, k)

    # Step 5: STRICT VALIDATION - Check that EVERY generated question has exactly one correct option
    verified_chosen = []
    for q in chosen:
        ok, msg = validate_question_has_single_correct_option(q)
        if ok:
            verified_chosen.append(q)
        else:
            logger.error(f"Generated question failed single-correct-option check: {msg}")

    # If any were rejected, fill with valid questions from all_questions
    if len(verified_chosen) < num_questions and len(all_questions) > len(verified_chosen):
        v_ids = {q["id"] for q in verified_chosen}
        fallback_pool = [q for q in all_questions if q["id"] not in v_ids and validate_question(q)]
        needed = num_questions - len(verified_chosen)
        if fallback_pool:
            verified_chosen.extend(_pick_from_pool(fallback_pool, min(len(fallback_pool), needed)))

    # Guarantee validation assertion holds for 100% of generated questions
    for q in verified_chosen:
        is_single_opt, err = validate_question_has_single_correct_option(q)
        if not is_single_opt:
            raise ValueError(f"Integrity check failed: Question {q.get('id')} does not have exactly one correct option: {err}")

    test_id = f"test_{uuid.uuid4().hex[:10]}"
    if student_id and verified_chosen:
        from utils.practice_question_history_service import record_question_exposures

        record_question_exposures(
            student_id=student_id,
            practice_scope="aptitude",
            question_ids=[q["id"] for q in verified_chosen],
            session_id=test_id,
            db_path=db_path,
        )

    # Calculate reasonable time limit if not specified (approx 60s per question)
    calc_time_limit = time_limit_seconds if time_limit_seconds is not None else (len(verified_chosen) * 60)

    # Sanitize questions: strip answer and explanation from student payload
    sanitized_questions = []
    for idx, q in enumerate(verified_chosen):
        sanitized_questions.append({
            "index": idx + 1,
            "id": q["id"],
            "category": q["category"],
            "category_label": q.get("category_label", VALID_CATEGORIES.get(q["category"], q["category"].replace("_", " ").title())),
            "topic": q.get("topic", "General"),
            "difficulty": q.get("difficulty", "medium"),
            "question": q["question"],
            "options": q["options"]
        })

    return {
        "test_id": test_id,
        "category": clean_cat,
        "category_label": VALID_CATEGORIES.get(clean_cat, "Aptitude Assessment"),
        "difficulty": clean_diff,
        "topic": topic or "all",
        "time_limit_seconds": calc_time_limit,
        "total_questions": len(sanitized_questions),
        "questions": sanitized_questions,
        "question_ids": [q["id"] for q in sanitized_questions]
    }


def evaluate_aptitude_submission(
    question_ids: List[str],
    answers: Dict[str, str],
    time_taken_seconds: int,
    time_limit_seconds: int,
    timed_out: bool = False,
    test_category: str = "all",
    question_timings: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Evaluates a candidate's aptitude test submission against the master question bank.

    Calculates:
    1. Overall score and percentage.
    2. Per-topic accuracy and weakest topics identification (<60% accuracy or lowest score).
    3. Per-category accuracy summary.
    4. Comprehensive question review with user choice, single correct answer, correctness flag, and explanation.
    """
    all_questions_map = {q["id"]: q for q in load_aptitude_questions()}
    timings_map = question_timings if isinstance(question_timings, dict) else {}
    from utils.question_timing_service import analyze_question_timing, coerce_question_seconds

    total_questions = len(question_ids)
    correct_count = 0
    incorrect_count = 0
    unattempted_count = 0

    question_reviews = []
    topic_aggregates: Dict[str, Dict[str, Any]] = {}
    category_aggregates: Dict[str, Dict[str, Any]] = {}

    for idx, q_id in enumerate(question_ids):
        master_q = all_questions_map.get(q_id)
        if not master_q:
            continue

        topic = master_q.get("topic", "General")
        category = master_q.get("category", "quantitative")
        correct_answer = master_q.get("answer", "")
        explanation = master_q.get("explanation", "")

        user_answer = answers.get(q_id)
        if user_answer is not None and str(user_answer).strip():
            user_choice = str(user_answer).strip()
            is_correct = (user_choice.lower() == correct_answer.lower())
            if is_correct:
                correct_count += 1
            else:
                incorrect_count += 1
        else:
            user_choice = None
            is_correct = False
            unattempted_count += 1

        # Track topic aggregates
        if topic not in topic_aggregates:
            topic_aggregates[topic] = {
                "topic": topic,
                "category": category,
                "total": 0,
                "correct": 0
            }
        topic_aggregates[topic]["total"] += 1
        if is_correct:
            topic_aggregates[topic]["correct"] += 1

        # Track category aggregates
        if category not in category_aggregates:
            category_aggregates[category] = {
                "category": category,
                "category_label": master_q.get("category_label", VALID_CATEGORIES.get(category, category.replace("_", " ").title())),
                "total": 0,
                "correct": 0
            }
        category_aggregates[category]["total"] += 1
        if is_correct:
            category_aggregates[category]["correct"] += 1

        q_time_spent = coerce_question_seconds(timings_map.get(q_id))

        question_reviews.append({
            "index": idx + 1,
            "id": q_id,
            "category": category,
            "category_label": master_q.get("category_label", VALID_CATEGORIES.get(category, category.replace("_", " ").title())),
            "topic": topic,
            "question": master_q.get("question", ""),
            "options": master_q.get("options", []),
            "user_answer": user_choice,
            "correct_answer": correct_answer,
            "is_correct": is_correct,
            "is_unattempted": (user_choice is None),
            "time_spent_seconds": q_time_spent,
            "explanation": explanation
        })

    # Compute overall score percentage
    score_percentage = round((correct_count / total_questions) * 100.0, 1) if total_questions > 0 else 0.0

    # Format topic accuracy and detect weak topics (<60% accuracy)
    from utils.formula_sheet_service import get_formula_sheet_for_topic

    topic_accuracy = {}
    weak_topics = []
    all_topic_summaries = []

    for topic_name, data in topic_aggregates.items():
        tot = data["total"]
        corr = data["correct"]
        acc = round((corr / tot) * 100.0, 1) if tot > 0 else 0.0
        is_weak = (acc < WEAK_TOPIC_THRESHOLD_PCT)
        sheet = get_formula_sheet_for_topic(topic_name)
        sheet_slug = sheet["slug"] if sheet else None
        sheet_url = sheet["url"] if sheet else None
        topic_accuracy[topic_name] = {
            "topic": topic_name,
            "category": data["category"],
            "total": tot,
            "correct": corr,
            "accuracy_percentage": acc,
            "is_weak": is_weak,
            "formula_sheet_slug": sheet_slug,
            "formula_sheet_url": sheet_url,
        }
        topic_summary = {
            "topic": topic_name,
            "category": data["category"],
            "total": tot,
            "correct": corr,
            "accuracy_percentage": acc,
            "is_weak": is_weak,
            "formula_sheet_slug": sheet_slug,
            "formula_sheet_url": sheet_url,
            "recommendation": f"Accuracy in {topic_name} is {acc}%. Strengthen foundational concepts and practice speed drills."
        }
        all_topic_summaries.append(topic_summary)
        if is_weak:
            weak_topics.append(topic_summary)

    # Sort weak topics by lowest accuracy first, then by total questions descending
    weak_topics.sort(key=lambda x: (x["accuracy_percentage"], -x["total"]))
    all_topic_summaries.sort(key=lambda x: (x["accuracy_percentage"], -x["total"]))

    # Weakest topics: if any < 60%, they are weak_topics. If all >= 60% but < 100%, show lowest.
    weakest_topics = weak_topics if weak_topics else [t for t in all_topic_summaries if t["accuracy_percentage"] < 100.0]

    # Format category accuracy
    category_accuracy = {}
    for cat_name, data in category_aggregates.items():
        tot = data["total"]
        corr = data["correct"]
        acc = round((corr / tot) * 100.0, 1) if tot > 0 else 0.0
        category_accuracy[cat_name] = {
            "category": cat_name,
            "category_label": data["category_label"],
            "total": tot,
            "correct": corr,
            "accuracy_percentage": acc
        }

    # Performance Verdict
    if score_percentage >= 80:
        verdict = "Excellent! You are campus drive ready in this aptitude segment."
        verdict_badge = "success"
    elif score_percentage >= 60:
        verdict = "Good attempt! Target your weak topics below to achieve high placement percentiles."
        verdict_badge = "primary"
    else:
        verdict = "Needs improvement. Prioritize focused topic drills and practice time management."
        verdict_badge = "warning"

    target_per_q = round(time_limit_seconds / total_questions, 1) if (total_questions > 0 and time_limit_seconds > 0) else 60.0
    timing_analysis = analyze_question_timing(
        [
            {
                "question_number": r["index"],
                "question_id": r["id"],
                "section": r["category"],
                "section_label": r["category_label"],
                "topic": r["topic"],
                "prompt": r["question"],
                "is_correct": r["is_correct"],
                "attempted": not r["is_unattempted"],
                "time_spent_seconds": r["time_spent_seconds"],
            }
            for r in question_reviews
        ],
        target_seconds_per_question=target_per_q,
    )

    return {
        "test_category": test_category,
        "total_questions": total_questions,
        "correct_count": correct_count,
        "incorrect_count": incorrect_count,
        "unattempted_count": unattempted_count,
        "score_percentage": score_percentage,
        "time_taken_seconds": time_taken_seconds,
        "time_limit_seconds": time_limit_seconds,
        "timed_out": bool(timed_out),
        "verdict": verdict,
        "verdict_badge": verdict_badge,
        "topic_accuracy": topic_accuracy,
        "weak_topics": weak_topics,
        "weakest_topics": weakest_topics,
        "category_accuracy": category_accuracy,
        "timing_analysis": timing_analysis,
        "reviews": question_reviews
    }


def record_and_evaluate_aptitude_test(
    student_id: str,
    question_ids: List[str],
    answers: Dict[str, str],
    time_taken_seconds: int,
    time_limit_seconds: int,
    timed_out: bool = False,
    test_category: str = "all",
    attempt_id: Optional[str] = None,
    question_timings: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Evaluates a student's aptitude test submission and persists the record into SQLite.
    Returns both the saved database record and full evaluation report with weakest topics.
    """
    from utils.database import save_aptitude_attempt

    evaluation = evaluate_aptitude_submission(
        question_ids=question_ids,
        answers=answers,
        time_taken_seconds=time_taken_seconds,
        time_limit_seconds=time_limit_seconds,
        timed_out=timed_out,
        test_category=test_category,
        question_timings=question_timings,
    )

    saved_attempt = save_aptitude_attempt(
        student_id=student_id or "default_student",
        test_category=test_category,
        total_questions=evaluation["total_questions"],
        correct_count=evaluation["correct_count"],
        score_percentage=evaluation["score_percentage"],
        time_taken_seconds=evaluation["time_taken_seconds"],
        time_limit_seconds=evaluation["time_limit_seconds"],
        timed_out=evaluation["timed_out"],
        topic_accuracy_json=json.dumps(evaluation["topic_accuracy"]),
        weak_topics_json=json.dumps(evaluation["weak_topics"]),
        results_json=json.dumps(evaluation),
        attempt_id=attempt_id
    )

    return {
        "status": "success",
        "attempt": saved_attempt,
        "evaluation": evaluation
    }


def get_student_aptitude_summary(student_id: str) -> Dict[str, Any]:
    """
    Computes aggregated aptitude performance summary for the student's dashboard.
    Returns test count, average score, and top weak topics.
    """
    from utils.database import get_student_aptitude_attempts, get_student_weak_aptitude_topics

    attempts = get_student_aptitude_attempts(student_id, limit=20)
    weak_topics = get_student_weak_aptitude_topics(student_id, threshold=WEAK_TOPIC_THRESHOLD_PCT)

    if not attempts:
        return {
            "has_attempts": False,
            "total_attempts": 0,
            "average_score": 0.0,
            "weak_topics": [],
            "recent_score": None
        }

    total_pct = sum(float(a.get("score_percentage", 0.0)) for a in attempts)
    avg_score = round(total_pct / len(attempts), 1)
    recent_score = attempts[0].get("score_percentage", 0.0)

    return {
        "has_attempts": True,
        "total_attempts": len(attempts),
        "average_score": avg_score,
        "recent_score": recent_score,
        "weak_topics": weak_topics[:5],
        "latest_attempt": attempts[0]
    }
