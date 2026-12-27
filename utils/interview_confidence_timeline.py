"""
Interview Confidence, Tone & Clarity Timeline Analyzer (#2725).

Computes per-answer tone, confidence, clarity, and delivery-energy indicators
across an interview session so students can see how their delivery evolved
beyond a single overall score.

Design principles:
- Keep signal extraction deterministic wherever possible (hedging/assertiveness,
  filler-word rate, sentence structure, response depth, pacing/WPM, and
  energy-drop detection).
- Explicitly label every AI-derived signal (`ai_derived`) separately from
  deterministic signals (`deterministic`) so students know what came from text
  heuristics versus LLM scoring.
- Enforce a minimum of 3 answered questions before rendering timeline insights,
  returning a clear explanatory message when fewer answers exist.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

MIN_TIMELINE_ANSWERS = 3
ENERGY_DROP_THRESHOLD = 12

HEDGE_PHRASES = (
    "maybe",
    "i think",
    "i guess",
    "sort of",
    "kind of",
    "not sure",
    "unsure",
    "probably",
    "hopefully",
    "might be",
    "possibly",
    "perhaps",
    "somewhat",
    "just a little",
)

ASSERTIVE_PHRASES = (
    "i built",
    "i designed",
    "i led",
    "i implemented",
    "i resolved",
    "i optimized",
    "i created",
    "i developed",
    "i automated",
    "i architected",
    "we achieved",
    "improved",
    "reduced",
    "increased",
    "delivered",
    "deployed",
    "tested",
    "verified",
    "measured",
    "specifically",
    "for example",
    "therefore",
    "consequently",
)

FILLER_PHRASES = (
    "um",
    "uh",
    "er",
    "ah",
    "like",
    "you know",
    "basically",
    "actually",
    "literally",
    "sort of",
    "kind of",
    "i mean",
    "right",
)

TRANSITION_MARKERS = (
    "first",
    "second",
    "then",
    "next",
    "finally",
    "because",
    "therefore",
    "however",
    "for example",
    "as a result",
    "specifically",
)


def _clamp_score(value: float) -> int:
    return max(0, min(100, int(round(value))))


def _count_phrase_hits(lower_text: str, phrases: tuple[str, ...]) -> int:
    total = 0
    for phrase in phrases:
        pattern = rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])"
        total += len(re.findall(pattern, lower_text))
    return total


def _optional_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num


def _classify_tone(
    word_count: int,
    det_confidence: int,
    clarity: int,
    energy: int,
    assertive_count: int,
    hedge_count: int,
    filler_count: int,
) -> str:
    if word_count <= 0:
        return "No Response"
    if hedge_count >= 2 or det_confidence < 48:
        return "Tentative"
    if energy < 52:
        return "Low-Energy"
    if assertive_count >= 2 and hedge_count == 0 and det_confidence >= 75:
        return "Assertive"
    if clarity >= 72 and filler_count <= 1:
        return "Clear & Composed"
    return "Measured"


def analyze_answer_indicators(
    answer_item: Dict[str, Any],
    sequence_pos: int = 0,
) -> Dict[str, Any]:
    """
    Computes deterministic text/pacing indicators plus explicitly labeled AI-derived
    signals for a single interview answer entry.
    """
    item = answer_item if isinstance(answer_item, dict) else {}
    eval_data = item.get("evaluation") if isinstance(item.get("evaluation"), dict) else {}

    q_index_raw = item.get("question_index")
    try:
        q_index = int(q_index_raw) if q_index_raw is not None else sequence_pos
    except (TypeError, ValueError):
        q_index = sequence_pos

    q_number = sequence_pos + 1
    q_label = f"Q{q_number}"
    q_type = str(item.get("type") or "Technical").strip() or "Technical"
    question_text = str(item.get("question") or "").strip()
    answer_text = str(item.get("answer") or "").strip()

    words = [w for w in answer_text.split() if w]
    word_count = len(words)
    sentences = [s.strip() for s in re.split(r"[.!?]+", answer_text) if s.strip()]
    sentence_count = len(sentences)

    lower_text = answer_text.lower()
    text_filler_count = _count_phrase_hits(lower_text, FILLER_PHRASES) if answer_text else 0
    eval_filler_raw = eval_data.get("filler_word_count")
    eval_filler_count = int(eval_filler_raw) if isinstance(eval_filler_raw, (int, float)) else 0
    filler_count = max(text_filler_count, eval_filler_count)

    hedge_count = _count_phrase_hits(lower_text, HEDGE_PHRASES) if answer_text else 0
    assertive_count = _count_phrase_hits(lower_text, ASSERTIVE_PHRASES) if answer_text else 0
    transition_count = _count_phrase_hits(lower_text, TRANSITION_MARKERS) if answer_text else 0
    has_metrics = bool(re.search(r"\b\d+(?:\.\d+)?%?\b", answer_text)) if answer_text else False

    elapsed_raw = (
        item.get("time_taken_seconds")
        if item.get("time_taken_seconds") is not None
        else item.get("elapsed_seconds")
    )
    elapsed_seconds = _optional_float(elapsed_raw)
    wpm: Optional[int] = None
    if elapsed_seconds is not None and elapsed_seconds > 0 and word_count > 0:
        wpm = int(round(word_count / (elapsed_seconds / 60.0)))

    # 1. Deterministic Confidence (text assertiveness, concrete evidence, low hedging)
    if word_count == 0:
        det_confidence = 0
    else:
        if word_count < 8:
            base_conf = 28
        elif word_count < 20:
            base_conf = 48
        elif word_count < 40:
            base_conf = 64
        else:
            base_conf = 74
        boost = min(18, assertive_count * 5 + (6 if has_metrics else 0))
        hedge_drag = min(28, hedge_count * 7)
        filler_drag = min(15, text_filler_count * 3)
        det_confidence = _clamp_score(base_conf + boost - hedge_drag - filler_drag)

    # 2. Deterministic Clarity (sentence separation, transitions, filler density, length)
    if word_count == 0:
        det_clarity = 0
    else:
        if word_count < 8:
            base_clar = 32
        elif word_count < 20:
            base_clar = 52
        elif word_count < 45:
            base_clar = 68
        elif word_count <= 180:
            base_clar = 76
        else:
            base_clar = 70
        struct_boost = min(12, transition_count * 4) + (6 if sentence_count >= 2 else 0)
        clar_filler_drag = min(24, filler_count * 4)
        clar_hedge_drag = 8 if hedge_count >= 3 else 0
        det_clarity = _clamp_score(base_clar + struct_boost - clar_filler_drag - clar_hedge_drag)

    # 3. Deterministic Delivery Energy (assertiveness + response depth + speaking pace)
    if word_count == 0:
        det_energy = 0
    else:
        depth_component = min(100.0, 42.0 + word_count * 0.72)
        base_energy = 0.55 * det_confidence + 0.45 * depth_component
        if wpm is not None and word_count >= 5:
            if 105 <= wpm <= 165:
                base_energy += 8
            elif wpm < 85:
                base_energy -= 8
            elif wpm > 195:
                base_energy -= 4
        det_energy = _clamp_score(base_energy)

    # 4. AI-derived evaluation signals (explicitly tagged)
    raw_ai_conf = _optional_float(eval_data.get("confidence_score"))
    raw_ai_clarity = _optional_float(
        eval_data.get("verbal_clarity_score")
        if eval_data.get("verbal_clarity_score") is not None
        else eval_data.get("communication_score")
    )
    is_deterministic_only_flag = bool(eval_data.get("deterministic_only"))

    ai_confidence = _clamp_score(raw_ai_conf) if (raw_ai_conf is not None and not is_deterministic_only_flag) else None
    ai_clarity = _clamp_score(raw_ai_clarity) if (raw_ai_clarity is not None and not is_deterministic_only_flag) else None

    confidence = (
        _clamp_score(0.65 * ai_confidence + 0.35 * det_confidence)
        if ai_confidence is not None
        else det_confidence
    )
    clarity = (
        _clamp_score(0.65 * ai_clarity + 0.35 * det_clarity)
        if ai_clarity is not None
        else det_clarity
    )

    ai_signals_used = (ai_confidence is not None) or (ai_clarity is not None)
    signal_source = "hybrid" if ai_signals_used else "deterministic"
    signal_source_label = "Deterministic + AI-derived" if ai_signals_used else "Deterministic only"

    tone_label = _classify_tone(
        word_count=word_count,
        det_confidence=det_confidence,
        clarity=clarity,
        energy=det_energy,
        assertive_count=assertive_count,
        hedge_count=hedge_count,
        filler_count=filler_count,
    )

    composite_score = round((confidence + clarity + det_energy) / 3.0, 1)

    signals = [
        {"key": "det_confidence", "label": "Assertiveness & Hedging", "value": det_confidence, "source": "deterministic"},
        {"key": "det_clarity", "label": "Structure & Filler Rate", "value": det_clarity, "source": "deterministic"},
        {"key": "det_energy", "label": "Delivery Energy & Pace", "value": det_energy, "source": "deterministic"},
    ]
    if ai_confidence is not None:
        signals.append({"key": "ai_confidence", "label": "Confidence Score", "value": ai_confidence, "source": "ai_derived"})
    if ai_clarity is not None:
        signals.append({"key": "ai_clarity", "label": "Clarity Score", "value": ai_clarity, "source": "ai_derived"})

    return {
        "sequence": q_number,
        "label": q_label,
        "question_index": q_index,
        "question_type": q_type,
        "question_preview": (question_text[:77] + "...") if len(question_text) > 80 else question_text,
        "confidence": confidence,
        "clarity": clarity,
        "energy": det_energy,
        "composite_score": composite_score,
        "tone_label": tone_label,
        "deterministic_confidence": det_confidence,
        "deterministic_clarity": det_clarity,
        "deterministic_energy": det_energy,
        "ai_confidence": ai_confidence,
        "ai_clarity": ai_clarity,
        "ai_signals_used": ai_signals_used,
        "signal_source": signal_source,
        "signal_source_label": signal_source_label,
        "signals": signals,
        "metrics": {
            "word_count": word_count,
            "filler_count": filler_count,
            "hedge_count": hedge_count,
            "assertive_count": assertive_count,
            "wpm": wpm,
        },
        "is_strongest": False,
        "is_weakest": False,
        "is_energy_drop": False,
        "energy_delta_from_prev": None,
    }


def _describe_highlight(point: Dict[str, Any]) -> str:
    tags: List[str] = []
    if point.get("is_strongest"):
        tags.append("Strongest answer")
    if point.get("is_weakest"):
        tags.append("Weakest answer")
    if point.get("is_energy_drop"):
        delta = point.get("energy_delta_from_prev")
        if isinstance(delta, (int, float)) and delta < 0:
            tags.append(f"Energy drop ({int(delta)} pts)")
        else:
            tags.append("Energy drop")
    return ", ".join(tags) if tags else "Steady"


def build_confidence_clarity_timeline(
    answers_list: Optional[List[Dict[str, Any]]],
    min_answers: int = MIN_TIMELINE_ANSWERS,
) -> Dict[str, Any]:
    """
    Aggregates per-answer tone, confidence, clarity, and energy across an interview
    session and generates timeline points, strongest/weakest callouts, energy-drop
    markers, signal provenance labels, and a text alternative.
    """
    items = list(answers_list or [])
    points = [analyze_answer_indicators(item, idx) for idx, item in enumerate(items)]
    total_answers = len(points)
    required = max(1, int(min_answers))
    has_sufficient_data = total_answers >= required

    methodology = {
        "deterministic_signals": [
            "Assertiveness & hedging ratio (phrase scan)",
            "Filler-word frequency & sentence structure clarity",
            "Delivery energy & speaking pace (word count / duration)",
            "Strongest, weakest, and energy-drop inflection points",
        ],
        "ai_derived_signals": [
            "Per-answer AI evaluation confidence score (when present)",
            "Per-answer AI evaluation verbal clarity / communication score (when present)",
        ],
    }

    if not has_sufficient_data:
        msg = (
            f"Answer at least {required} questions in this session to view your "
            f"Confidence & Clarity Timeline ({total_answers} of {required} answered)."
        )
        return {
            "has_sufficient_data": False,
            "min_answers_required": required,
            "total_answers": total_answers,
            "insufficient_data_message": msg,
            "points": points,
            "strongest_answer": None,
            "weakest_answer": None,
            "energy_drops": [],
            "primary_energy_drop": None,
            "any_ai_signals": any(p["ai_signals_used"] for p in points),
            "methodology": methodology,
            "text_alternative": {
                "summary": msg,
                "rows": [],
            },
        }

    # Compute sequential energy deltas and detect notable energy drops
    peak_energy = points[0]["energy"]
    energy_drops: List[Dict[str, Any]] = []
    for idx in range(1, total_answers):
        prev = points[idx - 1]
        curr = points[idx]
        step_delta = curr["energy"] - prev["energy"]
        curr["energy_delta_from_prev"] = step_delta
        step_drop = prev["energy"] - curr["energy"]
        peak_drop = peak_energy - curr["energy"]

        if step_drop >= ENERGY_DROP_THRESHOLD or (peak_drop >= ENERGY_DROP_THRESHOLD + 4 and step_drop > 0):
            curr["is_energy_drop"] = True
            energy_drops.append({
                "sequence": curr["sequence"],
                "label": curr["label"],
                "question_type": curr["question_type"],
                "from_label": prev["label"],
                "from_energy": prev["energy"],
                "to_energy": curr["energy"],
                "drop_amount": step_drop,
                "peak_drop_amount": max(step_drop, peak_drop),
                "source": "deterministic",
                "reason": (
                    f"Energy fell by {step_drop} points from {prev['label']} "
                    f"({prev['energy']}% to {curr['energy']}%)."
                ),
            })

        if curr["energy"] > peak_energy:
            peak_energy = curr["energy"]

    # Highlight strongest and weakest answers
    strongest_pt = max(points, key=lambda p: (p["composite_score"], p["confidence"], -p["sequence"]))
    strongest_pt["is_strongest"] = True

    weakest_candidates = [p for p in points if p["sequence"] != strongest_pt["sequence"]]
    weakest_pt = min(weakest_candidates, key=lambda p: (p["composite_score"], p["confidence"], p["sequence"]))
    weakest_pt["is_weakest"] = True

    primary_drop = (
        max(energy_drops, key=lambda d: (d["drop_amount"], -d["sequence"]))
        if energy_drops
        else None
    )

    any_ai = any(p["ai_signals_used"] for p in points)
    start_pt = points[0]
    end_pt = points[-1]
    conf_shift = end_pt["confidence"] - start_pt["confidence"]
    clar_shift = end_pt["clarity"] - start_pt["clarity"]

    def _trend_phrase(name: str, start_val: int, end_val: int, delta: int) -> str:
        if delta >= 5:
            return f"{name} improved from {start_val}% to {end_val}%"
        if delta <= -5:
            return f"{name} dipped from {start_val}% to {end_val}%"
        return f"{name} stayed steady around {end_val}% (started at {start_val}%)"

    energy_note = (
        f"Notable energy drop at {primary_drop['label']} "
        f"(-{primary_drop['drop_amount']} pts from {primary_drop['from_label']})."
        if primary_drop
        else "Energy remained steady across all answers without sharp drops."
    )
    provenance_note = (
        "Tone, filler density, energy, and drop detection are computed deterministically; "
        "points using evaluation confidence/clarity scores are labeled AI-derived."
        if any_ai
        else "All confidence, clarity, tone, and energy indicators in this view were computed deterministically."
    )

    summary_text = (
        f"Across {total_answers} answers: "
        f"{_trend_phrase('confidence', start_pt['confidence'], end_pt['confidence'], conf_shift)}, "
        f"and {_trend_phrase('clarity', start_pt['clarity'], end_pt['clarity'], clar_shift)}. "
        f"Strongest answer: {strongest_pt['label']} ({strongest_pt['question_type']}, "
        f"Confidence {strongest_pt['confidence']}%, Clarity {strongest_pt['clarity']}%). "
        f"Weakest answer: {weakest_pt['label']} ({weakest_pt['question_type']}, "
        f"Confidence {weakest_pt['confidence']}%, Clarity {weakest_pt['clarity']}%). "
        f"{energy_note} {provenance_note}"
    )

    table_rows = [
        {
            "label": pt["label"],
            "question_type": pt["question_type"],
            "question_preview": pt["question_preview"],
            "confidence": pt["confidence"],
            "clarity": pt["clarity"],
            "energy": pt["energy"],
            "tone_label": pt["tone_label"],
            "signal_source_label": pt["signal_source_label"],
            "highlight": _describe_highlight(pt),
        }
        for pt in points
    ]

    return {
        "has_sufficient_data": True,
        "min_answers_required": required,
        "total_answers": total_answers,
        "insufficient_data_message": None,
        "points": points,
        "strongest_answer": {
            "sequence": strongest_pt["sequence"],
            "label": strongest_pt["label"],
            "question_type": strongest_pt["question_type"],
            "question_preview": strongest_pt["question_preview"],
            "confidence": strongest_pt["confidence"],
            "clarity": strongest_pt["clarity"],
            "energy": strongest_pt["energy"],
            "composite_score": strongest_pt["composite_score"],
            "tone_label": strongest_pt["tone_label"],
        },
        "weakest_answer": {
            "sequence": weakest_pt["sequence"],
            "label": weakest_pt["label"],
            "question_type": weakest_pt["question_type"],
            "question_preview": weakest_pt["question_preview"],
            "confidence": weakest_pt["confidence"],
            "clarity": weakest_pt["clarity"],
            "energy": weakest_pt["energy"],
            "composite_score": weakest_pt["composite_score"],
            "tone_label": weakest_pt["tone_label"],
        },
        "energy_drops": energy_drops,
        "primary_energy_drop": primary_drop,
        "any_ai_signals": any_ai,
        "methodology": methodology,
        "text_alternative": {
            "summary": summary_text,
            "rows": table_rows,
        },
    }
