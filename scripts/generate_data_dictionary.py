"""
Database Data Dictionary Generator & Staleness Checker (#1145, #1994)
=====================================================================
Introspects all tables, columns, constraints, foreign keys, and indexes across
`db/migrations.py`, service DDL statements in `db/*.py` and `utils/*.py`,
and runtime column upgraders (`season_rollover_service`, `schema_column_upgrader`),
merges human descriptions and sensitive/personal-data classifications from
`data/data_dictionary_annotations.json`, and generates or validates
`docs/data-dictionary.md` (and legacy `docs/DATA_DICTIONARY.md`).

Usage:
  python scripts/generate_data_dictionary.py          # Write docs/data-dictionary.md & docs/DATA_DICTIONARY.md
  python scripts/generate_data_dictionary.py --check  # Exit 1 if missing, stale, or undocumented columns exist
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import re
import sqlite3
import sys
import tempfile
import types
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from db.connection import open_sqlite_connection

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_ANNOTATIONS_PATH = PROJECT_ROOT / "data" / "data_dictionary_annotations.json"
CANONICAL_OUTPUT_PATH = PROJECT_ROOT / "docs" / "data-dictionary.md"
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "docs" / "DATA_DICTIONARY.md"
DEFAULT_OUTPUT_PATHS = (CANONICAL_OUTPUT_PATH, DEFAULT_OUTPUT_PATH)

_CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z0-9_]+)\s*\(",
    re.IGNORECASE,
)
_CREATE_INDEX_RE = re.compile(
    r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?[a-zA-Z0-9_]+\s+ON\s+[a-zA-Z0-9_]+\s*\([^;\n]+\)",
    re.IGNORECASE,
)
_ALTER_COL_RE = re.compile(
    r"ALTER\s+TABLE\s+([a-zA-Z0-9_]+)\s+ADD\s+COLUMN\s+[^;\n]+",
    re.IGNORECASE,
)
_FORMAT_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")

# Fallback personal-data heuristic rules keyed by exact/substring column match
_PII_COLUMN_RULES: List[Tuple[Tuple[str, ...], str, str, str]] = [
    (
        ("password_hash", "two_factor_secret", "two_factor_backup_codes", "secret", "code_hash"),
        "Credentials",
        "account_delete",
        "Cryptographic credential or authentication secret.",
    ),
    (
        ("token_hash", "token", "verification_token", "confirm_token", "cancel_token"),
        "Auth / Verification Token",
        "ephemeral_token",
        "Single-use or session authentication token.",
    ),
    (
        ("ip_address", "client_ip", "remote_ip", "ip_masked", "viewer_ip"),
        "Network / IP",
        "ip_anonymization",
        "Client network address (anonymized via ANONYMIZE_IPS where applicable).",
    ),
    (
        (
            "email",
            "new_email",
            "old_email",
            "recipient_email",
            "contact_email",
            "recruiter_email",
        ),
        "Contact Info",
        "account_delete",
        "Email address used for identification or notifications.",
    ),
    (
        ("phone", "contact_phone", "mobile", "hr_contact_info"),
        "Contact Info",
        "account_delete",
        "Telephone number or direct contact information supplied by user.",
    ),
    (
        ("full_name", "student_name", "user_name", "username", "author_name", "name", "recipient_name"),
        "Identity",
        "account_delete",
        "Display or person name.",
    ),
    (
        ("student_id", "user_id", "owner_id", "submitted_by", "created_by", "requester_id", "reviewer_id"),
        "Account Identifier",
        "account_delete",
        "Identifier linking record to a user account.",
    ),
    (
        (
            "resume_text",
            "extracted_resume_text",
            "resume_filename",
            "resume_snippet",
            "results_json",
            "answers_json",
            "questions_json",
            "answer_text",
            "essay_text",
            "transcript",
            "audio_path",
            "code",
            "submitted_code",
            "notes",
            "bio",
            "headline",
            "situation",
            "task",
            "action",
            "result",
        ),
        "Resume & Career Content",
        "analysis_delete",
        "Candidate-authored resume, code, story, or interview content.",
    ),
    (
        ("linkedin_url", "github_url", "portfolio_url", "website_url"),
        "Social / Portfolio Link",
        "account_delete",
        "External professional or portfolio URL.",
    ),
    (
        ("college", "department", "cgpa", "grade_value", "grad_year", "graduation_year", "backlogs", "skills_json", "target_role", "target_company"),
        "Academic & Career Profile",
        "account_delete",
        "Candidate academic or placement preference attribute.",
    ),
    (
        ("user_agent", "client_label", "device"),
        "Device Metadata",
        "ephemeral_token",
        "Client browser or device metadata.",
    ),
]

_COMPENSATION_PII_TABLES = {
    "career_preferences",
    "student_job_offers",
    "application_offer_decision_notes",
}


def extract_ddl_statements_from_source(
    source_text: str,
) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]], List[str]]:
    """
    Extracts static `CREATE TABLE`, `ALTER TABLE ... ADD COLUMN`, and
    `CREATE [UNIQUE] INDEX` SQL snippets from AST string constants in a Python module.
    """
    create_stmts: List[Tuple[str, str]] = []
    alter_stmts: List[Tuple[str, str]] = []
    index_stmts: List[str] = []

    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return create_stmts, alter_stmts, index_stmts

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        text = node.value
        upper = text.upper()

        if "CREATE TABLE" in upper:
            for match in _CREATE_TABLE_RE.finditer(text):
                start = match.start()
                depth = 0
                end: Optional[int] = None
                for pos in range(match.end() - 1, len(text)):
                    ch = text[pos]
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        if depth == 0:
                            end = pos + 1
                            break
                if end is not None:
                    ddl = text[start:end]
                    if not _FORMAT_PLACEHOLDER_RE.search(ddl):
                        create_stmts.append((match.group(1), ddl))

        if "ALTER TABLE" in upper and "ADD COLUMN" in upper:
            for match in _ALTER_COL_RE.finditer(text):
                stmt = match.group(0).strip().rstrip(";")
                if not _FORMAT_PLACEHOLDER_RE.search(stmt):
                    alter_stmts.append((match.group(1), stmt))

        if "CREATE INDEX" in upper or "CREATE UNIQUE INDEX" in upper:
            for match in _CREATE_INDEX_RE.finditer(text):
                stmt = match.group(0).strip().rstrip(";")
                if not _FORMAT_PLACEHOLDER_RE.search(stmt):
                    index_stmts.append(stmt)

    return create_stmts, alter_stmts, index_stmts


def _split_top_level_sql_clauses(table_sql: str) -> List[str]:
    """Splits the inner body of a CREATE TABLE statement by top-level commas."""
    open_idx = table_sql.find("(")
    close_idx = table_sql.rfind(")")
    if open_idx == -1 or close_idx <= open_idx:
        return []
    body = table_sql[open_idx + 1 : close_idx]

    clauses: List[str] = []
    buf: List[str] = []
    depth = 0
    in_single = False
    in_double = False

    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                clause = "".join(buf).strip()
                if clause:
                    clauses.append(clause)
                buf = []
                i += 1
                continue
        buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        clauses.append(tail)
    return clauses


def _parse_ddl_constraints(table_sql: Optional[str]) -> Dict[str, Any]:
    """Extracts column-level and table-level DDL constraint hints from CREATE TABLE SQL."""
    col_clauses: Dict[str, str] = {}
    table_checks: List[str] = []
    unique_groups: List[Tuple[str, ...]] = []

    if not table_sql:
        return {"columns": col_clauses, "table_checks": table_checks, "unique_groups": unique_groups}

    for raw_clause in _split_top_level_sql_clauses(table_sql):
        # Strip SQL line comments for analysis
        lines = [line.split("--", 1)[0].strip() for line in raw_clause.splitlines()]
        cleaned = " ".join(part for part in lines if part)
        if not cleaned:
            continue
        upper = cleaned.upper()

        if upper.startswith(("PRIMARY KEY", "FOREIGN KEY", "CONSTRAINT ")):
            check_m = re.search(r"CHECK\s*\((.+)\)", cleaned, re.IGNORECASE)
            if check_m:
                table_checks.append(f"CHECK ({check_m.group(1).strip()})")
            continue
        if upper.startswith("UNIQUE"):
            uniq_m = re.match(r"UNIQUE\s*\(([^)]+)\)", cleaned, re.IGNORECASE)
            if uniq_m:
                cols = tuple(c.strip().strip('"`[]') for c in uniq_m.group(1).split(",") if c.strip())
                if cols:
                    unique_groups.append(cols)
            continue
        if upper.startswith("CHECK"):
            table_checks.append(cleaned)
            continue

        col_name = cleaned.split(None, 1)[0].strip('"`[]')
        col_clauses[col_name] = cleaned

    return {"columns": col_clauses, "table_checks": table_checks, "unique_groups": unique_groups}


def _extract_column_constraints(
    col_name: str,
    col_clause: str,
    nullable: bool,
    default_val: Optional[str],
    is_pk: bool,
    fk_ref: Optional[str],
    unique_cols: set,
    composite_unique_groups: List[Tuple[str, ...]],
) -> List[str]:
    """Builds ordered human-readable SQL constraints for a single column."""
    constraints: List[str] = []
    upper = (col_clause or "").upper()

    if is_pk:
        constraints.append("PRIMARY KEY AUTOINCREMENT" if "AUTOINCREMENT" in upper else "PRIMARY KEY")
    if not nullable:
        constraints.append("NOT NULL")
    if col_name in unique_cols or re.search(r"\bUNIQUE\b", upper):
        constraints.append("UNIQUE")
    else:
        for grp in composite_unique_groups:
            if col_name in grp:
                constraints.append(f"UNIQUE ({', '.join(grp)})")
    if "COLLATE NOCASE" in upper:
        constraints.append("COLLATE NOCASE")

    check_match = re.search(r"\bCHECK\s*\(([^)]+)\)", col_clause or "", re.IGNORECASE)
    if check_match:
        constraints.append(f"CHECK ({check_match.group(1).strip()})")

    if default_val is not None:
        constraints.append(f"DEFAULT {default_val}")
    if fk_ref:
        constraints.append(f"FOREIGN KEY -> {fk_ref}")

    return constraints


def introspect_schema(project_root: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """
    Runs repository migrations, executes service DDL statements across `db/` and `utils/`,
    and applies runtime schema helpers inside a temporary SQLite database, returning complete
    metadata for every table, column, constraint, foreign key, and index.
    """
    root = Path(project_root or PROJECT_ROOT)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
        _dotenv_stub = types.ModuleType("dotenv")
        _dotenv_stub.load_dotenv = lambda *args, **kwargs: False
        sys.modules["dotenv"] = _dotenv_stub

    import config
    from db.migrations import run_migrations

    create_pool: List[Tuple[str, str]] = []
    alter_pool: List[Tuple[str, str]] = []
    index_pool: List[str] = []
    for pkg in ("db", "utils"):
        pkg_dir = root / pkg
        if not pkg_dir.exists():
            continue
        for py in sorted(pkg_dir.rglob("*.py")):
            src = py.read_text(encoding="utf-8", errors="ignore")
            creates, alters, idxs = extract_ddl_statements_from_source(src)
            create_pool.extend(creates)
            alter_pool.extend(alters)
            index_pool.extend(idxs)

    schema: Dict[str, Dict[str, Any]] = {}
    with tempfile.TemporaryDirectory() as td:
        db_file = str(Path(td) / "data_dictionary_introspect.db")
        prev_db_path = getattr(config, "DATABASE_PATH", None)
        prev_db_url = os.environ.get("DATABASE_URL")
        try:
            os.environ.pop("DATABASE_URL", None)
            config.DATABASE_PATH = db_file
            run_migrations(db_file)

            conn = open_sqlite_connection(db_file)
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                existing_tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                }
                for tbl_name, ddl in create_pool:
                    if tbl_name not in existing_tables:
                        try:
                            conn.execute(ddl)
                            existing_tables.add(tbl_name)
                        except sqlite3.Error:
                            pass

                for tbl_name, alter_sql in alter_pool:
                    if tbl_name in existing_tables:
                        try:
                            conn.execute(alter_sql)
                        except sqlite3.Error:
                            pass

                # Apply runtime upgrader helpers so optional/rollover columns are included too.
                try:
                    from utils.season_rollover_service import ensure_season_rollover_schema

                    ensure_season_rollover_schema(conn.cursor())
                except Exception:
                    pass

                try:
                    from utils.schema_column_upgrader import OPTIONAL_COLUMN_SPECS, ensure_optional_columns

                    for tbl_name, specs in OPTIONAL_COLUMN_SPECS.items():
                        ensure_optional_columns(conn, tbl_name, specs)
                except Exception:
                    pass

                for idx_sql in index_pool:
                    try:
                        conn.execute(idx_sql)
                    except sqlite3.Error:
                        pass

                conn.commit()
                index_sql_map = {
                    r[0]: r[1]
                    for r in conn.execute(
                        "SELECT name, sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"
                    ).fetchall()
                }
                all_tables = sorted(
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                )
                for tbl in all_tables:
                    tbl_sql_row = conn.execute(
                        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
                    ).fetchone()
                    tbl_sql = tbl_sql_row[0] if tbl_sql_row else None
                    ddl_meta = _parse_ddl_constraints(tbl_sql)

                    from utils.sql_safety import build_pragma_table_info_sql, require_valid_identifier

                    valid_tbl = require_valid_identifier(tbl, kind="table")
                    cols_raw = conn.execute(build_pragma_table_info_sql(valid_tbl)).fetchall()
                    fks_raw = conn.execute('PRAGMA foreign_key_list("' + valid_tbl + '")').fetchall()
                    fk_map = {fk[3]: f"{fk[2]}.{fk[4]}" for fk in fks_raw}
                    foreign_keys = [
                        {
                            "column": str(fk[3]),
                            "references_table": str(fk[2]),
                            "references_column": str(fk[4]),
                            "references": f"{fk[2]}.{fk[4]}",
                            "on_update": str(fk[5]),
                            "on_delete": str(fk[6]),
                        }
                        for fk in fks_raw
                    ]

                    idx_raw = conn.execute('PRAGMA index_list("' + valid_tbl + '")').fetchall()
                    indexes: List[Dict[str, Any]] = []
                    single_unique_cols: set = set()
                    composite_unique_groups: List[Tuple[str, ...]] = list(ddl_meta["unique_groups"])

                    for idx in idx_raw:
                        idx_name = require_valid_identifier(str(idx[1]), kind="index")
                        is_unique = bool(idx[2])
                        origin = str(idx[3])
                        info_rows = conn.execute('PRAGMA index_info("' + idx_name + '")').fetchall()
                        idx_cols = [str(ir[2]) for ir in info_rows if ir[2] is not None]
                        if is_unique and len(idx_cols) == 1:
                            single_unique_cols.add(idx_cols[0])
                        elif origin == "u" and len(idx_cols) > 1 and tuple(idx_cols) not in composite_unique_groups:
                            composite_unique_groups.append(tuple(idx_cols))

                        indexes.append(
                            {
                                "name": idx_name,
                                "unique": is_unique,
                                "origin": origin,
                                "columns": idx_cols,
                                "sql": index_sql_map.get(idx_name) or "",
                            }
                        )

                    indexes.sort(key=lambda item: (item["origin"] == "pk", item["name"]))

                    columns = []
                    for c in cols_raw:
                        col_name = str(c[1])
                        col_type = str(c[2] or "TEXT")
                        nullable = not bool(c[3])
                        default_val = None if c[4] is None else str(c[4])
                        is_pk = bool(c[5])
                        fk_ref = fk_map.get(col_name)
                        col_clause = ddl_meta["columns"].get(col_name, "")
                        constraints = _extract_column_constraints(
                            col_name=col_name,
                            col_clause=col_clause,
                            nullable=nullable,
                            default_val=default_val,
                            is_pk=is_pk,
                            fk_ref=fk_ref,
                            unique_cols=single_unique_cols,
                            composite_unique_groups=composite_unique_groups,
                        )
                        columns.append(
                            {
                                "name": col_name,
                                "type": col_type,
                                "nullable": nullable,
                                "default": default_val,
                                "pk": is_pk,
                                "foreign_key": fk_ref,
                                "constraints": constraints,
                                "constraints_text": ", ".join(constraints) if constraints else "—",
                            }
                        )

                    schema[tbl] = {
                        "columns": columns,
                        "foreign_keys": foreign_keys,
                        "indexes": indexes,
                        "table_checks": ddl_meta["table_checks"],
                    }
            finally:
                conn.close()
        finally:
            if prev_db_path is not None:
                config.DATABASE_PATH = prev_db_path
            if prev_db_url is not None:
                os.environ["DATABASE_URL"] = prev_db_url

    return schema


def _classify_column(
    table_name: str,
    col: Dict[str, Any],
    annotations: Dict[str, Any],
) -> Dict[str, Any]:
    col_name = col["name"]
    full_key = f"{table_name}.{col_name}"
    table_meta = (annotations.get("tables") or {}).get(table_name, {})
    col_meta = (annotations.get("columns") or {}).get(full_key, {})

    default_ret = table_meta.get("default_retention")
    is_system_table = default_ret in ("system_telemetry", "catalog_reference")

    if col_meta:
        is_pii = bool(col_meta.get("personal_data", False))
        pii_cat = col_meta.get("pii_category") or ("Personal Data" if is_pii else "None")
        ret_ref = col_meta.get("retention_ref") or default_ret or "account_delete"
        desc = col_meta.get("description") or f"Column `{col_name}` on `{table_name}`."
    else:
        col_low = col_name.lower()
        is_pii = False
        pii_cat = "None"
        ret_ref = default_ret or "catalog_reference"
        desc = ""

        # Skip generic 'name'/'code' tagging inside catalog/system tables like cohort_benchmarks or feature_flags
        for keywords, cat, rule_ret, rule_desc in _PII_COLUMN_RULES:
            if is_system_table and col_low in ("name", "code"):
                continue
            if col_low in keywords or any(col_low.endswith(f"_{kw}") for kw in keywords if len(kw) > 4):
                is_pii = True
                pii_cat = cat
                ret_ref = default_ret or rule_ret
                desc = rule_desc
                break

        if not is_pii and table_name in _COMPENSATION_PII_TABLES and col_low in (
            "base_salary",
            "ctc_lpa",
            "expected_salary_min",
            "bonus",
            "equity_annual",
        ):
            is_pii = True
            pii_cat = "Financial / Offer Compensation"
            ret_ref = default_ret or "account_delete"
            desc = "Candidate compensation figure or salary expectation."

        if not desc:
            if col.get("pk"):
                desc = f"Primary key for `{table_name}`."
            elif col.get("foreign_key"):
                desc = f"References `{col['foreign_key']}`."
            elif col_low in ("created_at", "updated_at", "timestamp", "applied_at"):
                desc = "UTC timestamp recording when the row was created or updated."
            else:
                desc = f"`{col_name}` field stored on `{table_name}`."

    return {
        **col,
        "personal_data": is_pii,
        "pii_category": pii_cat,
        "retention_ref": ret_ref if is_pii else (default_ret or "catalog_reference"),
        "description": desc,
    }


def annotate_schema(
    schema: Dict[str, Dict[str, Any]],
    annotations: Dict[str, Any],
) -> Dict[str, Any]:
    """Enriches introspected schema tables/columns/FKs/indexes with descriptions and sensitivity markings."""
    annotated_tables: Dict[str, Dict[str, Any]] = {}
    total_cols = 0
    pii_cols = 0
    pii_tables = 0
    total_fks = 0
    total_indexes = 0
    total_explicit_indexes = 0

    for tbl_name in sorted(schema.keys()):
        tbl_raw = schema[tbl_name]
        raw_cols = tbl_raw["columns"]
        table_meta = (annotations.get("tables") or {}).get(tbl_name, {})
        enriched_cols = [_classify_column(tbl_name, c, annotations) for c in raw_cols]
        table_has_pii = any(c["personal_data"] for c in enriched_cols)
        fks = tbl_raw.get("foreign_keys", [])
        indexes = tbl_raw.get("indexes", [])

        total_cols += len(enriched_cols)
        pii_cols += sum(1 for c in enriched_cols if c["personal_data"])
        total_fks += len(fks)
        total_indexes += len(indexes)
        total_explicit_indexes += sum(1 for idx in indexes if idx.get("origin") == "c")
        if table_has_pii:
            pii_tables += 1

        annotated_tables[tbl_name] = {
            "name": tbl_name,
            "description": table_meta.get("description") or f"Stores `{tbl_name}` records.",
            "has_personal_data": table_has_pii,
            "columns": enriched_cols,
            "foreign_keys": fks,
            "indexes": indexes,
            "table_checks": tbl_raw.get("table_checks", []),
        }

    return {
        "table_count": len(annotated_tables),
        "column_count": total_cols,
        "personal_data_columns_count": pii_cols,
        "personal_data_tables_count": pii_tables,
        "foreign_key_count": total_fks,
        "index_count": total_indexes,
        "explicit_index_count": total_explicit_indexes,
        "tables": annotated_tables,
    }


def _escape_md_cell(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def _format_index_origin(origin: str, unique: bool) -> str:
    if origin == "pk":
        return "PRIMARY KEY autoindex"
    if origin == "u":
        return "UNIQUE constraint"
    return "Explicit CREATE UNIQUE INDEX" if unique else "Explicit CREATE INDEX"


def render_data_dictionary_markdown(
    annotated: Dict[str, Any],
    annotations: Dict[str, Any],
) -> str:
    """Renders deterministic Markdown documentation from the annotated database schema."""
    ret_paths = annotations.get("retention_deletion_paths") or {}
    lines: List[str] = [
        "# Database Data Dictionary",
        "",
        "> **Auto-generated from database migrations, service schemas, runtime upgraders, and "
        "[data/data_dictionary_annotations.json](../data/data_dictionary_annotations.json).**  ",
        "> Regenerate after any schema change with `python scripts/generate_data_dictionary.py` "
        "or verify freshness in CI via `python scripts/generate_data_dictionary.py --check`.",
        "",
        "## Overview",
        "",
        f"- **Total Tables**: {annotated['table_count']}",
        f"- **Total Columns**: {annotated['column_count']}",
        f"- **Foreign Keys**: {annotated['foreign_key_count']}",
        f"- **Database Indexes**: {annotated['index_count']} ({annotated['explicit_index_count']} explicit DDL indexes + unique/PK constraint indexes)",
        f"- **Sensitive / Personal Data Columns Marked (`PII`)**: {annotated['personal_data_columns_count']} "
        f"across {annotated['personal_data_tables_count']} tables",
        "",
        "## Personal Data Retention & Deletion Paths",
        "",
        "Columns marked **Yes** under `Sensitive (PII)` are governed by the following retention and deletion workflows:",
        "",
        "| Retention Key | Policy / Path | Enforcement & Code Reference |",
        "|---|---|---|",
    ]

    for key in sorted(ret_paths.keys()):
        entry = ret_paths[key]
        lines.append(
            f"| [`{key}`](#personal-data-retention--deletion-paths) | "
            f"**{_escape_md_cell(entry.get('label', key))}** | "
            f"{_escape_md_cell(entry.get('mechanism', ''))} |"
        )

    lines.extend([
        "",
        "## Sensitive Columns Index (Privacy Audit)",
        "",
        "Quick-reference index of every column marked sensitive (`PII`) for privacy, redaction, and GDPR/retention reviews:",
        "",
        "| Table | Column | Type | Sensitivity Category | Retention / Deletion | Meaning |",
        "|---|---|---|---|---|---|",
    ])

    for tbl_name, tbl in annotated["tables"].items():
        for col in tbl["columns"]:
            if not col["personal_data"]:
                continue
            ret_key = col["retention_ref"]
            ret_label = (ret_paths.get(ret_key) or {}).get("label", ret_key)
            lines.append(
                f"| [`{tbl_name}`](#{tbl_name}) | `{col['name']}` | `{_escape_md_cell(col['type'])}` | "
                f"**{_escape_md_cell(col['pii_category'])}** | "
                f"[{_escape_md_cell(ret_label)}](#personal-data-retention--deletion-paths) | "
                f"{_escape_md_cell(col['description'])} |"
            )

    lines.extend([
        "",
        "## Foreign Keys & Relationships",
        "",
        "| Table | Column | References | On Update | On Delete |",
        "|---|---|---|---|---|",
    ])

    for tbl_name, tbl in annotated["tables"].items():
        for fk in tbl["foreign_keys"]:
            lines.append(
                f"| [`{tbl_name}`](#{tbl_name}) | `{fk['column']}` | "
                f"`{fk['references_table']}({fk['references_column']})` | "
                f"`{fk['on_update']}` | `{fk['on_delete']}` |"
            )

    lines.extend([
        "",
        "## Database Indexes",
        "",
        "| Table | Index Name | Unique | Origin | Columns |",
        "|---|---|:---:|---|---|",
    ])

    for tbl_name, tbl in annotated["tables"].items():
        for idx in tbl["indexes"]:
            cols_str = ", ".join(f"`{c}`" for c in idx["columns"]) if idx["columns"] else "*(expression)*"
            unique_str = "YES" if idx["unique"] else "No"
            origin_str = _format_index_origin(idx["origin"], idx["unique"])
            lines.append(
                f"| [`{tbl_name}`](#{tbl_name}) | `{idx['name']}` | {unique_str} | "
                f"{origin_str} | {cols_str} |"
            )

    lines.extend([
        "",
        "## Tables Index",
        "",
    ])

    for tbl_name, tbl in annotated["tables"].items():
        pii_badge = " *(contains sensitive/personal data)*" if tbl["has_personal_data"] else ""
        lines.append(f"- [`{tbl_name}`](#{tbl_name}){pii_badge}")

    lines.append("")

    for tbl_name, tbl in annotated["tables"].items():
        lines.extend([
            f"## {tbl_name}",
            "",
            tbl["description"],
            "",
            "| Column | Type | Constraints | Nullable | Default | PK | Sensitive (PII) | Retention / Deletion | Meaning |",
            "|---|---|---|:---:|---|:---:|:---:|---|---|",
        ])

        for col in tbl["columns"]:
            nullable_str = "YES" if col["nullable"] else "NO"
            pk_str = "YES" if col["pk"] else ""
            default_str = f"`{_escape_md_cell(col['default'])}`" if col["default"] is not None else "—"
            constraints_str = (
                f"`{_escape_md_cell(col['constraints_text'])}`"
                if col["constraints_text"] != "—"
                else "—"
            )
            if col["personal_data"]:
                pii_str = f"**Yes** ({_escape_md_cell(col['pii_category'])})"
                ret_key = col["retention_ref"]
                ret_label = (ret_paths.get(ret_key) or {}).get("label", ret_key)
                ret_str = f"[{_escape_md_cell(ret_label)}](#personal-data-retention--deletion-paths)"
            else:
                pii_str = "No"
                ret_str = "—"

            lines.append(
                f"| `{col['name']}` | `{_escape_md_cell(col['type'])}` | {constraints_str} | {nullable_str} | "
                f"{default_str} | {pk_str} | {pii_str} | {ret_str} | {_escape_md_cell(col['description'])} |"
            )

        if tbl["foreign_keys"]:
            fk_items = "; ".join(
                f"`{fk['column']}` -> `{fk['references_table']}({fk['references_column']})` "
                f"(ON UPDATE {fk['on_update']}, ON DELETE {fk['on_delete']})"
                for fk in tbl["foreign_keys"]
            )
            lines.append("")
            lines.append(f"- **Foreign Keys:** {fk_items}")
        else:
            lines.append("")
            lines.append("- **Foreign Keys:** None")

        if tbl["indexes"]:
            idx_items = "; ".join(
                f"`{idx['name']}` ({', '.join(idx['columns']) or 'expression'}; "
                f"{'UNIQUE ' if idx['unique'] else ''}{idx['origin']})"
                for idx in tbl["indexes"]
            )
            lines.append(f"- **Indexes:** {idx_items}")
        else:
            lines.append("- **Indexes:** None")

        if tbl["table_checks"]:
            lines.append(f"- **Table Checks:** `{'; '.join(tbl['table_checks'])}`")

        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def build_data_dictionary_markdown(
    project_root: Optional[Path] = None,
    annotations_path: Optional[Path] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Introspects the codebase schema and builds the rendered Data Dictionary Markdown."""
    ann_file = Path(annotations_path or DEFAULT_ANNOTATIONS_PATH)
    annotations = json.loads(ann_file.read_text(encoding="utf-8")) if ann_file.exists() else {}
    schema = introspect_schema(project_root=project_root)
    annotated = annotate_schema(schema, annotations)
    markdown = render_data_dictionary_markdown(annotated, annotations)
    return markdown, annotated


def check_data_dictionary_freshness(
    output_path: Optional[Path] = None,
    annotations_path: Optional[Path] = None,
    project_root: Optional[Path] = None,
) -> Tuple[bool, str]:
    """Returns `(is_up_to_date, status_message)` comparing disk output against live schema."""
    target = Path(output_path or CANONICAL_OUTPUT_PATH)
    expected_md, annotated = build_data_dictionary_markdown(
        project_root=project_root,
        annotations_path=annotations_path,
    )

    if not target.exists():
        return False, f"Missing generated file: {target}. Run `python scripts/generate_data_dictionary.py`."

    actual_md = target.read_text(encoding="utf-8")
    if actual_md != expected_md:
        return False, (
            f"{target} is out of date with the current database schema or annotations "
            f"({annotated['table_count']} tables, {annotated['column_count']} columns). "
            "Run `python scripts/generate_data_dictionary.py` to update it."
        )

    return True, (
        f"{target} is up to date "
        f"({annotated['table_count']} tables, {annotated['column_count']} columns, "
        f"{annotated['foreign_key_count']} foreign keys, {annotated['index_count']} indexes, "
        f"{annotated['personal_data_columns_count']} sensitive columns marked)."
    )


def find_undocumented_columns(
    schema: Dict[str, Dict[str, Any]],
    doc_markdown: str,
) -> List[str]:
    """
    Returns `table.column` pairs that exist in `schema` but are missing from `doc_markdown`.
    Used by tests/CI to fail whenever a database column is not documented.
    """
    missing: List[str] = []
    sections = re.split(r"^## ([a-zA-Z0-9_]+)\s*$", doc_markdown, flags=re.MULTILINE)
    table_sections: Dict[str, str] = {}
    for idx in range(1, len(sections), 2):
        table_sections[sections[idx].strip()] = sections[idx + 1]

    for tbl_name, tbl_info in sorted(schema.items()):
        section_body = table_sections.get(tbl_name)
        if section_body is None:
            for col in tbl_info.get("columns", []):
                missing.append(f"{tbl_name}.{col['name']}")
            continue
        for col in tbl_info.get("columns", []):
            marker = f"| `{col['name']}` | `{col['type']}` |"
            if marker not in section_body:
                missing.append(f"{tbl_name}.{col['name']}")
    return missing


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entrypoint to generate or verify `docs/data-dictionary.md` and `docs/DATA_DICTIONARY.md`."""
    parser = argparse.ArgumentParser(description="Generate or check data dictionary markdown from DB schemas.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify data dictionary files match the current schema without modifying them.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional explicit output markdown file path (defaults to docs/data-dictionary.md and docs/DATA_DICTIONARY.md).",
    )
    parser.add_argument(
        "--annotations",
        default=str(DEFAULT_ANNOTATIONS_PATH),
        help="Annotations JSON file path.",
    )
    args = parser.parse_args(argv)

    targets = [Path(args.output)] if args.output else list(DEFAULT_OUTPUT_PATHS)
    ann_path = Path(args.annotations)

    if args.check:
        expected_md, annotated = build_data_dictionary_markdown(annotations_path=ann_path)
        all_ok = True
        for out_path in targets:
            if not out_path.exists():
                print(
                    f"Missing generated file: {out_path}. "
                    "Run `python scripts/generate_data_dictionary.py`."
                )
                all_ok = False
                continue
            actual_md = out_path.read_text(encoding="utf-8")
            if actual_md != expected_md:
                print(
                    f"{out_path} is out of date with the current database schema or annotations "
                    f"({annotated['table_count']} tables, {annotated['column_count']} columns). "
                    "Run `python scripts/generate_data_dictionary.py` to update it."
                )
                all_ok = False
            else:
                print(
                    f"{out_path} is up to date "
                    f"({annotated['table_count']} tables, {annotated['column_count']} columns, "
                    f"{annotated['foreign_key_count']} foreign keys, {annotated['index_count']} indexes, "
                    f"{annotated['personal_data_columns_count']} sensitive columns marked)."
                )
        return 0 if all_ok else 1

    markdown, annotated = build_data_dictionary_markdown(annotations_path=ann_path)
    for out_path in targets:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(markdown, encoding="utf-8")
        print(
            f"Generated {out_path} ({annotated['table_count']} tables, "
            f"{annotated['column_count']} columns, {annotated['foreign_key_count']} foreign keys, "
            f"{annotated['index_count']} indexes, {annotated['personal_data_columns_count']} sensitive columns)."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
