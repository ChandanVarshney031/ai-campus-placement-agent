"""Standardized form validation rules, inline errors, and aria-describedby helpers.

Provides reusable field validators, blur/change error tracking, and submit
error summaries for multi-field placement workspace forms.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any, Callable, Dict, List


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class FieldValidationError:
    """Inline validation error attached to a single form field."""

    field_name: str
    message: str
    aria_id: str

    def to_dict(self) -> Dict[str, str]:
        return asdict(self)


def validate_required(value: Any, label: str = "This field") -> str:
    if value is None or not str(value).strip():
        return f"{label} is required."
    return ""


def validate_email(value: Any, label: str = "Email") -> str:
    text = str(value or "").strip()
    if not text:
        return f"{label} is required."
    if not EMAIL_RE.match(text):
        return f"Please enter a valid {label.lower()} address."
    return ""


def validate_min_length(value: Any, min_len: int, label: str = "This field") -> str:
    text = str(value or "").strip()
    if len(text) < int(min_len):
        return f"{label} must be at least {int(min_len)} characters."
    return ""


def validate_form(
    data: Dict[str, Any],
    rules: Dict[str, List[Callable[[Any], str]]],
) -> Dict[str, Any]:
    """Run field validators and return inline errors plus a submit summary."""
    errors: List[FieldValidationError] = []
    for field_name, validators in rules.items():
        val = data.get(field_name)
        for validator in validators:
            msg = validator(val)
            if msg:
                errors.append(
                    FieldValidationError(
                        field_name=field_name,
                        message=msg,
                        aria_id=f"{field_name}-error",
                    )
                )
                break
    return {
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "errors": [e.to_dict() for e in errors],
        "summary": (
            f"Please fix {len(errors)} highlighted field(s) before submitting."
            if errors
            else ""
        ),
    }
