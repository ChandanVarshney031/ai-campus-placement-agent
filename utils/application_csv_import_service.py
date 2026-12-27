"""Pure-Python Application Tracker CSV import parsing, normalization, preview, and execution.

Issue #2952:
- CSV upload preview with automatic and customizable column mapping
- Per-row validation errors (missing required fields, invalid dates, unknown statuses)
- Normalization of dates (to YYYY-MM-DD) and statuses (to canonical tracker stages)
- Duplicate detection on URL or (company, role, date), flagged and skipped by default
"""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

CANONICAL_STATUSES: List[str] = [
    "Applied",
    "Assessment",
    "Interview",
    "Selected",
    "Rejected",
]

APPLICATION_IMPORT_FIELDS: List[str] = [
    "company_name",
    "role_title",
    "status",
    "application_date",
    "job_url",
    "job_description",
    "notes",
    "location",
    "job_type",
    "experience_level",
]

APPLICATION_IMPORT_MAX_ROWS = 2000
APPLICATION_IMPORT_MAX_BYTES = 5 * 1024 * 1024

COLUMN_HEADER_ALIASES: Dict[str, Tuple[str, ...]] = {
    "company_name": (
        "company",
        "company_name",
        "employer",
        "organisation",
        "organization",
        "firm",
    ),
    "role_title": (
        "role",
        "role_title",
        "job_title",
        "position",
        "title",
    ),
    "status": (
        "status",
        "stage",
        "application_status",
        "current_stage",
    ),
    "application_date": (
        "application_date",
        "date",
        "date_applied",
        "applied_date",
        "applied_on",
    ),
    "job_url": (
        "job_url",
        "url",
        "job_link",
        "link",
    ),
    "job_description": (
        "job_description",
        "description",
        "job_posting",
    ),
    "notes": (
        "notes",
        "note",
        "comments",
    ),
    "location": (
        "location",
        "city",
    ),
    "job_type": (
        "job_type",
        "employment_type",
        "type",
    ),
    "experience_level": (
        "experience_level",
        "experience",
        "seniority",
    ),
}

STATUS_ALIASES: Dict[str, str] = {
    "applied": "Applied",
    "submitted": "Applied",
    "application submitted": "Applied",
    "in review": "Applied",
    "under review": "Applied",
    "pending": "Applied",
    "wishlist": "Applied",
    "saved": "Applied",
    "assessment": "Assessment",
    "oa": "Assessment",
    "online assessment": "Assessment",
    "online test": "Assessment",
    "coding test": "Assessment",
    "coding challenge": "Assessment",
    "aptitude test": "Assessment",
    "test": "Assessment",
    "hackerrank": "Assessment",
    "codility": "Assessment",
    "interview": "Interview",
    "interviewing": "Interview",
    "shortlisted": "Interview",
    "technical": "Interview",
    "technical round": "Interview",
    "technical interview": "Interview",
    "hr": "Interview",
    "hr round": "Interview",
    "hr interview": "Interview",
    "final round": "Interview",
    "onsite": "Interview",
    "phone screen": "Interview",
    "screening": "Interview",
    "selected": "Selected",
    "offer": "Selected",
    "offered": "Selected",
    "offer received": "Selected",
    "accepted": "Selected",
    "offer accepted": "Selected",
    "hired": "Selected",
    "placed": "Selected",
    "rejected": "Rejected",
    "declined": "Rejected",
    "not selected": "Rejected",
    "withdrawn": "Rejected",
    "ghosted": "Rejected",
    "closed": "Rejected",
}

_DATE_FORMATS: Tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d/%m/%y",
    "%d-%m-%y",
)


def normalize_csv_header(header: Optional[str]) -> str:
    """Normalise CSV column headers for automatic field matching."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", (header or "").strip().lower())
    return cleaned.strip("_")


def normalize_text_value(value: Optional[str]) -> str:
    """Normalise free-text fields for case-insensitive duplicate matching."""
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def normalize_url_value(url: Optional[str]) -> str:
    """Normalise URLs by ignoring scheme and trailing slashes."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urlparse(raw)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/").lower()
    query = parsed.query
    return f"{host}{path}{'?' + query if query else ''}"


def normalize_import_date(raw_date: Optional[str]) -> Tuple[str, bool]:
    """Normalise a spreadsheet date string into canonical YYYY-MM-DD.

    Returns ``(normalized_date, was_normalized)``. Empty strings return
    ``("", False)``. Raises ``ValueError`` when the date cannot be parsed.
    """
    text = (raw_date or "").strip()
    if not text:
        return "", False

    # Support ISO timestamps such as 2026-04-12T10:30:00Z or 2026-04-12 10:30:00
    iso_match = re.match(r"^(\d{4}-\d{2}-\d{2})[T ]\d{2}:\d{2}(?::\d{2})?", text)
    if iso_match:
        candidate = iso_match.group(1)
        datetime.strptime(candidate, "%Y-%m-%d")
        return candidate, True

    # Exact canonical format stays unflagged
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return text, False
    except ValueError:
        pass

    collapsed = re.sub(r"\s+", " ", text)
    for fmt in _DATE_FORMATS[1:]:
        try:
            parsed = datetime.strptime(collapsed, fmt)
            return parsed.strftime("%Y-%m-%d"), True
        except ValueError:
            continue

    raise ValueError(
        f"Invalid date '{text}'. Expected YYYY-MM-DD, DD/MM/YYYY, MM/DD/YYYY, or 'DD Mon YYYY'."
    )


def normalize_import_status(raw_status: Optional[str]) -> Tuple[str, bool]:
    """Normalise a spreadsheet status string into one of ``CANONICAL_STATUSES``.

    Returns ``(canonical_status, was_normalized)``. Blank values return ``("Applied", False)``.
    Raises ``ValueError`` when an unrecognised status string is supplied.
    """
    text = (raw_status or "").strip()
    if not text:
        return "Applied", False

    if text in CANONICAL_STATUSES:
        return text, False

    key = re.sub(r"[_/\-]+", " ", text.lower())
    key = re.sub(r"\s+", " ", key).strip()
    if key in STATUS_ALIASES:
        return STATUS_ALIASES[key], True

    raise ValueError(
        f"Unknown status '{text}'. Valid stages: {', '.join(CANONICAL_STATUSES)}."
    )


def suggest_column_mapping(headers: Iterable[str]) -> Dict[str, str]:
    """Suggest field-to-CSV-header mappings from column header names."""
    normalised = {
        normalize_csv_header(header): header
        for header in headers
        if header is not None and str(header).strip()
    }
    mapping: Dict[str, str] = {}
    for field, names in COLUMN_HEADER_ALIASES.items():
        mapping[field] = next((normalised[name] for name in names if name in normalised), "")
    return mapping


def parse_csv_content(
    csv_text: str,
    max_rows: int = APPLICATION_IMPORT_MAX_ROWS,
    max_bytes: int = APPLICATION_IMPORT_MAX_BYTES,
) -> Tuple[List[str], List[Dict[str, str]]]:
    """Parse raw UTF-8 CSV content into ``(headers, rows)`` with structural checks."""
    if not csv_text or not csv_text.strip():
        raise ValueError("The uploaded CSV file is empty.")

    if len(csv_text.encode("utf-8")) > max_bytes:
        raise ValueError("CSV file exceeds the 5 MB limit.")

    cleaned_text = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(cleaned_text))
    if not reader.fieldnames:
        raise ValueError("CSV file must include a header row.")

    headers = [header.strip() for header in reader.fieldnames if header and header.strip()]
    if not headers:
        raise ValueError("CSV header row contains no usable column names.")

    rows: List[Dict[str, str]] = []
    for raw_row in reader:
        # Ignore extra overflow columns keyed by None in csv.DictReader
        clean_row = {
            (k.strip() if isinstance(k, str) else k): (v or "")
            for k, v in raw_row.items()
            if k is not None and str(k).strip()
        }
        rows.append(clean_row)
        if len(rows) > max_rows:
            raise ValueError(
                f"CSV files can import up to {max_rows} rows at a time."
            )

    if not rows:
        raise ValueError("CSV file contains headers but no application rows.")

    return headers, rows


def _normalized_comparable_date(raw_date: Optional[str]) -> str:
    text = (raw_date or "").strip()
    if not text:
        return ""
    try:
        canonical, _ = normalize_import_date(text)
        return canonical
    except ValueError:
        return text.lower()


def find_application_duplicate(
    existing_apps: Iterable[Dict[str, Any]],
    candidate: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Return the first matching duplicate application and reason, or ``None``.

    Matching criteria (in priority order):
    1. Same non-empty normalized ``job_url``.
    2. Same non-empty normalized ``company_name`` and ``role_title`` AND matching
       ``application_date`` (if both records provide a date; if either omits a date,
       company + role still match for backward compatibility).
    """
    candidate_url = normalize_url_value(candidate.get("job_url"))
    candidate_company = normalize_text_value(candidate.get("company_name"))
    candidate_role = normalize_text_value(candidate.get("role_title"))
    candidate_date = _normalized_comparable_date(candidate.get("application_date"))

    for existing in existing_apps:
        existing_url = normalize_url_value(existing.get("job_url"))
        if candidate_url and existing_url and candidate_url == existing_url:
            return {
                "application_id": existing.get("id"),
                "row_number": existing.get("row_number"),
                "reason": "matches an existing application URL",
                "match_type": "url",
            }

        existing_company = normalize_text_value(existing.get("company_name"))
        existing_role = normalize_text_value(existing.get("role_title"))
        existing_date = _normalized_comparable_date(existing.get("application_date"))

        if (
            candidate_company
            and candidate_role
            and candidate_company == existing_company
            and candidate_role == existing_role
        ):
            if candidate_date and existing_date:
                if candidate_date == existing_date:
                    return {
                        "application_id": existing.get("id"),
                        "row_number": existing.get("row_number"),
                        "reason": "matches an existing company, role, and date",
                        "match_type": "company_role_date",
                    }
            else:
                return {
                    "application_id": existing.get("id"),
                    "row_number": existing.get("row_number"),
                    "reason": "matches an existing company and role",
                    "match_type": "company_role",
                }

    return None


def build_application_import_preview(
    headers: Iterable[str],
    rows: Iterable[Dict[str, Any]],
    mapping: Optional[Dict[str, str]] = None,
    existing_apps: Optional[Iterable[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Validate, normalise, and flag duplicates for each CSV row."""
    resolved_mapping = mapping if mapping is not None else suggest_column_mapping(headers)
    existing_list = list(existing_apps or [])
    seen_csv: List[Dict[str, Any]] = []
    preview_rows: List[Dict[str, Any]] = []

    for row_number, raw_row in enumerate(rows, start=2):
        candidate: Dict[str, str] = {
            field: (raw_row.get(resolved_mapping.get(field, ""), "") or "").strip()
            for field in APPLICATION_IMPORT_FIELDS
        }
        raw_snapshot = dict(candidate)
        errors: List[str] = []
        warnings: List[str] = []
        normalized_fields: Dict[str, Dict[str, str]] = {}

        if not candidate["company_name"]:
            errors.append("Company is required")

        if not candidate["role_title"]:
            errors.append("Role title is required")

        # Normalize status and report unknown values
        raw_status = candidate["status"]
        try:
            canonical_status, status_changed = normalize_import_status(raw_status)
            if status_changed:
                normalized_fields["status"] = {
                    "original": raw_status,
                    "normalized": canonical_status,
                }
                warnings.append(f"Status normalised from '{raw_status}' to '{canonical_status}'")
            candidate["status"] = canonical_status
        except ValueError as exc:
            errors.append(str(exc))

        # Normalize date and report invalid formats
        raw_date = candidate["application_date"]
        if raw_date:
            try:
                canonical_date, date_changed = normalize_import_date(raw_date)
                if date_changed:
                    normalized_fields["application_date"] = {
                        "original": raw_date,
                        "normalized": canonical_date,
                    }
                    warnings.append(f"Date normalised from '{raw_date}' to '{canonical_date}'")
                candidate["application_date"] = canonical_date
            except ValueError as exc:
                errors.append(str(exc))

        duplicate = None
        duplicate_source = None
        if not errors:
            duplicate = find_application_duplicate(existing_list, candidate)
            if duplicate:
                duplicate_source = "existing"
            else:
                csv_duplicate = find_application_duplicate(seen_csv, candidate)
                if csv_duplicate:
                    duplicate = {
                        "application_id": None,
                        "row_number": csv_duplicate.get("row_number"),
                        "reason": f"duplicates CSV row {csv_duplicate.get('row_number')} ({csv_duplicate.get('reason', 'matching record')})",
                        "match_type": csv_duplicate.get("match_type"),
                    }
                    duplicate_source = "csv"

            seen_csv.append({**candidate, "row_number": row_number})

        default_action = "error" if errors else ("skip" if duplicate else "import")
        preview_rows.append({
            "row_number": row_number,
            "values": candidate,
            "raw": raw_snapshot,
            "normalized_fields": normalized_fields,
            "errors": errors,
            "warnings": warnings,
            "duplicate": duplicate,
            "duplicate_source": duplicate_source,
            "default_action": default_action,
        })

    return preview_rows


def summarize_import_preview(preview_rows: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    """Return summary counts for a computed preview row list."""
    rows_list = list(preview_rows)
    valid_rows = sum(1 for row in rows_list if not row["errors"])
    invalid_rows = sum(1 for row in rows_list if row["errors"])
    duplicate_rows = sum(1 for row in rows_list if not row["errors"] and row.get("duplicate"))
    ready_to_import_rows = sum(
        1 for row in rows_list if not row["errors"] and not row.get("duplicate")
    )
    normalized_dates = sum(
        1 for row in rows_list if "application_date" in row.get("normalized_fields", {})
    )
    normalized_statuses = sum(
        1 for row in rows_list if "status" in row.get("normalized_fields", {})
    )
    return {
        "total_rows": len(rows_list),
        "valid_rows": valid_rows,
        "invalid_rows": invalid_rows,
        "duplicate_rows": duplicate_rows,
        "ready_to_import_rows": ready_to_import_rows,
        "normalized_dates": normalized_dates,
        "normalized_statuses": normalized_statuses,
    }


def execute_application_import(
    preview_rows: Iterable[Dict[str, Any]],
    save_fn: Callable[[Dict[str, Any]], Any],
    duplicate_actions: Optional[Dict[int, str]] = None,
    update_fn: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
    merge_fn: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    """Apply validated preview rows, skipping duplicates by default."""
    actions = duplicate_actions or {}
    imported = 0
    updated = 0
    merged = 0
    skipped_duplicates = 0
    skipped_invalid = 0
    skipped: List[Dict[str, Any]] = []

    for row in preview_rows:
        row_number = row["row_number"]
        values = row["values"]

        if row.get("errors"):
            skipped_invalid += 1
            skipped.append({"row_number": row_number, "errors": list(row["errors"])})
            continue

        if row.get("duplicate"):
            action = actions.get(row_number, "skip")
            if row.get("duplicate_source") == "csv":
                if action != "keep_both":
                    skipped_duplicates += 1
                    skipped.append({
                        "row_number": row_number,
                        "errors": ["Skipped duplicate CSV row."],
                    })
                    continue
            elif row.get("duplicate_source") == "existing":
                target_id = str(row["duplicate"].get("application_id") or "")
                if action == "skip":
                    skipped_duplicates += 1
                    skipped.append({
                        "row_number": row_number,
                        "errors": ["Skipped duplicate existing application."],
                    })
                    continue
                if action == "update":
                    if not update_fn:
                        raise ValueError("Update handler not configured.")
                    update_fn(target_id, values)
                    updated += 1
                    continue
                if action == "merge":
                    if not merge_fn:
                        raise ValueError("Merge handler not configured.")
                    merge_fn(target_id, values)
                    merged += 1
                    continue
                if action != "keep_both":
                    skipped_duplicates += 1
                    skipped.append({
                        "row_number": row_number,
                        "errors": ["Invalid duplicate action."],
                    })
                    continue

        save_fn(values)
        imported += 1

    return {
        "imported": imported,
        "updated": updated,
        "merged": merged,
        "skipped_duplicates": skipped_duplicates,
        "skipped_invalid": skipped_invalid,
        "skipped": skipped,
    }
