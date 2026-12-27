"""
Portal Short-Answer Length Shortener Service (#2442)
====================================================
Shortens student answers to strict character limits (100, 250, 500, or custom)
or word limits while preserving key points, reporting what points were removed,
and warning whenever a tight limit drops important metrics, skills, or facts.

Includes a complete rule-based shortening engine that works with zero AI calls
and never mutates or overwrites the student's original text.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

PRESET_CHAR_LIMITS: Tuple[int, ...] = (100, 250, 500)
MIN_CHAR_LIMIT = 20
MAX_CHAR_LIMIT = 5000
MIN_WORD_LIMIT = 3
MAX_WORD_LIMIT = 1000
MAX_ORIGINAL_CHARS = 8000

_FILLER_OPENERS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^\s*(?:to be completely honest|honestly speaking|to be honest|in my opinion|in my humble opinion|as a matter of fact|actually|basically|essentially|well|so),?\s+", re.IGNORECASE), ""),
    (re.compile(r"\b(?:i would like to state that|i would like to mention that|it is worth noting that|i strongly believe that|i believe that|i feel that)\s+", re.IGNORECASE), ""),
    (re.compile(r"\b(?:throughout my academic journey|over the course of my studies|during my time at college),?\s+", re.IGNORECASE), ""),
    (re.compile(r"\s*,?\s*(?:thank you for your time and consideration|thank you for considering my application)\.?\s*$", re.IGNORECASE), ""),
)

_VERBOSE_REPLACEMENTS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bin order to\b", re.IGNORECASE), "to"),
    (re.compile(r"\bdue to the fact that\b", re.IGNORECASE), "because"),
    (re.compile(r"\bfor the purpose of\b", re.IGNORECASE), "for"),
    (re.compile(r"\bwith the help of\b", re.IGNORECASE), "using"),
    (re.compile(r"\ba large number of\b", re.IGNORECASE), "many"),
    (re.compile(r"\ba wide variety of\b", re.IGNORECASE), "diverse"),
    (re.compile(r"\bwas responsible for\b", re.IGNORECASE), "led"),
    (re.compile(r"\bat the present time\b", re.IGNORECASE), "now"),
    (re.compile(r"\bin the near future\b", re.IGNORECASE), "soon"),
    (re.compile(r"\bmake use of\b", re.IGNORECASE), "use"),
    (re.compile(r"\bcapable of\b", re.IGNORECASE), "able to"),
    (re.compile(r"\bon a daily basis\b", re.IGNORECASE), "daily"),
)

_STRONG_VERB_RE = re.compile(
    r"\b(?:built|developed|designed|implemented|engineered|created|led|managed|optimized|reduced|improved|increased|automated|shipped|delivered|analyzed|deployed|architected|solved|achieved)\b",
    re.IGNORECASE,
)
_METRIC_TOKEN_RE = re.compile(r"\b\d+(?:[.,]\d+)?(?:\+|%|x|ms|s|k|m|hr|hrs|days|months|years)?\b", re.IGNORECASE)
_TECH_OR_PROPER_RE = re.compile(r"\b(?:[A-Z][A-Za-z0-9.+#/-]{1,}|SQL|API|APIs|REST|CI/CD|AWS|GCP|Git|HTML|CSS)\b")
_AVAILABILITY_RE = re.compile(r"\b(?:notice period|immediate joiner|available|relocate|relocation|cgpa|backlog)\b", re.IGNORECASE)

_STOPWORDS = frozenset(
    {
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "as", "is", "are", "was", "were", "be",
        "been", "being", "have", "has", "had", "do", "does", "did", "that",
        "this", "these", "those", "it", "its", "my", "our", "your", "i", "we",
        "very", "really", "also", "which", "who", "into", "using",
    }
)


class AnswerShortenerError(Exception):
    """Raised when shortener input text or length limit is invalid."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _normalize_whitespace(text: str) -> str:
    cleaned = re.sub(r"[ \t]+", " ", str(text or "").replace("\r\n", "\n").replace("\r", "\n"))
    cleaned = re.sub(r"\n{2,}", "\n", cleaned)
    return cleaned.strip()


def _count_measure(text: str, limit_type: str) -> int:
    if limit_type == "words":
        return len(text.split())
    return len(text)


def _fits_limit(text: str, limit_type: str, limit_value: int) -> bool:
    return _count_measure(text, limit_type) <= limit_value


def _condense_phrase(text: str) -> str:
    out = _normalize_whitespace(text)
    for pattern, repl in _FILLER_OPENERS:
        out = pattern.sub(repl, out)
    for pattern, repl in _VERBOSE_REPLACEMENTS:
        out = pattern.sub(repl, out)
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out


def _split_clauses(text: str) -> List[str]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    clauses: List[str] = []
    for sent in sentences:
        if len(sent) > 95:
            parts = [
                p.strip()
                for p in re.split(r";\s+|,\s+(?=(?:and|which|while|because|since|so)\b)", sent)
                if p.strip()
            ]
            clauses.extend(parts)
        else:
            clauses.append(sent)
    return clauses


def _score_clause(clause: str, idx: int) -> float:
    score = 0.0
    if idx == 0:
        score += 3.0
    score += 3.5 * len(_METRIC_TOKEN_RE.findall(clause))
    score += 2.2 * len(_STRONG_VERB_RE.findall(clause))
    score += 1.5 * len(_TECH_OR_PROPER_RE.findall(clause))
    score += 2.5 * len(_AVAILABILITY_RE.findall(clause))
    # Slightly favor compact, dense clauses over sprawling ones
    word_count = max(1, len(clause.split()))
    if word_count <= 18:
        score += 1.0
    return score


def _truncate_cleanly(text: str, limit_type: str, limit_value: int) -> str:
    """Strictly enforce exact character or word limit at a clean boundary."""
    candidate = _normalize_whitespace(text)
    if _fits_limit(candidate, limit_type, limit_value):
        return candidate

    # Remove parenthetical asides first if present
    without_parens = re.sub(r"\s*\([^)]*\)", "", candidate).strip()
    without_parens = re.sub(r"\s+([,.;:!?])", r"\1", without_parens)
    if without_parens and _fits_limit(without_parens, limit_type, limit_value):
        return without_parens

    if limit_type == "words":
        words = candidate.split()[:limit_value]
        trimmed = " ".join(words).rstrip(",;:-")
        if trimmed and trimmed[-1] not in ".!?":
            trimmed += "."
        # Word count stays identical with trailing period
        return trimmed

    # Character limit enforcement
    if limit_value <= 3:
        return candidate[:limit_value]

    slice_len = limit_value - 3
    prefix = candidate[:slice_len].rstrip()
    if " " in prefix and prefix.rfind(" ") >= max(4, slice_len // 2):
        prefix = prefix[: prefix.rfind(" ")].rstrip(" ,;:-")
    result = prefix + "..."
    if len(result) > limit_value:
        result = result[:limit_value]
    return result


def _content_tokens(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", text.lower())
        if len(tok) > 2 and tok not in _STOPWORDS
    }


def _extract_removed_points(original_text: str, shortened_text: str) -> List[str]:
    """Identify distinct points/clauses from the original answer missing after shortening."""
    short_lower = shortened_text.lower()
    short_tokens = _content_tokens(shortened_text)
    removed: List[str] = []
    seen = set()

    for sent in [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", original_text) if s.strip()]:
        if sent.lower() in short_lower:
            continue
        sent_tokens = _content_tokens(sent)
        if not sent_tokens:
            continue
        overlap = len(sent_tokens & short_tokens) / max(1, len(sent_tokens))
        if overlap < 0.5:
            summary = sent if len(sent) <= 110 else sent[:107].rstrip() + "..."
            key = summary.lower()
            if key not in seen:
                seen.add(key)
                removed.append(summary)
        if len(removed) >= 8:
            break

    # If a single sentence was trimmed internally (e.g. phrase dropped within a 1-sentence answer),
    # report key omitted phrases after comma/clausal breaks.
    if not removed and _count_measure(shortened_text, "chars") < len(original_text):
        for clause in _split_clauses(original_text):
            clause_tokens = _content_tokens(clause)
            if clause_tokens and len(clause_tokens & short_tokens) / len(clause_tokens) < 0.5:
                summary = clause if len(clause) <= 110 else clause[:107].rstrip() + "..."
                key = summary.lower()
                if key not in seen:
                    seen.add(key)
                    removed.append(summary)
            if len(removed) >= 8:
                break

    return removed


def _detect_important_fact_warnings(original_text: str, shortened_text: str) -> List[str]:
    """Warn if shortening dropped numbers/metrics, key technical nouns, or availability details."""
    warnings: List[str] = []
    orig_metrics = list(dict.fromkeys(_METRIC_TOKEN_RE.findall(original_text)))
    short_lower = shortened_text.lower()

    missing_metrics = [
        m for m in orig_metrics
        if m.lower() not in short_lower and re.sub(r"[^0-9.]", "", m) not in short_lower
    ]
    if missing_metrics:
        sample = ", ".join(missing_metrics[:4])
        warnings.append(
            f"Tight limit dropped numeric metric(s)/fact(s): {sample}. Consider raising the limit or keeping figures manually."
        )

    orig_terms = [
        t for t in dict.fromkeys(_TECH_OR_PROPER_RE.findall(original_text))
        if len(t) >= 2 and t.lower() not in {"i", "the", "this", "during", "currently"}
    ]
    missing_terms = [t for t in orig_terms if t.lower() not in short_lower]
    if missing_terms:
        sample = ", ".join(missing_terms[:5])
        warnings.append(
            f"Important skill, project, or proper term(s) may be missing: {sample}."
        )

    orig_avail = {m.lower() for m in _AVAILABILITY_RE.findall(original_text)}
    missing_avail = sorted(a for a in orig_avail if a not in short_lower)
    if missing_avail:
        warnings.append(
            "Availability/eligibility detail(s) dropped (" + ", ".join(missing_avail) + ")."
        )

    if len(original_text) > 0 and len(shortened_text) < len(original_text) * 0.45 and not warnings:
        warnings.append(
            "More than half of your original details were condensed to fit this limit; review before pasting."
        )

    return warnings


def _rule_based_shorten(
    original_text: str,
    limit_type: str,
    limit_value: int,
) -> str:
    """Deterministically shorten `original_text` within `limit_type`/`limit_value` without AI."""
    normalized = _normalize_whitespace(original_text)
    if _fits_limit(normalized, limit_type, limit_value):
        return normalized

    condensed = _condense_phrase(normalized)
    if _fits_limit(condensed, limit_type, limit_value):
        return condensed

    raw_clauses = _split_clauses(normalized)
    condensed_clauses: List[Tuple[int, str, float]] = []
    for idx, clause in enumerate(raw_clauses):
        c_text = _condense_phrase(clause)
        if not c_text:
            continue
        if c_text[-1] not in ".!?":
            c_text += "."
        condensed_clauses.append((idx, c_text, _score_clause(c_text, idx)))

    if not condensed_clauses:
        return _truncate_cleanly(condensed or normalized, limit_type, limit_value)

    # Greedily select highest-scoring clauses while respecting the budget
    ranked = sorted(condensed_clauses, key=lambda item: (-item[2], item[0]))
    selected_indices: List[int] = []

    for idx, _c_text, _score in ranked:
        trial_indices = sorted(selected_indices + [idx])
        trial_text = " ".join(condensed_clauses[i][1] for i in trial_indices if i < len(condensed_clauses))
        if _fits_limit(trial_text, limit_type, limit_value):
            selected_indices = trial_indices

    if selected_indices:
        joined = " ".join(condensed_clauses[i][1] for i in sorted(selected_indices))
        if _fits_limit(joined, limit_type, limit_value):
            return joined

    # Even the highest-priority single clause exceeds the limit -> clean trim on best clause
    best_clause = ranked[0][1]
    return _truncate_cleanly(best_clause, limit_type, limit_value)


def validate_shortener_inputs(
    original_text: Any,
    limit_type: Any = "chars",
    limit_value: Any = 250,
) -> Tuple[str, str, int]:
    """Validate answer text, limit unit ('chars' or 'words'), and numeric bound."""
    if not isinstance(original_text, str):
        raise AnswerShortenerError("Answer text must be a plain string.")
    cleaned_text = _normalize_whitespace(original_text)
    if not cleaned_text:
        raise AnswerShortenerError("Please paste an answer to shorten.")
    if len(cleaned_text) > MAX_ORIGINAL_CHARS:
        raise AnswerShortenerError(
            f"Original answer exceeds maximum length of {MAX_ORIGINAL_CHARS:,} characters."
        )

    clean_type = str(limit_type or "chars").strip().lower()
    if clean_type in ("char", "chars", "characters"):
        clean_type = "chars"
    elif clean_type in ("word", "words"):
        clean_type = "words"
    else:
        raise AnswerShortenerError("limit_type must be 'chars' or 'words'.")

    try:
        parsed_limit = int(limit_value)
    except (TypeError, ValueError) as exc:
        raise AnswerShortenerError("limit_value must be a positive integer.") from exc

    if clean_type == "chars" and not (MIN_CHAR_LIMIT <= parsed_limit <= MAX_CHAR_LIMIT):
        raise AnswerShortenerError(
            f"Character limit must be between {MIN_CHAR_LIMIT} and {MAX_CHAR_LIMIT}."
        )
    if clean_type == "words" and not (MIN_WORD_LIMIT <= parsed_limit <= MAX_WORD_LIMIT):
        raise AnswerShortenerError(
            f"Word limit must be between {MIN_WORD_LIMIT} and {MAX_WORD_LIMIT}."
        )

    return cleaned_text, clean_type, parsed_limit


def shorten_portal_answer(
    original_text: str,
    *,
    limit_type: str = "chars",
    limit_value: int = 250,
    use_ai: bool = False,
) -> Dict[str, Any]:
    """
    Shorten a student's portal answer to fit `limit_value` (`chars` or `words`).
    Always leaves `original_text` unchanged, falls back cleanly to rule-based
    shortening without an AI call, lists removed points, and warns on dropped facts.
    """
    clean_orig, clean_type, clean_limit = validate_shortener_inputs(
        original_text,
        limit_type=limit_type,
        limit_value=limit_value,
    )

    already_fits = _fits_limit(clean_orig, clean_type, clean_limit)
    method_used = "original_fits" if already_fits else "rule_based"
    shortened = clean_orig

    if not already_fits:
        ai_candidate: Optional[str] = None
        if use_ai:
            ai_candidate = _try_ai_shorten(clean_orig, clean_type, clean_limit)
            if ai_candidate:
                ai_candidate = _normalize_whitespace(ai_candidate)
                if not _fits_limit(ai_candidate, clean_type, clean_limit):
                    ai_candidate = _rule_based_shorten(ai_candidate, clean_type, clean_limit)
                method_used = "ai"

        shortened = ai_candidate if ai_candidate else _rule_based_shorten(
            clean_orig, clean_type, clean_limit
        )

    # Hard final invariant: result NEVER exceeds chosen limit
    if not _fits_limit(shortened, clean_type, clean_limit):
        shortened = _truncate_cleanly(shortened, clean_type, clean_limit)

    removed_points = [] if already_fits else _extract_removed_points(clean_orig, shortened)
    warnings = [] if already_fits else _detect_important_fact_warnings(clean_orig, shortened)

    return {
        "original_text": original_text,
        "shortened_text": shortened,
        "limit_type": clean_type,
        "limit_value": clean_limit,
        "original_chars": len(clean_orig),
        "original_words": len(clean_orig.split()),
        "shortened_chars": len(shortened),
        "shortened_words": len(shortened.split()),
        "fits_limit": _fits_limit(shortened, clean_type, clean_limit),
        "already_fits": already_fits,
        "method_used": method_used,
        "removed_points": removed_points,
        "warnings": warnings,
    }


def _try_ai_shorten(original_text: str, limit_type: str, limit_value: int) -> Optional[str]:
    """Optional Gemini call wrapper; returns None on any error so caller falls back safely."""
    try:
        from utils.gemini import call_gemini  # type: ignore
    except Exception:
        return None

    unit_label = "characters" if limit_type == "chars" else "words"
    prompt = (
        f"Shorten the student's job portal answer to strictly {limit_value} {unit_label} or fewer. "
        "Keep verified numbers, technical skills, and outcomes; do not invent facts. "
        "Return only the shortened answer text.\n\n"
        f"Original answer:\n{original_text}"
    )
    try:
        resp = call_gemini(prompt)
        text = str(resp or "").strip()
        return text or None
    except Exception:
        return None
