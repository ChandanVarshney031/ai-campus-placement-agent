"""
Safe Temporary Upload Storage Guard (utils/safe_temp_upload.py)
===============================================================
Restricts temporary upload storage to a dedicated, canonicalized sandbox
directory, blocking path traversal, symlink escapes, and unsafe extensions,
and providing a context manager that guarantees cleanup (#1587).
"""

import contextlib
import os
import re
import urllib.parse
import uuid
from typing import FrozenSet, Iterable, Iterator, Optional

ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".docx", ".txt"}
SAFE_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_-]{3,80}$")
SAFE_LOCALE_RE = re.compile(r"^[A-Za-z0-9_-]{2,16}$")
_ENCODED_TRAVERSAL_RE = re.compile(r"%(?:2e|2f|5c|00)", re.IGNORECASE)


class UnsafeUploadPathError(ValueError):
    """Raised when an upload or download path attempts to escape its target directory."""


def validate_safe_identifier(value: Optional[str], field_name: str = "identifier") -> str:
    """Validate that an ID/UUID/token contains only safe allowlisted characters."""
    raw = "" if value is None else str(value).strip()
    decoded = urllib.parse.unquote(urllib.parse.unquote(raw))
    if (
        not raw
        or _ENCODED_TRAVERSAL_RE.search(raw)
        or ".." in raw
        or ".." in decoded
        or "/" in raw
        or "\\" in raw
        or "/" in decoded
        or "\\" in decoded
        or "\x00" in raw
        or not SAFE_IDENTIFIER_RE.fullmatch(raw)
    ):
        raise UnsafeUploadPathError(f"Invalid {field_name}: unsafe or disallowed characters.")
    return raw


def sanitize_download_filename(raw_name: Optional[str], default: str = "download.pdf") -> str:
    """Sanitize a user/content-derived download_name with a strict allowlist."""
    fallback = os.path.basename(default or "download.pdf") or "download.pdf"
    if not raw_name or not isinstance(raw_name, str):
        return fallback
    decoded = urllib.parse.unquote(raw_name)
    cleaned = decoded.replace("\x00", "").replace("\\", "/").split("/")[-1].strip()
    cleaned = re.sub(r"\.\.+", ".", cleaned)
    stem, ext = os.path.splitext(cleaned)
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or "file"
    safe_ext = re.sub(r"[^A-Za-z0-9.]", "", ext)
    if not safe_ext:
        _, default_ext = os.path.splitext(fallback)
        safe_ext = default_ext
    return f"{safe_stem[:80]}{safe_ext[:12]}"


def resolve_safe_path_in_directory(
    base_dir: str,
    filename: str,
    *,
    allow_symlinks: bool = False,
) -> str:
    """Resolve `filename` inside `base_dir` and reject any traversal or directory escape."""
    raw = "" if filename is None else str(filename).strip()
    decoded = urllib.parse.unquote(urllib.parse.unquote(raw))
    if (
        not raw
        or _ENCODED_TRAVERSAL_RE.search(raw)
        or "/" in raw
        or "\\" in raw
        or "/" in decoded
        or "\\" in decoded
        or ".." in raw
        or ".." in decoded
        or raw.startswith(".")
        or decoded.startswith(".")
        or "\x00" in raw
        or os.path.isabs(raw)
        or os.path.isabs(decoded)
    ):
        raise UnsafeUploadPathError(f"Unsafe path component rejected: {raw!r}")

    root = os.path.realpath(base_dir)
    raw_joined = os.path.join(root, raw)
    if not allow_symlinks and os.path.islink(raw_joined):
        raise UnsafeUploadPathError("Symbolic links are not permitted in target directory.")

    candidate = os.path.realpath(raw_joined)
    try:
        common = os.path.commonpath([root, candidate])
    except ValueError as exc:
        raise UnsafeUploadPathError("Resolved path is outside intended directory.") from exc

    if common != root or candidate == root:
        raise UnsafeUploadPathError("Resolved path escapes intended directory.")
    return candidate


def safe_send_file_in_directory(
    base_dir: str,
    filename: str,
    *,
    as_attachment: bool = True,
    download_name: Optional[str] = None,
    mimetype: Optional[str] = None,
):
    """Verify containment inside `base_dir`, sanitize `download_name`, and serve via `send_file`."""
    from flask import send_file

    resolved = resolve_safe_path_in_directory(base_dir, filename)
    safe_dl = sanitize_download_filename(download_name or filename, default=filename)
    return send_file(
        resolved,
        as_attachment=as_attachment,
        download_name=safe_dl,
        mimetype=mimetype,
    )


def safe_send_from_directory_allowlisted(
    directory: str,
    filename: str,
    allowed_filenames: Iterable[str],
    *,
    mimetype: Optional[str] = None,
):
    """Enforce an explicit allowlist + directory containment before `send_from_directory`."""
    from flask import send_from_directory

    allowed: FrozenSet[str] = frozenset(allowed_filenames)
    if filename not in allowed:
        raise UnsafeUploadPathError(f"File '{filename}' is not in the static allowlist.")
    resolve_safe_path_in_directory(directory, filename)
    root = os.path.realpath(directory)
    return send_from_directory(root, filename, mimetype=mimetype)


def resolve_safe_upload_path(
    base_temp_dir: str,
    original_filename: str,
    allowed_extensions: Optional[set] = None,
) -> str:
    """
    Canonicalizes `base_temp_dir` and returns a unique, traversal-proof generated
    file path inside it.
    """
    exts = allowed_extensions or ALLOWED_UPLOAD_EXTENSIONS
    root = os.path.realpath(base_temp_dir)
    os.makedirs(root, exist_ok=True)

    decoded = urllib.parse.unquote(original_filename or "")
    raw_name = decoded.replace("\x00", "").replace("\\", "/").split("/")[-1].strip()
    _, ext = os.path.splitext(raw_name)
    ext = ext.lower()
    if ext not in exts:
        raise UnsafeUploadPathError(
            f"Unsupported upload extension '{ext}'. Allowed: {sorted(exts)}."
        )

    safe_name = f"upload_{uuid.uuid4().hex[:16]}{ext}"
    return resolve_safe_path_in_directory(root, safe_name)


def validate_existing_temp_path(base_temp_dir: str, target_path: str) -> str:
    """Verifies that an existing path is strictly inside `base_temp_dir`."""
    root = os.path.realpath(base_temp_dir)
    resolved = os.path.realpath(target_path)
    if os.path.commonpath([root, resolved]) != root or resolved == root:
        raise UnsafeUploadPathError(
            f"Path '{target_path}' is outside the allowed temporary upload directory."
        )
    if os.path.islink(target_path):
        raise UnsafeUploadPathError("Symbolic links are not permitted in temporary uploads.")
    return resolved


@contextlib.contextmanager
def managed_temp_upload(
    base_temp_dir: str,
    original_filename: str,
    data: bytes,
) -> Iterator[str]:
    """
    Writes `data` to a safe temporary upload path and guarantees removal
    when the context exits (even if an exception occurs).
    """
    path = resolve_safe_upload_path(base_temp_dir, original_filename)
    try:
        with open(path, "wb") as f:
            f.write(data)
        yield path
    finally:
        if os.path.exists(path):
            os.remove(path)
