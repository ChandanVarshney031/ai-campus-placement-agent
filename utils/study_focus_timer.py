"""Study-with-me focus timer with Pomodoro, ambient sounds, and streak goals.

Supports Pomodoro and flow timer modes, ambient sound packs, streak-linked
daily session goals, distraction-free mode, and weekly analytics summaries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Dict, List, Optional


class FocusMode(str, Enum):
    POMODORO = "pomodoro"
    FLOW = "flow"
    DEEP_WORK = "deep_work"


AMBIENT_SOUND_PACKS: Dict[str, Dict[str, str]] = {
    "rain": {"label": "Soft Rain", "mood": "calm", "loop": "rain_loop.ogg"},
    "library": {"label": "Quiet Library", "mood": "focused", "loop": "library_loop.ogg"},
    "lofi": {"label": "Lo-Fi Study Beats", "mood": "steady", "loop": "lofi_loop.ogg"},
    "brown_noise": {"label": "Brown Noise", "mood": "masking", "loop": "brown_noise.ogg"},
    "none": {"label": "Silent", "mood": "minimal", "loop": ""},
}


@dataclass(frozen=True)
class TimerPreset:
    mode: FocusMode
    focus_minutes: int
    break_minutes: int
    long_break_minutes: int = 15
    cycles_before_long_break: int = 4


PRESETS: Dict[FocusMode, TimerPreset] = {
    FocusMode.POMODORO: TimerPreset(FocusMode.POMODORO, 25, 5, 15, 4),
    FocusMode.FLOW: TimerPreset(FocusMode.FLOW, 50, 10, 20, 2),
    FocusMode.DEEP_WORK: TimerPreset(FocusMode.DEEP_WORK, 90, 20, 30, 1),
}


@dataclass
class FocusSession:
    session_id: str
    user_id: str
    mode: FocusMode
    planned_minutes: int
    completed_minutes: int = 0
    ambient_sound: str = "none"
    distraction_free: bool = True
    completed: bool = False
    started_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    ended_at: Optional[str] = None
    topic: str = ""


def create_focus_session(
    session_id: str,
    user_id: str,
    mode: FocusMode = FocusMode.POMODORO,
    ambient_sound: str = "none",
    distraction_free: bool = True,
    topic: str = "",
) -> FocusSession:
    """Create a new focus session using the preset for the selected mode."""
    preset = PRESETS.get(mode, PRESETS[FocusMode.POMODORO])
    sound = ambient_sound if ambient_sound in AMBIENT_SOUND_PACKS else "none"
    return FocusSession(
        session_id=session_id,
        user_id=user_id,
        mode=mode,
        planned_minutes=preset.focus_minutes,
        ambient_sound=sound,
        distraction_free=distraction_free,
        topic=topic.strip(),
    )


def complete_focus_session(
    session: FocusSession,
    completed_minutes: Optional[int] = None,
) -> FocusSession:
    """Mark a focus session as completed and record its end timestamp."""
    minutes = session.planned_minutes if completed_minutes is None else max(0, completed_minutes)
    session.completed_minutes = minutes
    session.completed = minutes >= max(1, int(session.planned_minutes * 0.8))
    session.ended_at = datetime.now(timezone.utc).isoformat()
    return session


def check_streak_goal(
    sessions: List[FocusSession],
    daily_target_sessions: int = 4,
) -> Dict[str, object]:
    """Evaluate whether today's completed sessions satisfy the streak goal."""
    completed = [s for s in sessions if s.completed]
    total_minutes = sum(s.completed_minutes for s in completed)
    target = max(1, daily_target_sessions)
    goal_met = len(completed) >= target
    return {
        "completed_sessions": len(completed),
        "target_sessions": target,
        "remaining_sessions": max(0, target - len(completed)),
        "total_minutes": total_minutes,
        "goal_met": goal_met,
    }


def build_weekly_focus_report(
    sessions: List[FocusSession],
    days: int = 7,
) -> Dict[str, object]:
    """Summarize focus session analytics over the trailing window for weekly reports."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, days))
    recent = []
    for session in sessions:
        try:
            started = datetime.fromisoformat(session.started_at.replace("Z", "+00:00"))
        except ValueError:
            continue
        if started >= cutoff:
            recent.append(session)

    completed = [s for s in recent if s.completed]
    total_minutes = sum(s.completed_minutes for s in completed)
    by_mode: Dict[str, int] = {}
    for session in completed:
        key = session.mode.value
        by_mode[key] = by_mode.get(key, 0) + session.completed_minutes

    return {
        "window_days": days,
        "total_sessions": len(recent),
        "completed_sessions": len(completed),
        "completion_rate": round(len(completed) / len(recent), 2) if recent else 0.0,
        "total_minutes": total_minutes,
        "total_hours": round(total_minutes / 60.0, 2),
        "minutes_by_mode": by_mode,
    }
