"""Hardened upload security checks, decompression bomb guards, and temp-dir sandbox."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import io
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any, Callable, Dict, Optional, Tuple, TypeVar
import xml.etree.ElementTree as ET
import zipfile

T = TypeVar("T")

DEFAULT_MAX_PAGES = int(os.getenv("MAX_RESUME_PAGES", "20"))
DEFAULT_MAX_EXTRACTED_CHARS = int(os.getenv("MAX_EXTRACTED_CHARS", "200000"))
DEFAULT_MAX_ENTRIES = int(os.getenv("MAX_DOCX_ENTRIES", "500"))
DEFAULT_MAX_EXPANDED_BYTES = int(
    os.getenv("MAX_DOCX_UNCOMPRESSED_BYTES", os.getenv("MAX_DOCX_EXPANDED_BYTES", str(25 * 1024 * 1024)))
)
DEFAULT_MAX_COMPRESSION_RATIO = float(os.getenv("MAX_DOCX_COMPRESSION_RATIO", "100.0"))
DEFAULT_EXTRACTION_TIMEOUT_SECONDS = float(os.getenv("UPLOAD_EXTRACTION_TIMEOUT", "10.0"))

_PDF_DANGEROUS_PATTERNS: Tuple[Tuple[re.Pattern[bytes], str], ...] = (
    (re.compile(rb"/(?:JavaScript|JS)\b"), "embedded JavaScript"),
    (re.compile(rb"/(?:OpenAction|AA)\b"), "automatic action scripts"),
    (re.compile(rb"/(?:EmbeddedFiles|EmbeddedFile|Launch)\b"), "embedded attachments or launch actions"),
)
_PDF_PAGE_OBJECT_RE = re.compile(rb"/Type\s*/Page\b(?!s)")


class UploadSecurityError(ValueError):
    """Raised when an uploaded PDF or DOCX fails security or resource-limit checks."""


def run_with_timeout(
    func: Callable[..., T],
    timeout_seconds: float = DEFAULT_EXTRACTION_TIMEOUT_SECONDS,
    *args: Any,
    **kwargs: Any,
) -> T:
    """Execute ``func`` in a worker thread and raise ``UploadSecurityError`` on timeout."""
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(func, *args, **kwargs)
    try:
        return future.result(timeout=timeout_seconds)
    except FuturesTimeoutError as exc:
        future.cancel()
        raise UploadSecurityError(
            "Resume parsing timed out because the file was too complex or slow to process. "
            "Please upload a simpler PDF or DOCX file."
        ) from exc
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def inspect_pdf_security(
    pdf_bytes: bytes,
    *,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> Dict[str, Any]:
    """
    Inspect raw PDF bytes for embedded JavaScript/attachments and excessive page counts
    before invoking full parsing.
    """
    if not pdf_bytes or not pdf_bytes.startswith(b"%PDF-"):
        raise UploadSecurityError(
            "The uploaded file is not a valid PDF document. Please upload a genuine PDF resume (.pdf)."
        )

    for pattern, reason in _PDF_DANGEROUS_PATTERNS:
        if pattern.search(pdf_bytes):
            raise UploadSecurityError(
                f"The uploaded PDF was rejected because it contains {reason}, which is not permitted. "
                "Please export a clean PDF without scripts or attachments and try again."
            )

    estimated_pages = len(_PDF_PAGE_OBJECT_RE.findall(pdf_bytes))
    if estimated_pages > max_pages:
        raise UploadSecurityError(
            f"The uploaded PDF has {estimated_pages} pages, exceeding the maximum allowed {max_pages} pages."
        )

    return {"estimated_pages": estimated_pages}


def inspect_docx_security(
    docx_bytes: bytes,
    *,
    max_entries: Optional[int] = None,
    max_expanded_bytes: Optional[int] = None,
    max_compression_ratio: Optional[float] = None,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> Dict[str, Any]:
    """
    Inspect a DOCX (ZIP) archive for decompression bombs, excessive entry counts,
    VBA macros, dangerous external relationships, and excessive page counts.
    """
    if not docx_bytes or not docx_bytes.startswith(b"PK"):
        raise UploadSecurityError(
            "The uploaded file is not a valid DOCX document. Please upload a valid .docx file."
        )

    from utils.docx_archive_guard import get_docx_archive_limits

    cfg_entries, cfg_bytes, cfg_ratio = get_docx_archive_limits()
    eff_max_entries = cfg_entries if max_entries is None else int(max_entries)
    eff_max_bytes = cfg_bytes if max_expanded_bytes is None else int(max_expanded_bytes)
    eff_max_ratio = cfg_ratio if max_compression_ratio is None else float(max_compression_ratio)

    try:
        zf = zipfile.ZipFile(io.BytesIO(docx_bytes))
    except zipfile.BadZipFile as exc:
        raise UploadSecurityError("The uploaded DOCX file is corrupted or malformed.") from exc

    with zf:
        infos = zf.infolist()
        entry_count = len(infos)
        if entry_count > eff_max_entries:
            raise UploadSecurityError(
                f"The uploaded DOCX file contains too many internal archive entries ({entry_count} > {eff_max_entries}) "
                "and was rejected."
            )

        total_declared_size = sum(max(0, info.file_size) for info in infos)
        compressed_size = max(1, len(docx_bytes))
        overall_ratio = total_declared_size / compressed_size
        max_entry_ratio = max(
            (info.file_size / max(1, info.compress_size) for info in infos if info.file_size > 2048),
            default=0.0,
        )
        ratio = max(overall_ratio, max_entry_ratio)

        if total_declared_size > eff_max_bytes or ratio > eff_max_ratio:
            raise UploadSecurityError(
                "The uploaded DOCX file exceeds safe expansion limits (possible decompression bomb) and was rejected."
            )

        for info in infos:
            low_name = info.filename.lower()
            if "vbaproject.bin" in low_name or "vbadata.xml" in low_name or low_name.endswith(".bin"):
                raise UploadSecurityError(
                    "The uploaded DOCX file contains embedded macros, which are not permitted for security reasons."
                )

            if low_name.endswith(".rels"):
                rels_bytes = _read_zip_entry_bounded(zf, info, eff_max_bytes)
                _validate_docx_relationships(rels_bytes)

            if low_name == "docprops/app.xml":
                app_bytes = _read_zip_entry_bounded(zf, info, eff_max_bytes)
                try:
                    root = ET.fromstring(app_bytes)
                    for elem in root.iter():
                        if elem.tag.split("}")[-1] == "Pages" and elem.text:
                            pages = int(elem.text.strip())
                            if pages > max_pages:
                                raise UploadSecurityError(
                                    f"The uploaded DOCX has {pages} pages, exceeding the maximum allowed {max_pages} pages."
                                )
                            break
                except UploadSecurityError:
                    raise
                except Exception:
                    pass

        return {
            "entry_count": entry_count,
            "total_declared_size": total_declared_size,
            "compression_ratio": round(ratio, 2),
        }


def _read_zip_entry_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    max_bytes: int,
) -> bytes:
    """Read a ZIP member up to ``max_bytes`` to guard against spoofed headers."""
    with zf.open(info, "r") as handle:
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise UploadSecurityError(
            "The uploaded DOCX archive expanded beyond safe memory limits and was rejected."
        )
    return data


def _validate_docx_relationships(rels_bytes: bytes) -> None:
    """
    Reject non-hyperlink external relationships (e.g. external templates, OLE objects,
    remote frames/images, or file:// / UNC paths) while allowing normal web hyperlinks.
    """
    try:
        root = ET.fromstring(rels_bytes)
    except ET.ParseError:
        raise UploadSecurityError("The uploaded DOCX contains malformed relationship metadata.")

    for rel in root:
        if not rel.tag.endswith("Relationship"):
            continue
        target_mode = (rel.attrib.get("TargetMode") or "").strip().lower()
        rel_type = (rel.attrib.get("Type") or "").strip().lower()
        target = (rel.attrib.get("Target") or "").strip().lower()

        if target.startswith(("file://", "\\\\", "smb://")):
            raise UploadSecurityError(
                "The uploaded DOCX contains unsafe local/network external links and was rejected."
            )

        if target_mode == "external" and not rel_type.endswith("/hyperlink"):
            raise UploadSecurityError(
                "The uploaded DOCX contains external linked resources or templates, which are not permitted."
            )


def extract_docx_text_safe(
    docx_bytes: bytes,
    *,
    max_expanded_bytes: int = DEFAULT_MAX_EXPANDED_BYTES,
    max_compression_ratio: float = DEFAULT_MAX_COMPRESSION_RATIO,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_chars: int = DEFAULT_MAX_EXTRACTED_CHARS,
) -> str:
    """Safely inspect and extract text from DOCX bytes without external dependencies."""
    inspect_docx_security(
        docx_bytes,
        max_expanded_bytes=max_expanded_bytes,
        max_compression_ratio=max_compression_ratio,
        max_pages=max_pages,
    )
    from utils.docx_structure_extractor import extract_docx_structured_lines

    try:
        lines = extract_docx_structured_lines(docx_bytes, max_part_bytes=max_expanded_bytes)
    except ValueError as err:
        raise UploadSecurityError(str(err)) from err

    extracted = "\n".join(lines or []).strip()
    if len(extracted) > max_chars:
        raise UploadSecurityError(
            f"Extracted text exceeds the maximum allowed {max_chars:,} characters."
        )
    return extracted


def process_in_temp_dir(
    file_bytes: bytes,
    filename: str,
    processor: Callable[[Path], T],
) -> T:
    """
    Write ``file_bytes`` into an isolated temporary directory using a generated
    identifier verified to stay inside the temp directory, run ``processor(path)``,
    and always delete the temporary directory afterwards.
    """
    from utils.safe_temp_upload import resolve_safe_upload_path

    temp_dir = tempfile.mkdtemp(prefix="resume_sandbox_")
    try:
        resolved_str = resolve_safe_upload_path(
            temp_dir,
            filename or "upload.bin",
            allowed_extensions={".pdf", ".docx", ".txt", ".bin"},
        )
        target_path = Path(resolved_str)
        target_path.write_bytes(file_bytes)
        return processor(target_path)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
