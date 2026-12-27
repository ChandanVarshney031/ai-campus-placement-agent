"""
Screen-Reader Friendly Analysis Progress Helper (utils/a11y_progress.py)
========================================================================
Filters noisy percentage updates so screen-reader live regions only announce
meaningful state transitions: started, stage changes, completed, or failed (#1302, #2944).
"""

from typing import Any, Dict, Optional

MEANINGFUL_STATES = {"started", "completed", "failed", "error", "cancelled"}

STAGE_ORDER = (
    "Reading file",
    "Checking structure",
    "Analysing with AI",
    "Building report",
)


def format_stage_failure_message(
    stage_label: str,
    step_label: Optional[str] = None,
    detail: Optional[str] = None,
) -> str:
    """Builds a failure message that explicitly states which stage failed (#2944)."""
    clean_stage = (stage_label or "").strip() or "Analysis"
    clean_step = (step_label or "").strip()
    clean_detail = (detail or "").strip()

    if clean_step and clean_step.lower() != clean_stage.lower():
        prefix = f"Failed at stage {clean_stage} ({clean_step})"
    else:
        prefix = f"Failed at stage {clean_stage}"

    if clean_detail:
        return f"{prefix}: {clean_detail}"
    return f"{prefix}."


def build_aria_announcement(
    status: str,
    previous_status: Optional[str] = None,
    task_label: str = "Resume analysis",
    stage: Optional[str] = None,
    previous_stage: Optional[str] = None,
    failed_stage: Optional[str] = None,
    error_message: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Returns an ARIA live-region announcement payload only when a meaningful
    state or stage transition occurs, avoiding distracting per-percent updates.
    """
    norm_status = (status or "").strip().lower()
    prev_norm = (previous_status or "").strip().lower()
    norm_stage = (stage or "").strip()
    prev_stage = (previous_stage or "").strip()

    if norm_status == "in_progress" and norm_stage and norm_stage != prev_stage:
        return {
            "should_announce": True,
            "aria_live": "polite",
            "role": "status",
            "message": f"{task_label}: {norm_stage}.",
        }

    if norm_status not in MEANINGFUL_STATES or norm_status == prev_norm:
        return {"should_announce": False, "aria_live": "off", "message": ""}

    if norm_status in ("failed", "error"):
        stage_part = (failed_stage or norm_stage or "").strip()
        if stage_part:
            detail_part = f" {error_message.strip()}" if error_message and error_message.strip() else ""
            msg = f"{task_label} failed during {stage_part}.{detail_part}"
        else:
            msg = f"{task_label} failed. Please review the error message."
        return {
            "should_announce": True,
            "aria_live": "assertive",
            "role": "alert",
            "message": msg,
        }

    messages = {
        "started": f"{task_label} has started.",
        "completed": f"{task_label} is complete. Results are ready.",
        "cancelled": f"{task_label} was cancelled.",
    }
    return {
        "should_announce": True,
        "aria_live": "polite",
        "role": "status",
        "message": messages[norm_status],
    }
