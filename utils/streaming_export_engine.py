import csv
import io
import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from config import Config
from db.connection import open_sqlite_connection

SUPPORTED_STREAM_FORMATS: Tuple[str, ...] = ("csv", "ndjson", "markdown")

ALLOWED_STREAM_TABLES: Dict[str, Dict[str, Any]] = {
    "weekly_study_blocks": {
        "label": "Weekly Study Plan Blocks",
        "columns": (
            "id",
            "day_name",
            "start_time",
            "end_time",
            "duration_minutes",
            "track_label",
            "topic_title",
            "completed",
        ),
        "order_by": "day_index ASC, start_time ASC",
    },
    "onboarding_milestones": {
        "label": "First-90-Days Onboarding Milestones",
        "columns": (
            "id",
            "phase_label",
            "title",
            "category",
            "completed",
            "impact_note",
            "created_at",
        ),
        "order_by": "phase_key ASC, created_at ASC",
    },
    "mock_interview_scorecards": {
        "label": "Technical Mock Interview Scorecards",
        "columns": (
            "id",
            "problem_title",
            "topic_tag",
            "evaluator_mode",
            "weighted_score_5",
            "readiness_pct",
            "verdict_label",
            "weakest_dimension",
            "created_at",
        ),
        "order_by": "created_at DESC",
    },
    "company_eligibility_rules": {
        "label": "Campus Drive Eligibility Rules",
        "columns": (
            "id",
            "company_name",
            "role_title",
            "ctc_lpa",
            "min_cgpa",
            "min_tenth_pct",
            "min_twelfth_pct",
            "max_active_backlogs",
        ),
        "order_by": "created_at DESC",
    },
}


class StreamingExportError(Exception):
    """Raised when streaming export parameters fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def normalize_stream_format(raw_format: Optional[str]) -> str:
    fmt = (raw_format or "csv").strip().lower()
    if fmt == "md":
        fmt = "markdown"
    if fmt not in SUPPORTED_STREAM_FORMATS:
        raise StreamingExportError(
            f"Unsupported stream format '{raw_format}'. Choose one of: csv, ndjson, markdown."
        )
    return fmt


def validate_stream_row_limit(raw_rows: Any, default: int = 500, max_rows: int = 100_000) -> int:
    if raw_rows is None or str(raw_rows).strip() == "":
        return default
    try:
        count = int(raw_rows)
    except (TypeError, ValueError) as exc:
        raise StreamingExportError("rows must be a positive integer.") from exc
    if not (1 <= count <= max_rows):
        raise StreamingExportError(f"rows must be between 1 and {max_rows}.")
    return count


def _escape_markdown_cell(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).replace("\r\n", " ").replace("\n", " ").replace("|", "\\|")
    return text.strip()


def iter_csv_chunks(
    columns: Sequence[str],
    rows: Iterable[Dict[str, Any]],
) -> Iterator[str]:
    """
    Yields RFC 4180 CSV header and rows one record at a time using a reusable
    single-line `io.StringIO` scratch buffer for constant O(1) memory overhead.
    """
    cols = list(columns)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")

    writer.writerow(cols)
    yield buf.getvalue()
    buf.seek(0)
    buf.truncate(0)

    for row in rows:
        writer.writerow([row.get(c, "") for c in cols])
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)


def iter_ndjson_chunks(
    columns: Sequence[str],
    rows: Iterable[Dict[str, Any]],
) -> Iterator[str]:
    """
    Yields newline-delimited JSON (`application/x-ndjson`) objects lazily,
    serializing and yielding a single record per iteration in O(1) memory.
    """
    cols = list(columns)
    for row in rows:
        projected = {c: row.get(c) for c in cols}
        yield json.dumps(projected, ensure_ascii=False, separators=(",", ":")) + "\n"


def iter_markdown_chunks(
    title: str,
    columns: Sequence[str],
    rows: Iterable[Dict[str, Any]],
) -> Iterator[str]:
    """
    Yields a GitHub Flavored Markdown document header, table separator, and
    row-by-row Markdown table lines incrementally in O(1) memory.
    """
    cols = list(columns)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    yield f"# {title}\n\n"
    yield f"- **Generated At:** {generated_at}\n"
    yield "- **Transfer Mode:** Chunked O(1) Streaming Export\n\n"

    header_line = "| " + " | ".join(_escape_markdown_cell(c) for c in cols) + " |\n"
    separator_line = "| " + " | ".join("---" for _ in cols) + " |\n"
    yield header_line
    yield separator_line

    row_emitted = False
    for row in rows:
        row_emitted = True
        cells = [_escape_markdown_cell(row.get(c, "")) for c in cols]
        yield "| " + " | ".join(cells) + " |\n"

    if not row_emitted:
        empty_cells = ["_No records_"] + [""] * max(0, len(cols) - 1)
        yield "| " + " | ".join(empty_cells) + " |\n"


def iter_synthetic_placement_rows(row_count: int) -> Iterator[Dict[str, Any]]:
    """
    Lazy generator producing deterministic placement drive benchmark records
    without materializing a list in RAM.
    """
    branches = ("CSE", "IT", "AI&DS", "ECE")
    companies = ("Atlassian", "Barclays", "PubMatic", "PhonePe", "Razorpay", "NVIDIA")
    statuses = ("Shortlisted", "OA Cleared", "Technical Round 2", "Offer Extended")

    for idx in range(1, row_count + 1):
        yield {
            "record_id": f"REC-{idx:06d}",
            "student_roll": f"BE26{(idx % 450) + 1:03d}",
            "branch": branches[idx % len(branches)],
            "cgpa": round(6.8 + ((idx * 7) % 31) * 0.1, 2),
            "company": companies[idx % len(companies)],
            "ctc_lpa": round(9.5 + ((idx * 3) % 38) * 0.5, 1),
            "stage": statuses[idx % len(statuses)],
        }


def iter_sqlite_table_rows(
    table_name: str,
    user_id: str,
    db_path: Optional[str] = None,
    fetch_batch_size: int = 64,
) -> Tuple[str, Sequence[str], Iterator[Dict[str, Any]]]:
    """
    Opens a read-only SQLite cursor (`fetchmany(fetch_batch_size)`) over an
    allow-listed persistent table scoped to `user_id`, yielding rows lazily so
    memory usage stays bounded regardless of table row count.
    """
    meta = ALLOWED_STREAM_TABLES.get(table_name)
    if meta is None:
        raise StreamingExportError(
            f"Unsupported export table '{table_name}'. Allowed tables: {', '.join(sorted(ALLOWED_STREAM_TABLES.keys()))}."
        )

    columns: Tuple[str, ...] = tuple(meta["columns"])
    label: str = str(meta["label"])
    order_by: str = str(meta["order_by"])
    target_db = db_path or Config.DATABASE_PATH

    def _row_generator() -> Iterator[Dict[str, Any]]:
        if not os.path.exists(target_db):
            return

        conn = open_sqlite_connection(target_db)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
        try:
            table_exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table_name,),
            ).fetchone()
            if not table_exists:
                return

            from utils.sql_safety import build_select_sql

            sql = build_select_sql(
                table_name,
                columns=columns,
                where_sql="WHERE user_id = ?",
                order_by_sql="ORDER BY " + order_by,
                table_allowlist=ALLOWED_STREAM_TABLES.keys(),
            )
            cursor = conn.execute(sql, (user_id,))
            while True:
                batch = cursor.fetchmany(fetch_batch_size)
                if not batch:
                    break
                for r in batch:
                    yield dict(r)
        finally:
            conn.close()

    return label, columns, _row_generator()


def build_streaming_response_spec(
    export_format: str,
    title: str,
    columns: Sequence[str],
    rows: Iterable[Dict[str, Any]],
    filename_stem: str,
) -> Tuple[Iterator[str], str, str]:
    """
    Selects the appropriate O(1) chunk generator, MIME type, and attachment
    filename for `export_format` (`csv`, `ndjson`, `markdown`).
    """
    fmt = normalize_stream_format(export_format)
    safe_stem = "".join(
        ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in (filename_stem or "export")
    ).strip("_") or "export"

    if fmt == "csv":
        return (
            iter_csv_chunks(columns=columns, rows=rows),
            "text/csv; charset=utf-8",
            f"{safe_stem}.csv",
        )
    if fmt == "ndjson":
        return (
            iter_ndjson_chunks(columns=columns, rows=rows),
            "application/x-ndjson; charset=utf-8",
            f"{safe_stem}.ndjson",
        )
    return (
        iter_markdown_chunks(title=title, columns=columns, rows=rows),
        "text/markdown; charset=utf-8",
        f"{safe_stem}.md",
    )
