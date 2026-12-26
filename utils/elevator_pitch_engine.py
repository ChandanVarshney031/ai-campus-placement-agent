import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

TONE_PRESETS: Tuple[str, ...] = (
    "Confident & Concise",
    "Engineering-Focused",
    "Product & Impact-Driven",
)

DEFAULT_WPM = 135
MIN_WPM = 110
MAX_WPM = 175
TARGET_MIN_SECONDS = 45
TARGET_MAX_SECONDS = 90

FILLER_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("basically", re.compile(r"\bbasically\b", re.IGNORECASE)),
    ("actually", re.compile(r"\bactually\b", re.IGNORECASE)),
    ("kind of", re.compile(r"\bkind\s+of\b", re.IGNORECASE)),
    ("sort of", re.compile(r"\bsort\s+of\b", re.IGNORECASE)),
    ("just", re.compile(r"\bjust\b", re.IGNORECASE)),
    ("like", re.compile(r"\blike\b", re.IGNORECASE)),
    ("um / uh", re.compile(r"\b(?:um+|uh+|er+)\b", re.IGNORECASE)),
)


class ElevatorPitchError(Exception):
    """Raised when elevator-pitch builder inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _clean_field(raw: Any, label: str, required: bool = True, max_len: int = 400) -> str:
    text = re.sub(r"\s+", " ", str(raw or "")).strip()
    if required and not text:
        raise ElevatorPitchError(f"'{label}' cannot be empty.")
    if len(text) > max_len:
        raise ElevatorPitchError(f"'{label}' exceeds maximum length of {max_len} characters.")
    return text.rstrip(".")


def _parse_wpm(raw_wpm: Any) -> int:
    if raw_wpm is None or str(raw_wpm).strip() == "":
        return DEFAULT_WPM
    try:
        wpm = int(raw_wpm)
    except (TypeError, ValueError) as exc:
        raise ElevatorPitchError(
            f"speaking_wpm must be an integer between {MIN_WPM} and {MAX_WPM}."
        ) from exc
    if not (MIN_WPM <= wpm <= MAX_WPM):
        raise ElevatorPitchError(f"speaking_wpm must be between {MIN_WPM} and {MAX_WPM}.")
    return wpm


def _count_words(text: str) -> int:
    return len([w for w in text.split() if w])


def _estimate_seconds(word_count: int, wpm: int) -> int:
    return max(1, round((word_count / float(wpm)) * 60.0))


def build_elevator_pitch(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Assembles a 45-to-90-second spoken 'Tell Me About Yourself' introduction from
    degree, internship, flagship project, core stack, and target-role inputs,
    returning speaking-pace telemetry and a Markdown cue sheet.
    """
    if not isinstance(payload, dict):
        raise ElevatorPitchError("Invalid request payload.")

    candidate_name = _clean_field(
        payload.get("candidate_name") or "Candidate",
        "Candidate Name",
        required=False,
        max_len=80,
    )
    degree = _clean_field(payload.get("degree"), "Degree & College", max_len=220)
    core_skills = _clean_field(payload.get("core_skills"), "Core Technical Skills", max_len=220)
    internship = _clean_field(payload.get("internship"), "Internship Experience", max_len=360)
    project = _clean_field(payload.get("project"), "Flagship Project", max_len=400)
    target_role = _clean_field(payload.get("target_role"), "Target Role", max_len=140)
    company_hook = _clean_field(
        payload.get("company_hook"),
        "Company / Team Hook",
        required=False,
        max_len=240,
    )

    tone = str(payload.get("tone") or TONE_PRESETS[0]).strip()
    if tone not in TONE_PRESETS:
        tone = TONE_PRESETS[0]

    wpm = _parse_wpm(payload.get("speaking_wpm"))

    # 1. Present — Academic Background & Core Stack
    if tone == "Engineering-Focused":
        present_seg = (
            f"Hi, I'm {candidate_name}, currently pursuing {degree}. "
            f"My core engineering foundation centers on {core_skills}, with a strong focus on "
            f"building reliable, well-tested software systems."
        )
    elif tone == "Product & Impact-Driven":
        present_seg = (
            f"Hi, I'm {candidate_name}, pursuing {degree}. "
            f"I enjoy turning ambiguous user problems into measurable software outcomes using {core_skills}."
        )
    else:
        present_seg = (
            f"Hi, I'm {candidate_name}, pursuing {degree}, specializing in {core_skills}."
        )

    # 2. Past — Internship Experience
    past_seg = f"In my recent experience, {internship}."

    # 3. Proof — Flagship Project
    proof_seg = f"To apply those skills end to end, I built {project}."

    # 4. Future — Target Role Alignment & Close
    if company_hook:
        future_seg = (
            f"I'm now excited to bring that hands-on execution to a {target_role} role, "
            f"especially because {company_hook}. I'd love to dive deeper into any part of my work."
        )
    else:
        future_seg = (
            f"I'm now looking to contribute to a {target_role} team where I can ship high-impact "
            f"features, learn from strong engineering reviews, and grow rapidly. I'd be happy to "
            f"walk through any project in detail."
        )

    segments_raw = [
        {"stage": "1. Present (Identity & Stack)", "text": present_seg},
        {"stage": "2. Past (Internship Proof)", "text": past_seg},
        {"stage": "3. Proof (Flagship Project)", "text": proof_seg},
        {"stage": "4. Future (Target Role Fit)", "text": future_seg},
    ]

    full_script = " ".join(s["text"] for s in segments_raw)
    total_words = _count_words(full_script)
    total_seconds = _estimate_seconds(total_words, wpm)

    segments: List[Dict[str, Any]] = []
    for s in segments_raw:
        wc = _count_words(s["text"])
        sec = _estimate_seconds(wc, wpm)
        pct = round((wc / max(1, total_words)) * 100.0, 1)
        segments.append(
            {
                "stage": s["stage"],
                "text": s["text"],
                "word_count": wc,
                "estimated_seconds": sec,
                "share_pct": pct,
            }
        )

    if total_seconds < TARGET_MIN_SECONDS:
        pacing_status = "TOO_SHORT"
        pacing_label = f"Short (~{total_seconds}s) — add 1 concrete metric to reach 45–90s."
    elif total_seconds > TARGET_MAX_SECONDS:
        pacing_status = "TOO_LONG"
        pacing_label = f"Long (~{total_seconds}s) — trim background detail to stay under 90s."
    else:
        pacing_status = "IDEAL"
        pacing_label = f"Ideal 45–90s window (~{total_seconds}s at {wpm} WPM)."

    filler_warnings: List[Dict[str, Any]] = []
    for label, pattern in FILLER_PATTERNS:
        hits = pattern.findall(full_script)
        if hits:
            filler_warnings.append({"term": label, "count": len(hits)})

    ideal_min_words = round((TARGET_MIN_SECONDS / 60.0) * wpm)
    ideal_max_words = round((TARGET_MAX_SECONDS / 60.0) * wpm)

    md_lines: List[str] = [
        f"# Elevator Pitch Cue Sheet: {candidate_name} ({target_role})",
        "",
        f"- **Generated At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Delivery Tone:** {tone}",
        f"- **Speaking Pace:** `{wpm} WPM`",
        f"- **Estimated Duration:** **~{total_seconds}s** ({total_words} words; target {ideal_min_words}–{ideal_max_words} words)",
        f"- **Pacing Check:** {pacing_label}",
        "",
        "## Full Spoken Script",
        "",
        full_script,
        "",
        "## Timed Segment Breakdown",
        "",
        "| Stage | Words | Est. Time | Share |",
        "| :--- | :---: | :---: | :---: |",
    ]

    for seg in segments:
        md_lines.append(
            f"| {seg['stage']} | {seg['word_count']} | ~{seg['estimated_seconds']}s | {seg['share_pct']}% |"
        )
    md_lines.append("")

    return {
        "candidate_name": candidate_name,
        "target_role": target_role,
        "tone": tone,
        "full_script": full_script,
        "telemetry": {
            "word_count": total_words,
            "speaking_wpm": wpm,
            "estimated_seconds": total_seconds,
            "target_min_seconds": TARGET_MIN_SECONDS,
            "target_max_seconds": TARGET_MAX_SECONDS,
            "ideal_word_range": f"{ideal_min_words}–{ideal_max_words} words",
            "pacing_status": pacing_status,
            "pacing_label": pacing_label,
        },
        "filler_warnings": filler_warnings,
        "segments": segments,
        "markdown_export": "\n".join(md_lines),
    }