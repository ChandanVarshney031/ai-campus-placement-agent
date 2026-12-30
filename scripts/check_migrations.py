#!/usr/bin/env python3
"""Validate migration numbering, ordering, gaps, and idempotency (#3400).

Inspects the repository's numbered migrations in ``db.migrations.MIGRATIONS``
(and optionally SQL migration directories matching ``utils.migrations``), checks
for duplicate version numbers, gaps, and out-of-order definitions, suggests the
next free number on conflicts, and executes every migration on both an empty
SQLite database and previous-version databases to verify idempotency.
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import types
from typing import Any, Iterable, Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Allow standalone execution in minimal CI syntax-validation jobs without python-dotenv.
if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
    _dotenv_stub = types.ModuleType("dotenv")
    _dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = _dotenv_stub

from db.migrations import (  # noqa: E402
    MIGRATIONS,
    Migration,
    _parse_version_number,
    _record_applied_migration,
    ensure_migration_table,
    run_migrations,
)
from utils.migrations import (  # noqa: E402
    _split_sql_statements,
    get_available_migrations,
    run_database_migrations,
)

DEFAULT_SNAPSHOTS_DIR = PROJECT_ROOT / "tests" / "fixtures" / "schema_snapshots"
_NUMBERED_VERSION_RE = re.compile(r"^(\d{3,})_([a-z0-9_]+)$")

# Historical parallel-PR duplicates already merged prior to #3400 and persisted in
# live databases/tests. Any new migration reusing these numbers still fails CI.
LEGACY_DUPLICATE_GROUPS: dict[int, frozenset[str]] = {
    23: frozenset(
        {
            "023_student_courses",
            "023_phone_screening_progress",
            "023_announcement_webhooks",
            "023_student_referral_invites",
            "023_placement_qa_forum",
            "023_hackathon_achievements",
            "023_extempore_attempts",
            "023_email_writing_practice",
        }
    ),
    24: frozenset(
        {
            "024_roadmap_skill_refresh",
            "024_post_interview_journal",
            "024_interviewer_style_column",
        }
    ),
    25: frozenset(
        {
            "025_calendar_ics_sequence_and_status",
            "025_practice_question_history",
            "025_user_timezone_and_streak_migration",
            "025_fts5_notes_questions",
        }
    ),
}


@dataclasses.dataclass(frozen=True)
class MigrationItem:
    """Normalized representation of a registry or SQL-file migration."""

    version: str
    label: str  # Descriptive filename or registry name for error messages
    version_num: int | None
    kind: str  # "registry" or "sql"
    action: Any = None
    sql_path: Path | None = None


@dataclasses.dataclass(frozen=True)
class MigrationAuditReport:
    """Structured result of migration sequence and idempotency verification."""

    source: str
    listed_migrations: tuple[str, ...]
    next_free_number: str
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    empty_db_verified: bool
    previous_db_snapshots_checked: tuple[str, ...]

    @property
    def ok(self) -> bool:
        """Return True when zero errors occurred."""
        return not self.errors

    @property
    def exit_code(self) -> int:
        """Return 0 when ok, else 1."""
        return 0 if self.ok else 1


def format_migration_number(num: int) -> str:
    """Format a positive integer migration number with 3-digit zero padding."""
    return f"{num:03d}"


def collect_registry_migrations(migrations: Sequence[Migration] | None = None) -> list[MigrationItem]:
    """Return ordered list of `MigrationItem` objects from `db.migrations.MIGRATIONS`."""
    source_list = list(MIGRATIONS if migrations is None else migrations)
    return [
        MigrationItem(
            version=mig.version,
            label=f"db/migrations.py:{mig.version}",
            version_num=_parse_version_number(mig.version),
            kind="registry",
            action=mig.action,
        )
        for mig in source_list
    ]


def collect_sql_dir_migrations(migrations_dir: Path) -> list[MigrationItem]:
    """Discover all `.sql` files in `migrations_dir` sorted lexicographically by filename."""
    if not migrations_dir.exists():
        return []
    files = sorted(p for p in migrations_dir.iterdir() if p.is_file() and p.suffix.lower() == ".sql")
    return [
        MigrationItem(
            version=p.stem,
            label=p.name,
            version_num=_parse_version_number(p.stem),
            kind="sql",
            sql_path=p,
        )
        for p in files
    ]


def compute_next_free_number(items: Iterable[MigrationItem]) -> str:
    """Return the next free 3-digit zero-padded migration number after highest existing."""
    nums = [item.version_num for item in items if item.version_num is not None]
    next_num = (max(nums) + 1) if nums else 1
    return format_migration_number(next_num)


def audit_migration_sequence(
    items: Sequence[MigrationItem],
    *,
    allow_legacy_duplicates: bool = True,
) -> tuple[list[str], list[str], str]:
    """Check numbering syntax, duplicates, gaps, and execution order."""
    errors: list[str] = []
    warnings: list[str] = []
    next_free = compute_next_free_number(items)

    if not items:
        errors.append(
            f"No migrations found to validate. Suggested next free number: {next_free}."
        )
        return errors, warnings, next_free

    seen_exact_versions: dict[str, list[str]] = {}
    by_num: dict[int, list[MigrationItem]] = {}
    max_seen_num = 0
    last_item_for_max: MigrationItem | None = None

    for item in items:
        seen_exact_versions.setdefault(item.version, []).append(item.label)

        num = item.version_num
        match = _NUMBERED_VERSION_RE.match(item.version)
        if num is None or num < 1 or match is None:
            errors.append(
                f"Invalid migration name/file '{item.label}': must start with a zero-padded "
                f"number and snake_case suffix (e.g. '{next_free}_describe_change'). "
                f"Suggested next free number: {next_free}."
            )
            continue

        by_num.setdefault(num, []).append(item)

        if num < max_seen_num and last_item_for_max is not None:
            errors.append(
                f"Out-of-order migration '{item.label}' (number {format_migration_number(num)}) "
                f"appears after '{last_item_for_max.label}' "
                f"(number {format_migration_number(max_seen_num)}). "
                f"Migrations must run in ascending numerical order; suggested next free number: {next_free}."
            )
        elif num >= max_seen_num:
            max_seen_num = num
            last_item_for_max = item

    # Ensure no two entries share identical version identifiers (always fatal).
    for ver, labels in seen_exact_versions.items():
        if len(labels) > 1:
            joined = ", ".join(labels)
            errors.append(
                f"Duplicate migration version '{ver}' defined multiple times ({joined}). "
                f"Suggested next free number: {next_free}."
            )

    # Check duplicate numeric prefixes.
    for num, group in sorted(by_num.items()):
        if len(group) <= 1:
            continue
        versions_in_group = {item.version for item in group}
        allowed_legacy = LEGACY_DUPLICATE_GROUPS.get(num)
        if allow_legacy_duplicates and allowed_legacy is not None and versions_in_group == allowed_legacy:
            warnings.append(
                f"Legacy pre-#3400 duplicate group allowed for {format_migration_number(num)}: "
                f"{', '.join(item.label for item in group)}."
            )
            continue

        conflicting = ", ".join(item.label for item in group)
        errors.append(
            f"Duplicate migration number {format_migration_number(num)} across conflicting "
            f"migrations: {conflicting}. Suggested next free number: {next_free}."
        )

    # For SQL files, verify filename sort order matches numeric sort order.
    sql_items = [item for item in items if item.kind == "sql" and item.version_num is not None]
    if sql_items:
        lex_order = [item.label for item in sorted(sql_items, key=lambda i: i.label)]
        num_order = [item.label for item in sorted(sql_items, key=lambda i: (i.version_num, i.label))]
        if lex_order != num_order:
            errors.append(
                "Migration files do not sort identically alphabetically and numerically: "
                f"alphabetical={lex_order} vs numeric={num_order}. "
                f"Use consistent 3-digit zero-padded prefixes; suggested next free number: {next_free}."
            )

    # Check sequence gaps between 1 and max_num.
    if by_num:
        present_nums = sorted(by_num.keys())
        max_num = present_nums[-1]
        expected = 1
        while expected <= max_num:
            if expected not in by_num:
                prev_existing = max((n for n in present_nums if n < expected), default=None)
                next_existing = min((n for n in present_nums if n > expected), default=None)
                neighbor_parts: list[str] = []
                if prev_existing is not None:
                    neighbor_parts.append(
                        f"after {', '.join(i.label for i in by_num[prev_existing])}"
                    )
                if next_existing is not None:
                    neighbor_parts.append(
                        f"before {', '.join(i.label for i in by_num[next_existing])}"
                    )
                context = f" ({' and '.join(neighbor_parts)})" if neighbor_parts else ""
                errors.append(
                    f"Migration number gap detected: missing {format_migration_number(expected)}"
                    f"{context}. Suggested next free number: {next_free}."
                )
            expected += 1

    return errors, warnings, next_free


def _execute_sql_file(cursor: sqlite3.Cursor, sql_path: Path) -> None:
    """Execute all statements in a SQL migration file inside current cursor/transaction."""
    statements = _split_sql_statements(sql_path.read_text(encoding="utf-8"))
    for stmt in statements:
        cursor.execute(stmt)


def verify_registry_idempotency(
    migrations: Sequence[Migration] | None = None,
    *,
    snapshots_dir: Path | None = DEFAULT_SNAPSHOTS_DIR,
) -> tuple[list[str], bool, tuple[str, ...]]:
    """Run every registry migration twice on an empty DB and on previous-version snapshots."""
    source_list = list(MIGRATIONS if migrations is None else migrations)
    errors: list[str] = []
    empty_ok = False
    checked_snapshots: list[str] = []

    # 1. Empty database: apply step-by-step and run each migration twice to test idempotency.
    with tempfile.TemporaryDirectory() as tmpdir:
        empty_db = Path(tmpdir) / "empty_check.db"
        conn = sqlite3.connect(str(empty_db))
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            cur = conn.cursor()
            ensure_migration_table(cur)
            conn.commit()
            for mig in source_list:
                try:
                    if getattr(conn, "in_transaction", False):
                        conn.commit()
                    conn.execute("BEGIN")
                    mig.action(cur)
                    _record_applied_migration(cur, mig.version, mig.description)
                    conn.commit()
                except Exception as exc:
                    conn.rollback()
                    errors.append(
                        f"Migration '{mig.version}' failed on empty database: {exc}"
                    )
                    break

                # Re-execute action directly to confirm idempotency of DDL/DML.
                try:
                    if getattr(conn, "in_transaction", False):
                        conn.commit()
                    conn.execute("BEGIN")
                    mig.action(cur)
                    conn.commit()
                except Exception as exc:
                    conn.rollback()
                    errors.append(
                        f"Migration '{mig.version}' is not idempotent on second run "
                        f"(empty database): {exc}"
                    )
                    break
            else:
                empty_ok = True
        finally:
            conn.close()

        # Also check runner idempotency when using default MIGRATIONS registry.
        if empty_ok and migrations is None:
            rerun_count = run_migrations(str(empty_db))
            if rerun_count != 0:
                errors.append(
                    f"run_migrations() re-applied {rerun_count} migration(s) on already-migrated empty DB."
                )

    # 2. Previous-version schema snapshots: upgrade each snapshot & re-run migrations idempotently.
    if migrations is None and snapshots_dir is not None and snapshots_dir.is_dir():
        for snap_path in sorted(snapshots_dir.glob("*.sql")):
            checked_snapshots.append(snap_path.name)
            with tempfile.TemporaryDirectory() as tmpdir:
                snap_db = Path(tmpdir) / f"snap_{snap_path.stem}.db"
                conn = sqlite3.connect(str(snap_db))
                conn.execute("PRAGMA foreign_keys = ON")
                try:
                    conn.executescript(snap_path.read_text(encoding="utf-8"))
                    cur = conn.cursor()
                    cur.execute("SELECT version FROM schema_migrations")
                    pre_applied = {row[0] for row in cur.fetchall()}
                finally:
                    conn.close()

                try:
                    applied_now = run_migrations(str(snap_db))
                    if applied_now != len(source_list) - len(pre_applied):
                        errors.append(
                            f"Snapshot '{snap_path.name}' expected "
                            f"{len(source_list) - len(pre_applied)} pending migrations, applied {applied_now}."
                        )
                    rerun_now = run_migrations(str(snap_db))
                    if rerun_now != 0:
                        errors.append(
                            f"Snapshot '{snap_path.name}' is not idempotent on runner re-run "
                            f"(re-applied {rerun_now})."
                        )
                except Exception as exc:
                    errors.append(
                        f"Failed upgrading previous-version snapshot '{snap_path.name}': {exc}"
                    )
                    continue

                # Re-run each newly applied migration's action once more against upgraded snapshot DB.
                conn = sqlite3.connect(str(snap_db))
                conn.execute("PRAGMA foreign_keys = ON")
                try:
                    cur = conn.cursor()
                    for mig in source_list:
                        if mig.version in pre_applied:
                            continue
                        try:
                            if getattr(conn, "in_transaction", False):
                                conn.commit()
                            conn.execute("BEGIN")
                            mig.action(cur)
                            conn.commit()
                        except Exception as exc:
                            conn.rollback()
                            errors.append(
                                f"Migration '{mig.version}' failed idempotency check after upgrading "
                                f"'{snap_path.name}': {exc}"
                            )
                            break
                finally:
                    conn.close()

    return errors, empty_ok, tuple(checked_snapshots)


def verify_sql_dir_idempotency(migrations_dir: Path) -> tuple[list[str], bool, tuple[str, ...]]:
    """Run every SQL migration on an empty DB and a previous-version DB to verify idempotency."""
    errors: list[str] = []
    empty_ok = False
    prev_checks: list[str] = []
    discovered = get_available_migrations(str(migrations_dir))
    if not discovered:
        return [f"No SQL migration files found in {migrations_dir}"], False, ()

    # 1. Empty DB step-by-step + per-file second run.
    with tempfile.TemporaryDirectory() as tmpdir:
        empty_db = Path(tmpdir) / "sql_empty.db"
        conn = sqlite3.connect(str(empty_db))
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            cur = conn.cursor()
            ensure_migration_table(cur)
            conn.commit()
            for entry in discovered:
                sql_path = Path(entry["filepath"])
                try:
                    if getattr(conn, "in_transaction", False):
                        conn.commit()
                    conn.execute("BEGIN")
                    _execute_sql_file(cur, sql_path)
                    _record_applied_migration(cur, entry["version"], entry["filename"])
                    conn.commit()
                except Exception as exc:
                    conn.rollback()
                    errors.append(
                        f"SQL migration '{entry['filename']}' failed on empty database: {exc}"
                    )
                    break

                try:
                    if getattr(conn, "in_transaction", False):
                        conn.commit()
                    conn.execute("BEGIN")
                    _execute_sql_file(cur, sql_path)
                    conn.commit()
                except Exception as exc:
                    conn.rollback()
                    errors.append(
                        f"SQL migration '{entry['filename']}' is not idempotent on second run: {exc}"
                    )
                    break
            else:
                empty_ok = True
        finally:
            conn.close()

        if empty_ok:
            res = run_database_migrations(str(empty_db), str(migrations_dir))
            if res["applied_count"] != 0:
                errors.append(
                    f"run_database_migrations re-applied {res['applied_count']} file(s) on empty DB."
                )

    # 2. Previous-version DB check: seed prefix 0..k-1 for each migration >= 1, upgrade step k, re-run.
    if len(discovered) >= 2:
        midpoint = len(discovered) // 2
        prev_label = f"prefix:{discovered[midpoint - 1]['filename']}"
        prev_checks.append(prev_label)
        with tempfile.TemporaryDirectory() as tmpdir:
            prev_db = Path(tmpdir) / "sql_prev.db"
            conn = sqlite3.connect(str(prev_db))
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                cur = conn.cursor()
                ensure_migration_table(cur)
                conn.commit()
                for entry in discovered[:midpoint]:
                    conn.execute("BEGIN")
                    _execute_sql_file(cur, Path(entry["filepath"]))
                    _record_applied_migration(cur, entry["version"], entry["filename"])
                    conn.commit()
            except Exception as exc:
                conn.rollback()
                errors.append(
                    f"Failed seeding previous-version DB '{prev_label}': {exc}"
                )
            finally:
                conn.close()

            if not errors:
                res = run_database_migrations(str(prev_db), str(migrations_dir))
                expected_pending = len(discovered) - midpoint
                if res["applied_count"] != expected_pending:
                    errors.append(
                        f"Upgrade from '{prev_label}' expected {expected_pending} migrations, "
                        f"applied {res['applied_count']}."
                    )
                res_again = run_database_migrations(str(prev_db), str(migrations_dir))
                if res_again["applied_count"] != 0:
                    errors.append(
                        f"Upgrade from '{prev_label}' is not idempotent on re-run."
                    )
                else:
                    conn = sqlite3.connect(str(prev_db))
                    conn.execute("PRAGMA foreign_keys = ON")
                    try:
                        cur = conn.cursor()
                        for entry in discovered[midpoint:]:
                            try:
                                conn.execute("BEGIN")
                                _execute_sql_file(cur, Path(entry["filepath"]))
                                conn.commit()
                            except Exception as exc:
                                conn.rollback()
                                errors.append(
                                    f"SQL migration '{entry['filename']}' failed idempotency check "
                                    f"after upgrading from '{prev_label}': {exc}"
                                )
                                break
                    finally:
                        conn.close()

    return errors, empty_ok, tuple(prev_checks)


def check_migrations(
    *,
    migrations_dir: Path | None = None,
    allow_legacy_duplicates: bool = True,
    verify_execution: bool = True,
    snapshots_dir: Path | None = DEFAULT_SNAPSHOTS_DIR,
) -> MigrationAuditReport:
    """Validate migration sequence and optional empty/previous-version idempotency."""
    if migrations_dir is not None:
        items = collect_sql_dir_migrations(migrations_dir)
        source_label = migrations_dir.as_posix()
    else:
        items = collect_registry_migrations()
        source_label = "db/migrations.py (MIGRATIONS)"

    errors, warnings, next_free = audit_migration_sequence(
        items, allow_legacy_duplicates=allow_legacy_duplicates
    )

    empty_ok = False
    prev_checked: tuple[str, ...] = ()
    if verify_execution:
        if migrations_dir is not None:
            exec_errors, empty_ok, prev_checked = verify_sql_dir_idempotency(migrations_dir)
        else:
            exec_errors, empty_ok, prev_checked = verify_registry_idempotency(
                snapshots_dir=snapshots_dir
            )
        errors.extend(exec_errors)

    return MigrationAuditReport(
        source=source_label,
        listed_migrations=tuple(item.label for item in items),
        next_free_number=next_free,
        errors=tuple(errors),
        warnings=tuple(warnings),
        empty_db_verified=empty_ok,
        previous_db_snapshots_checked=prev_checked,
    )


def render_markdown_summary(report: MigrationAuditReport) -> str:
    """Render concise Markdown summary for GitHub Actions job summaries."""
    lines = [
        "## Database Migration Sequence & Idempotency Check",
        "",
        f"- **Source:** `{report.source}`",
        f"- **Migrations listed:** {len(report.listed_migrations)}",
        f"- **Next free number:** `{report.next_free_number}`",
        f"- **Empty DB idempotency:** {'passed' if report.empty_db_verified else 'not verified/failed'}",
        f"- **Previous-version DB checks:** {', '.join(f'`{s}`' for s in report.previous_db_snapshots_checked) or 'none'}",
        f"- **Errors:** {len(report.errors)}",
        "",
    ]
    if report.errors:
        lines.append("### Errors")
        lines.append("")
        for err in report.errors:
            lines.append(f"- {err}")
        lines.append("")
    if report.warnings:
        lines.append("### Legacy Allowlist Notes")
        lines.append("")
        for warn in report.warnings:
            lines.append(f"- {warn}")
        lines.append("")
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check database migrations for duplicates, gaps, ordering, and idempotency."
    )
    parser.add_argument(
        "--migrations-dir",
        type=Path,
        default=None,
        help="Validate SQL migration files in this directory instead of db.migrations.MIGRATIONS.",
    )
    parser.add_argument(
        "--strict-legacy",
        action="store_true",
        help="Treat pre-#3400 legacy duplicate numbers (023-025) as hard errors.",
    )
    parser.add_argument(
        "--skip-execution",
        action="store_true",
        help="Skip executing migrations against empty and previous-version databases.",
    )
    parser.add_argument(
        "--next-number",
        action="store_true",
        help="Print the next free 3-digit migration number and exit 0.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit structured JSON output.",
    )
    parser.add_argument(
        "--summary-file",
        type=Path,
        default=None,
        help="Append Markdown summary to this file (defaults to $GITHUB_STEP_SUMMARY when set).",
    )
    parser.add_argument(
        "--github-annotations",
        action="store_true",
        default=os.environ.get("GITHUB_ACTIONS", "").lower() == "true",
        help="Emit ::error / ::notice GitHub Actions annotations.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for migration sequence & idempotency verification."""
    args = _parse_args(argv)

    if args.next_number:
        items = (
            collect_sql_dir_migrations(args.migrations_dir)
            if args.migrations_dir is not None
            else collect_registry_migrations()
        )
        print(compute_next_free_number(items))
        return 0

    report = check_migrations(
        migrations_dir=args.migrations_dir,
        allow_legacy_duplicates=not args.strict_legacy,
        verify_execution=not args.skip_execution,
    )

    summary_target = args.summary_file
    if summary_target is None and os.environ.get("GITHUB_STEP_SUMMARY"):
        summary_target = Path(os.environ["GITHUB_STEP_SUMMARY"])
    if summary_target is not None:
        summary_target.parent.mkdir(parents=True, exist_ok=True)
        with summary_target.open("a", encoding="utf-8") as fh:
            fh.write(render_markdown_summary(report))
            fh.write("\n")

    if args.json_output:
        print(json.dumps(dataclasses.asdict(report), indent=2))
        return report.exit_code

    print(
        f"Migration audit ({report.source}): {len(report.listed_migrations)} listed, "
        f"next_free={report.next_free_number}, errors={len(report.errors)}"
    )
    for label in report.listed_migrations:
        print(f"  - {label}")
    for warn in report.warnings:
        print(f"[NOTE] {warn}")
    for err in report.errors:
        if args.github_annotations:
            print(f"::error::{err}")
        print(f"[FAIL] {err}")

    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
