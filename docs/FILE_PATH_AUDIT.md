# File Path Security & Upload/Download Audit (#3406)

This document inventories every `send_file`, `send_from_directory`, upload save, and runtime cache/report write endpoint or helper across the application, along with its identifier sanitization and directory-containment controls (`utils/safe_temp_upload.py`).

## Shared Controls (`utils/safe_temp_upload.py`)

- `validate_safe_identifier(value, field_name)`: Strict allowlist (`^[A-Za-z0-9_-]{3,80}$`) rejecting raw and double-URL-decoded traversal tokens (`../`, `/`, `\`, `%2e`, `%2f`, `%5c`, null bytes).
- `sanitize_download_filename(raw_name, default)`: Strips path separators, `..`, null bytes, and unallowlisted characters before emitting `Content-Disposition` `download_name`.
- `resolve_safe_path_in_directory(base_dir, filename)`: Canonicalizes `os.path.realpath(base_dir)` and `os.path.realpath(os.path.join(root, filename))`, rejects symlinks, and enforces `os.path.commonpath([root, candidate]) == root` and `candidate != root`.
- `resolve_safe_upload_path(base_temp_dir, original_filename)`: Replaces user-supplied upload names with generated UUID identifiers (`upload_<16 hex><allowed_ext>`) inside the canonical target folder.
- `safe_send_file_in_directory(...)` / `safe_send_from_directory_allowlisted(...)`: Enforces containment, allowlist checks, and filename sanitization before calling Flask `send_file` / `send_from_directory`.

## Complete Callsite Inventory

### 1. `send_from_directory` Calls
| Location | Endpoint / Helper | Safeguard |
|---|---|---|
| `routes/pwa.py:30` | `/manifest.json`, `/sw.js` (`_send_static_file`) | Restricted via `safe_send_from_directory_allowlisted(..., {"manifest.json", "sw.js"})` and containment inside `current_app.static_folder`. |

### 2. Disk-Backed `send_file` Calls
| Location | Endpoint | Safeguard |
|---|---|---|
| `routes/reports.py` | `GET /certificate/<analysis_id>/download` | `validate_safe_identifier(analysis_id)` + `_is_student_authorized` + `resolve_safe_path_in_directory(REPORT_FOLDER, ...)` + `safe_send_file_in_directory`. |
| `routes/reports.py` | `GET /download/<analysis_id>` | `validate_safe_identifier(analysis_id)` + `SAFE_LOCALE_RE` + `_is_student_authorized` + `safe_send_file_in_directory(REPORT_FOLDER, ...)`. |
| `routes/reports.py` | `GET /download/skills-gap/<analysis_id>` | `validate_safe_identifier(analysis_id)` + `SAFE_LOCALE_RE` + `_is_student_authorized` + `safe_send_file_in_directory(REPORT_FOLDER, ...)`. |
| `routes/reports.py` | `GET /download/preparation-summary[/<student_id>]` | `validate_safe_identifier(student_id)` + student ownership isolation + generated `NamedTemporaryFile` + sanitized `download_name`. |
| `routes/interview.py` | `GET /download/interview-transcript/<analysis_id>` | `validate_safe_identifier` on `analysis_id`, `session_id`, and `round` + `_is_student_authorized` + `safe_send_file_in_directory(REPORT_FOLDER, ...)`. |
| `routes/jobs.py` | `GET /company/<company_name>/cheat-sheet` | `validate_safe_identifier(student_id)` + slugged `pdf_filename` + `resolve_safe_path_in_directory` & `safe_send_file_in_directory(REPORT_FOLDER, ...)`. |

### 3. In-Memory (`io.BytesIO`) `send_file` Calls
| Location | Endpoint | Safeguard |
|---|---|---|
| `routes/analysis.py` | `POST /api/cover-letter/download` | Streams `io.BytesIO`; regex-sanitized company `download_name` (no disk access). |
| `routes/analysis.py` | `POST/GET /resume/download[/<file_uuid>]` | `get_resume_review_cache` validates `file_uuid` (`400` on traversal); streams `io.BytesIO`. |
| `routes/analysis.py` | `GET /api/analysis/<analysis_id>/download-clean-resume` | `validate_safe_identifier(analysis_id)` + `_is_student_authorized` + server ID-prefixed files only (removed bare `fname` lookup) + `resolve_safe_path_in_directory(UPLOAD_FOLDER, ...)` + `io.BytesIO` return. |
| `routes/analysis.py` | `POST /api/resume/mentor-share/export` | Streams `io.BytesIO` with fixed sanitized extension (no disk access). |
| `routes/reports.py` | `GET/POST /api/outreach/download` | `_is_student_authorized` + alphanumeric-sanitized `download_name` + `io.BytesIO` stream. |
| `routes/auth.py` | `GET /api/student/data-export/download` | Authenticated student ID only + `io.BytesIO` ZIP/streaming JSON (no disk write). |
| `routes/coding_practice.py` | `POST /api/coding-practice/topics/export` | Streams `io.BytesIO` with fixed `download_name="dsa_topic_progress.json"`. |
| `blueprints/skill_confidence.py` | `GET /api/skill-confidence/export` | Streams `io.BytesIO` with fixed `download_name="skill-confidence-ratings.json"`. |

### 4. Upload Saves & Runtime File Writes
| Location | Path / Helper | Safeguard |
|---|---|---|
| `routes/common.py` | `_extract_and_validate_resume` (`text_path`, `saved_file_path`) | Server-generated UUID `file_uuid`, sanitized filename suffix, extension + magic-byte check, and `resolve_safe_path_in_directory(target_dir, ...)`. |
| `routes/common.py` | `extract_validated_temp_resume_text` | Uses `resolve_safe_upload_path(UPLOAD_FOLDER, ...)` (generated UUID filename, cleaned in `finally`). |
| `routes/common.py` | `save_resume_review_cache` / `get_resume_review_cache` | Strict `validate_safe_identifier(file_uuid)` + `resolve_safe_path_in_directory(UPLOAD_FOLDER, ...)`. |
| `routes/analysis.py` | `/api/resume/compare` (`temp_v1`, `temp_v2`) | Replaced user filename temp paths with `resolve_safe_upload_path(UPLOAD_FOLDER, ...)` + `finally` cleanup. |
| `routes/analysis.py` | `/reanalyze/<analysis_id>` | `validate_safe_identifier(analysis_id)` + `resolve_safe_path_in_directory(UPLOAD_FOLDER, ...)` for file reads/copies. |
| `utils/upload_security_sandbox.py` | `process_in_temp_dir` | Uses `resolve_safe_upload_path(temp_dir, ...)` with generated UUID filename inside isolated `mkdtemp`. |
