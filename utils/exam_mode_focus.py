"""Practice exam mode wrapper with focus enforcement and integrity reporting.

Provides self-assessment exam-mode session tracking including question-order
randomization, visibility/tab-switch detection logs, idle-time tracking,
clipboard event recording, and post-test integrity scoring.

Note: Exam mode is designed strictly for student self-assessment and exam
temperament training.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import random
from typing import Any, Dict, List, Optional


SELF_ASSESSMENT_NOTICE = (
    "Exam mode is for self-assessment and focus training only. "
    "Integrity metrics help you understand your own test-taking habits."
)


class FocusEventType(str, Enum):
    """Types of focus and browser-visibility events captured during an exam."""

    FULLSCREEN_ENTER = "fullscreen_enter"
    FULLSCREEN_EXIT = "fullscreen_exit"
    TAB_HIDDEN = "tab_hidden"
    TAB_VISIBLE = "tab_visible"
    WINDOW_BLUR = "window_blur"
    WINDOW_FOCUS = "window_focus"
    CLIPBOARD_COPY = "clipboard_copy"
    CLIPBOARD_PASTE = "clipboard_paste"
    IDLE_START = "idle_start"
    IDLE_END = "idle_end"


@dataclass(frozen=True)
class FocusEvent:
    """Single timestamped focus event recorded during an exam-mode session."""

    event_type: FocusEventType
    timestamp_iso: str
    duration_seconds: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["event_type"] = self.event_type.value
        return payload


@dataclass(frozen=True)
class ExamModeConfig:
    """Configuration options controlling focus enforcement for a timed drill."""

    require_fullscreen: bool = True
    track_tab_switches: bool = True
    randomize_question_order: bool = True
    block_clipboard: bool = True
    idle_threshold_seconds: int = 90
    max_tab_switches_warning: int = 3
    time_limit_minutes: int = 45
    show_self_assessment_notice: bool = True

    def validate(self) -> List[str]:
        """Validate configuration bounds and return human-readable errors."""
        errors: List[str] = []
        if self.idle_threshold_seconds < 10:
            errors.append("idle_threshold_seconds must be at least 10.")
        if self.max_tab_switches_warning < 0:
            errors.append("max_tab_switches_warning cannot be negative.")
        if self.time_limit_minutes < 1:
            errors.append("time_limit_minutes must be at least 1.")
        return errors


@dataclass
class IntegritySummary:
    """Post-test integrity report derived from recorded focus events."""

    session_id: str
    integrity_score: float
    rating: str
    tab_switch_count: int
    fullscreen_exit_count: int
    clipboard_attempt_count: int
    total_away_seconds: float
    total_idle_seconds: float
    warnings: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    notice: str = SELF_ASSESSMENT_NOTICE

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExamModeSession:
    """Mutable state container for a single exam-mode practice session."""

    session_id: str
    user_id: str
    drill_id: str
    config: ExamModeConfig
    question_order: List[str] = field(default_factory=list)
    events: List[FocusEvent] = field(default_factory=list)
    started_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    completed_at: Optional[str] = None
    in_fullscreen: bool = False
    is_active: bool = True

    def record_event(
        self,
        event_type: FocusEventType,
        duration_seconds: float = 0.0,
        metadata: Optional[Dict[str, Any]] = None,
        timestamp_iso: Optional[str] = None,
    ) -> FocusEvent:
        """Append a focus event and update session fullscreen state."""
        ts = timestamp_iso or datetime.now(timezone.utc).isoformat()
        event = FocusEvent(
            event_type=event_type,
            timestamp_iso=ts,
            duration_seconds=max(0.0, float(duration_seconds)),
            metadata=dict(metadata or {}),
        )
        self.events.append(event)
        if event_type == FocusEventType.FULLSCREEN_ENTER:
            self.in_fullscreen = True
        elif event_type == FocusEventType.FULLSCREEN_EXIT:
            self.in_fullscreen = False
        return event

    def finish(self, completed_at: Optional[str] = None) -> None:
        """Mark the session as completed."""
        self.is_active = False
        self.completed_at = completed_at or datetime.now(timezone.utc).isoformat()


def randomize_questions(
    question_ids: List[str],
    seed_key: str,
    enabled: bool = True,
) -> List[str]:
    """Deterministically shuffle question IDs for an exam session."""
    order = list(question_ids)
    if not enabled or len(order) <= 1:
        return order
    seed_int = int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:12], 16)
    rng = random.Random(seed_int)
    rng.shuffle(order)
    return order


def create_exam_session(
    session_id: str,
    user_id: str,
    drill_id: str,
    question_ids: List[str],
    config: Optional[ExamModeConfig] = None,
) -> ExamModeSession:
    """Initialize a new exam-mode practice session with randomized order."""
    active_config = config or ExamModeConfig()
    seed_key = f"{session_id}:{user_id}:{drill_id}"
    order = randomize_questions(
        question_ids,
        seed_key=seed_key,
        enabled=active_config.randomize_question_order,
    )
    return ExamModeSession(
        session_id=session_id.strip(),
        user_id=user_id.strip(),
        drill_id=drill_id.strip(),
        config=active_config,
        question_order=order,
    )


def compute_integrity_report(session: ExamModeSession) -> IntegritySummary:
    """Compute a 0-100 integrity score and post-test report for a session."""
    tab_switches = 0
    fullscreen_exits = 0
    clipboard_attempts = 0
    away_seconds = 0.0
    idle_seconds = 0.0

    for ev in session.events:
        if ev.event_type == FocusEventType.TAB_HIDDEN:
            tab_switches += 1
            away_seconds += ev.duration_seconds
        elif ev.event_type == FocusEventType.WINDOW_BLUR:
            away_seconds += ev.duration_seconds
        elif ev.event_type == FocusEventType.FULLSCREEN_EXIT:
            fullscreen_exits += 1
        elif ev.event_type in (
            FocusEventType.CLIPBOARD_COPY,
            FocusEventType.CLIPBOARD_PASTE,
        ):
            clipboard_attempts += 1
        elif ev.event_type == FocusEventType.IDLE_END:
            idle_seconds += ev.duration_seconds

    penalty = (
        tab_switches * 8.0
        + fullscreen_exits * 10.0
        + clipboard_attempts * 6.0
        + min(20.0, away_seconds / 15.0)
        + min(15.0, idle_seconds / 60.0)
    )
    score = round(max(0.0, min(100.0, 100.0 - penalty)), 2)

    if score >= 90.0:
        rating = "Excellent Focus"
    elif score >= 75.0:
        rating = "Good Focus"
    elif score >= 55.0:
        rating = "Needs Focus"
    else:
        rating = "High Distraction"

    warnings: List[str] = []
    recommendations: List[str] = []

    if tab_switches > session.config.max_tab_switches_warning:
        warnings.append(
            f"Recorded {tab_switches} tab switches (threshold: {session.config.max_tab_switches_warning})."
        )
        recommendations.append("Close unrelated browser tabs and silence notifications before starting.")
    if fullscreen_exits > 0 and session.config.require_fullscreen:
        warnings.append(f"Exited fullscreen mode {fullscreen_exits} time(s).")
        recommendations.append("Stay in fullscreen mode to simulate real proctored online assessments.")
    if clipboard_attempts > 0 and session.config.block_clipboard:
        warnings.append(f"Detected {clipboard_attempts} clipboard attempt(s).")
        recommendations.append("Practice typing answers directly without relying on copy/paste.")
    if idle_seconds >= session.config.idle_threshold_seconds:
        warnings.append(f"Total idle time reached {round(idle_seconds, 1)}s.")
        recommendations.append("Use a scratchpad timer to keep pacing steady across questions.")
    if not recommendations:
        recommendations.append("Strong exam focus! Keep practicing under timed conditions.")

    return IntegritySummary(
        session_id=session.session_id,
        integrity_score=score,
        rating=rating,
        tab_switch_count=tab_switches,
        fullscreen_exit_count=fullscreen_exits,
        clipboard_attempt_count=clipboard_attempts,
        total_away_seconds=round(away_seconds, 2),
        total_idle_seconds=round(idle_seconds, 2),
        warnings=warnings,
        recommendations=recommendations,
    )
