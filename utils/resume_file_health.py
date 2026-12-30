"""Technical resume file health report card (size, format, font, text checks).

Evaluates uploaded PDF/DOCX metadata before submission to prevent silent ATS
parsing failures from image-only pages or oversized files.
"""

from __future__ import annotations

from typing import Any, Dict, List


MAX_RECOMMENDED_BYTES = 2 * 1024 * 1024  # 2 MB
ATS_FRIENDLY_FONTS = {"arial", "calibri", "georgia", "helvetica", "inter", "lato", "roboto", "times new roman"}


def evaluate_resume_file_health(
    filename: str,
    file_size_bytes: int,
    has_selectable_text: bool = True,
    page_count: int = 1,
    fonts: List[str] | None = None,
) -> Dict[str, Any]:
    """Return pass/warn/fail technical checks and fix suggestions for a resume file."""
    checks: List[Dict[str, str]] = []
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if ext in ("pdf", "docx"):
        checks.append({"check": "file_format", "status": "pass", "detail": f"Supported format (.{ext})."})
    else:
        checks.append({"check": "file_format", "status": "fail", "detail": "Upload a .pdf or .docx file."})

    if int(file_size_bytes) <= MAX_RECOMMENDED_BYTES:
        checks.append({"check": "file_size", "status": "pass", "detail": "File size is under 2 MB."})
    else:
        checks.append({"check": "file_size", "status": "warn", "detail": "Compress images or export smaller PDF (<2 MB)."})

    if has_selectable_text:
        checks.append({"check": "selectable_text", "status": "pass", "detail": "Text layer detected for ATS parsing."})
    else:
        checks.append({"check": "selectable_text", "status": "fail", "detail": "File appears image-only; export text-based PDF."})

    if int(page_count) <= 2:
        checks.append({"check": "page_count", "status": "pass", "detail": f"{int(page_count)} page(s) is ATS-friendly."})
    else:
        checks.append({"check": "page_count", "status": "warn", "detail": "Consider trimming to 1-2 pages for campus roles."})

    if fonts:
        unusual = [f for f in fonts if f.strip().lower() not in ATS_FRIENDLY_FONTS]
        if unusual:
            checks.append({"check": "fonts", "status": "warn", "detail": f"Non-standard font(s): {', '.join(unusual)}."})
        else:
            checks.append({"check": "fonts", "status": "pass", "detail": "All fonts are ATS-friendly."})

    statuses = {c["status"] for c in checks}
    overall = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
    return {"filename": filename, "overall_status": overall, "checks": checks}
