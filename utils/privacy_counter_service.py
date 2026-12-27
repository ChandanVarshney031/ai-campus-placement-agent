"""
Privacy-Preserving Aggregate Counters Service (#2942)
=====================================================
Protects small groups (e.g. a single college, department, or company bucket)
from inference attacks when publishing aggregate counters:

1. Threshold suppression:
   Counters strictly below a configurable minimum threshold `N`
   (`PRIVACY_COUNTER_THRESHOLD`, default 5) are suppressed for non-admin
   viewers and formatted as `"fewer than N"` with no numeric exact value exposed.

2. Granularity rounding:
   Counters `>= N` are rounded to a configurable, documented granularity `G`
   (`PRIVACY_COUNTER_GRANULARITY`, default 5) using nearest-multiple half-up
   integer rounding (`((count + G // 2) // G) * G`, clamped `>= threshold`).

3. Admin-only raw visibility:
   Exact raw integers are returned only when `is_admin=True`.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Mapping, Optional

import config

DEFAULT_COUNTER_THRESHOLD = 5
DEFAULT_COUNTER_GRANULARITY = 5


def _resolve_positive_int(
    override: Optional[int],
    config_attr: str,
    env_var: str,
    default_value: int,
    label: str,
) -> int:
    raw: Any = override
    if raw is None:
        env_val = os.getenv(env_var)
        if env_val is not None and str(env_val).strip():
            raw = env_val
    if raw is None:
        raw = getattr(config, config_attr, default_value)

    try:
        parsed = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a positive integer.") from exc

    if parsed < 1:
        raise ValueError(f"{label} must be at least 1.")
    return parsed


def get_counter_threshold(override: Optional[int] = None) -> int:
    """Return configured suppression threshold N (default 5, >= 1)."""
    return _resolve_positive_int(
        override=override,
        config_attr="PRIVACY_COUNTER_THRESHOLD",
        env_var="PRIVACY_COUNTER_THRESHOLD",
        default_value=DEFAULT_COUNTER_THRESHOLD,
        label="Counter threshold",
    )


def get_counter_granularity(override: Optional[int] = None) -> int:
    """Return configured rounding granularity G (default 5, >= 1)."""
    return _resolve_positive_int(
        override=override,
        config_attr="PRIVACY_COUNTER_GRANULARITY",
        env_var="PRIVACY_COUNTER_GRANULARITY",
        default_value=DEFAULT_COUNTER_GRANULARITY,
        label="Counter granularity",
    )


def round_to_granularity(
    count: int,
    granularity: Optional[int] = None,
    minimum: int = 0,
) -> int:
    """
    Round `count` to the nearest multiple of `granularity` using half-up integer
    rounding, clamping at `minimum` so boundary counts never fall below threshold.
    """
    g = get_counter_granularity(granularity)
    val = max(0, int(count))
    rounded = ((val + (g // 2)) // g) * g
    return max(int(minimum), rounded)


def format_privacy_counter(
    raw_count: int,
    *,
    threshold: Optional[int] = None,
    granularity: Optional[int] = None,
    is_admin: bool = False,
) -> Dict[str, Any]:
    """
    Formats an integer count according to #2942 privacy rules:
    - `count < threshold` -> `"fewer than N"`, `value=None`, `is_suppressed=True`
    - `count >= threshold` -> rounded to multiple of `granularity`, `is_suppressed=False`
    - `is_admin=True` -> includes `raw_value` and displays exact count alongside `public_display`.
    """
    n = get_counter_threshold(threshold)
    g = get_counter_granularity(granularity)
    exact = max(0, int(raw_count))
    is_suppressed = exact < n

    if is_suppressed:
        public_display = f"fewer than {n}"
        public_value: Optional[int] = None
    else:
        rounded = round_to_granularity(exact, granularity=g, minimum=n)
        public_display = str(rounded)
        public_value = rounded

    if is_admin:
        return {
            "display": str(exact),
            "value": exact,
            "raw_value": exact,
            "rounded_value": public_value,
            "public_display": public_display,
            "is_suppressed": is_suppressed,
            "threshold": n,
            "granularity": g,
        }

    return {
        "display": public_display,
        "value": public_value,
        "is_suppressed": is_suppressed,
        "threshold": n,
        "granularity": g,
    }


def anonymize_group_counters(
    counts: Mapping[str, int],
    *,
    threshold: Optional[int] = None,
    granularity: Optional[int] = None,
    is_admin: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Applies `format_privacy_counter` uniformly across a mapping of group keys to counts."""
    return {
        str(group_key): format_privacy_counter(
            count_val,
            threshold=threshold,
            granularity=granularity,
            is_admin=is_admin,
        )
        for group_key, count_val in counts.items()
    }


def get_privacy_counter_policy(
    *,
    threshold: Optional[int] = None,
    granularity: Optional[int] = None,
) -> Dict[str, Any]:
    """Returns the documented suppression threshold and rounding granularity policy."""
    n = get_counter_threshold(threshold)
    g = get_counter_granularity(granularity)
    return {
        "threshold": n,
        "granularity": g,
        "below_threshold_label": f"fewer than {n}",
        "rounding_rule": f"Counts >= {n} are rounded to the nearest multiple of {g} for non-admin viewers.",
        "admin_only_raw": True,
    }
