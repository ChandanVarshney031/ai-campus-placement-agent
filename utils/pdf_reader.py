"""
Document reader utilities for PDF and DOCX resume parsing and validation.

Supports extracting clean, structured textual representations from uploaded .pdf
and .docx documents, checking page/paragraph constraints, handling corrupt or
encrypted files gracefully, and validating word/character thresholds.
"""

import io
import logging
import os
import re
import time
from typing import List, Optional, Tuple, Union, Dict, Any
from xml.etree import ElementTree as ET

# Heavy document libraries are imported lazily inside the functions that parse files (#2319).
# Module-level names remain available as patch targets for unit tests.
PdfReader = None
docx = None


def _get_pdf_reader_class():
    if PdfReader is not None:
        return PdfReader
    try:
        from PyPDF2 import PdfReader as _PdfReader

        return _PdfReader
    except ImportError:
        return None


def _get_pdf_read_error_type():
    try:
        from PyPDF2.errors import PdfReadError as _PdfReadError

        return _PdfReadError
    except Exception:
        return ()


def _get_pypdf2_encryption_error_types():
    dep_err = ()
    dec_err = ()
    try:
        from PyPDF2.errors import DependencyError as _DepErr

        dep_err = _DepErr
    except Exception:
        pass
    try:
        from PyPDF2.errors import FileNotDecryptedError as _DecErr

        dec_err = _DecErr
    except Exception:
        pass
    return dep_err, dec_err


def _get_docx_module_and_error():
    mod = docx
    if mod is None:
        try:
            import docx as _docx

            mod = _docx
        except ImportError:
            return None, Exception
    try:
        from docx.opc.exceptions import PackageNotFoundError as _PkgNotFoundError
    except Exception:
        _PkgNotFoundError = Exception
    return mod, _PkgNotFoundError

import config
from utils.malware_scanner import (
    MalwareDetectedError,
    MalwareScanError,
    scan_upload_before_parsing,
)
from utils.format_checker import (
    check_pdf_format_compatibility,
    check_resume_format_compatibility,
    get_or_compute_format_compatibility,
)
from utils.text_cleaner import (
    normalize_resume_text,
    get_last_raw_resume_text,
    get_raw_resume_text,
    clear_raw_text_cache,
)
from utils.resume_section_parser import (
    ResumeParseValidationError,
    validate_pasted_resume_text,
)

logger = logging.getLogger(__name__)

# Constants for document processing limits
MAX_PDF_PAGES = 10
MAX_DOCX_PARAGRAPHS = 1000
MAX_RESUME_TEXT_CHARS = 25000
MIN_RESUME_TEXT_CHARS = 50
MIN_RESUME_WORD_COUNT = 10
MIN_PDF_EXTRACTED_CHARS = 100
ALLOWED_RESUME_EXTENSIONS = {".pdf", ".docx"}

# File size and signature constants (Issue #153)
MAX_UPLOAD_SIZE_MB = getattr(config, "MAX_UPLOAD_SIZE_MB", 5)
MAX_RESUME_FILE_SIZE_BYTES = getattr(
    config, "MAX_RESUME_FILE_SIZE_BYTES", MAX_UPLOAD_SIZE_MB * 1024 * 1024
)
PDF_MAGIC_BYTES = b"%PDF-"
DOCX_MAGIC_BYTES = b"PK\x03\x04"

UNLOCKED_PDF_MESSAGE = (
    "This PDF is password-protected. Please upload an unlocked copy of your resume "
    "or save/export the PDF without password protection, then try again."
)

IMAGE_ONLY_PDF_MESSAGE = (
    "This PDF looks like an image; please export a text-based PDF or paste the text."
)


def _is_pdf_encryption_error(exc: Exception, raw_bytes: Optional[bytes] = None) -> bool:
    """Return True if an exception indicates an encrypted or password-protected PDF."""
    dep_err, dec_err = _get_pypdf2_encryption_error_types()
    if dec_err and isinstance(exc, dec_err):
        return True
    if dep_err and isinstance(exc, dep_err):
        msg_lower = str(exc).lower()
        if any(term in msg_lower for term in ("pycryptodome", "aes", "crypt", "decrypt", "encrypt")):
            return True
    msg_lower = str(exc).lower()
    if any(term in msg_lower for term in ("decrypt", "password", "encrypted", "pycryptodome")):
        return True
    if raw_bytes and b"/Encrypt" in raw_bytes:
        return True
    return False


class ResumeExtractionError(Exception):
    """Raised when an uploaded resume file cannot be validated or parsed."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def extract_text_from_pdf_bytes(file_bytes: bytes) -> str:
    if not file_bytes.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(PDF_MAGIC_BYTES):
        raise ResumeExtractionError(
            "The uploaded file is not a valid PDF document (missing %PDF- header). Please upload a genuine PDF resume (.pdf)."
        )
    try:
        scan_upload_before_parsing(file_bytes=file_bytes, filename="uploaded.pdf")
    except MalwareDetectedError as exc:
        raise ResumeExtractionError(str(exc), status_code=400) from exc
    except MalwareScanError as exc:
        raise ResumeExtractionError(str(exc), status_code=503) from exc

    pdf_reader_cls = _get_pdf_reader_class()
    pdf_read_error = _get_pdf_read_error_type()
    try:
        reader = pdf_reader_cls(io.BytesIO(file_bytes))
        if getattr(reader, "is_encrypted", False):
            raise ResumeExtractionError(UNLOCKED_PDF_MESSAGE, status_code=400)
        pages = list(reader.pages)
    except ResumeExtractionError:
        raise
    except Exception as exc:
        if _is_pdf_encryption_error(exc, file_bytes):
            raise ResumeExtractionError(UNLOCKED_PDF_MESSAGE, status_code=400) from exc
        if pdf_read_error and isinstance(exc, pdf_read_error):
            raise ResumeExtractionError(
                "The uploaded PDF is corrupted or unreadable. Please check the file and try again."
            ) from exc
        raise ResumeExtractionError(
            "The uploaded PDF is corrupted or unreadable. Please check the file and try again."
        ) from exc

    pages_text = []
    for page in pages:
        try:
            page_txt = page.extract_text() or ""
        except Exception as exc:
            if _is_pdf_encryption_error(exc, file_bytes):
                raise ResumeExtractionError(UNLOCKED_PDF_MESSAGE, status_code=400) from exc
            page_txt = ""
        if page_txt.strip():
            pages_text.append(page_txt)

    raw_extracted = "\n".join(pages_text).strip()
    extracted = normalize_resume_text(
        raw_extracted,
        pages_text=pages_text if len(pages_text) > 1 else None,
        store_raw=False,
    )
    min_chars = int(getattr(config, "MIN_PDF_TEXT_CHARS", 100))
    if len(extracted) < min_chars:
        raise ResumeExtractionError(
            f"{IMAGE_ONLY_PDF_MESSAGE} "
            "(The uploaded PDF appears to be scanned or image-based with no readable text. "
            "Scanned images are not supported. Please upload a text-based PDF resume or paste your resume text directly.)"
        )
    return extracted


def extract_text_from_docx_bytes(file_bytes: bytes) -> str:
    from utils.upload_security_sandbox import (
        DEFAULT_EXTRACTION_TIMEOUT_SECONDS,
        DEFAULT_MAX_EXTRACTED_CHARS,
        UploadSecurityError,
        extract_docx_text_safe,
        run_with_timeout,
    )

    try:
        scan_upload_before_parsing(file_bytes=file_bytes, filename="uploaded.docx")
    except MalwareDetectedError as exc:
        raise ResumeExtractionError(str(exc), status_code=400) from exc
    except MalwareScanError as exc:
        raise ResumeExtractionError(str(exc), status_code=503) from exc

    try:
        extracted = run_with_timeout(
            extract_docx_text_safe,
            DEFAULT_EXTRACTION_TIMEOUT_SECONDS,
            file_bytes,
            max_chars=DEFAULT_MAX_EXTRACTED_CHARS,
        )
    except UploadSecurityError as sec_err:
        raise ResumeExtractionError(str(sec_err), status_code=400) from sec_err
    except ET.ParseError as exc:
        raise ResumeExtractionError("The uploaded DOCX file is corrupted or malformed.") from exc

    if len(extracted) > DEFAULT_MAX_EXTRACTED_CHARS:
        raise ResumeExtractionError(
            f"Extracted resume text exceeds the maximum allowed {DEFAULT_MAX_EXTRACTED_CHARS:,} characters."
        )

    min_chars = int(getattr(config, "MIN_PDF_TEXT_CHARS", 100))
    if len(extracted) < min_chars:
        raise ResumeExtractionError(
            "Could not extract sufficient text from DOCX document: No extractable text found. "
            "Please upload a text-based resume or paste your resume text directly."
        )
    return extracted


def extract_resume_input(
    uploaded_file=None,
    pasted_text: Optional[str] = None,
) -> str:
    """
    Resolves candidate resume text from either:
      1. An uploaded `.pdf` or `.docx` file, OR
      2. Pasted plain text (validated against MIN/MAX_PASTED_RESUME_CHARS).
    """
    if uploaded_file is not None and getattr(uploaded_file, "filename", ""):
        filename = uploaded_file.filename.strip().lower()
        file_bytes = uploaded_file.read()
        if not file_bytes:
            raise ResumeExtractionError("The uploaded file is empty. Please upload a valid resume.")

        max_bytes = int(getattr(config, "MAX_UPLOAD_SIZE_MB", 5)) * 1024 * 1024
        if len(file_bytes) > max_bytes:
            raise ResumeExtractionError(
                f"The uploaded file exceeds the maximum allowed size of {getattr(config, 'MAX_UPLOAD_SIZE_MB', 5)} MB."
            )

        if filename.endswith(".pdf"):
            return extract_text_from_pdf_bytes(file_bytes)
        if filename.endswith(".docx"):
            return extract_text_from_docx_bytes(file_bytes)
        raise ResumeExtractionError(
            "Unsupported file format. Only PDF (.pdf) and Word (.docx) resumes are supported."
        )

    if pasted_text is not None and pasted_text.strip():
        try:
            return validate_pasted_resume_text(pasted_text)
        except ResumeParseValidationError as exc:
            raise ResumeExtractionError(exc.message, status_code=exc.status_code) from exc

    raise ResumeExtractionError(
        "Please upload a supported resume file (.pdf or .docx) or paste your resume text."
    )
def validate_pdf_content(file_input: Union[str, bytes, io.BytesIO, Any]) -> Tuple[bool, str]:
    """
    Verifies that the provided input is genuine PDF content by inspecting the '%PDF-' header signature.
    Returns (is_valid, error_message).
    """
    header = b""
    try:
        if isinstance(file_input, (str, os.PathLike)):
            if not os.path.exists(file_input):
                return False, f"Resume file was not found at path: {file_input}"
            with open(file_input, "rb") as f:
                header = f.read(64)
        elif isinstance(file_input, (bytes, bytearray)):
            header = bytes(file_input[:64])
        elif hasattr(file_input, "read") and hasattr(file_input, "seek"):
            pos = file_input.tell() if hasattr(file_input, "tell") else 0
            file_input.seek(0)
            header = file_input.read(64)
            file_input.seek(pos)
        else:
            return False, "Unsupported file input type for PDF content verification."

        if header.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(PDF_MAGIC_BYTES):
            return True, ""
        return (
            False,
            "The uploaded file is not a valid PDF document (missing %PDF- header). Please upload a genuine PDF resume (.pdf).",
        )
    except Exception as exc:
        logger.error(f"Error checking PDF magic bytes: {exc}")
        return False, f"Failed to verify PDF document signature: {str(exc)}"


def validate_docx_content(file_input: Union[str, bytes, io.BytesIO, Any]) -> Tuple[bool, str]:
    """
    Verifies that the provided input is a genuine Word (.docx) document (ZIP archive format).
    Returns (is_valid, error_message).
    """
    header = b""
    try:
        if isinstance(file_input, (str, os.PathLike)):
            if not os.path.exists(file_input):
                return False, f"Resume file was not found at path: {file_input}"
            with open(file_input, "rb") as f:
                header = f.read(4)
        elif isinstance(file_input, (bytes, bytearray)):
            header = bytes(file_input[:4])
        elif hasattr(file_input, "read") and hasattr(file_input, "seek"):
            pos = file_input.tell()
            header = file_input.read(4)
            file_input.seek(pos)
        else:
            return False, "Unsupported file input type for DOCX verification."

        if not header.startswith(DOCX_MAGIC_BYTES):
            return False, "The uploaded file is not a valid Word document (.docx). Please upload a genuine .docx resume."

        from utils.docx_archive_guard import validate_docx_archive

        guard_res = validate_docx_archive(file_input)
        if not guard_res.get("safe"):
            return False, str(
                guard_res.get("message")
                or "The uploaded DOCX file exceeds archive safety limits and was rejected."
            )
        return True, ""
    except Exception as exc:
        logger.error(f"Error checking DOCX magic bytes: {exc}")
        return False, f"Failed to verify DOCX document signature: {str(exc)}"


def validate_file_size(
    file_input: Union[str, bytes, io.BytesIO, Any],
    max_bytes: Optional[int] = None
) -> Tuple[bool, str]:
    """
    Validates whether the resume file size is non-empty and does not exceed the allowed maximum limit.
    Returns (is_valid, error_message).
    """
    effective_max_bytes = max_bytes if max_bytes is not None else getattr(
        config, "MAX_RESUME_FILE_SIZE_BYTES", getattr(config, "MAX_UPLOAD_SIZE_MB", 5) * 1024 * 1024
    )
    max_mb = getattr(config, "MAX_UPLOAD_SIZE_MB", effective_max_bytes // (1024 * 1024))

    size = 0
    try:
        if isinstance(file_input, (str, os.PathLike)):
            if not os.path.exists(file_input):
                return False, f"Resume file was not found at path: {file_input}"
            size = os.path.getsize(file_input)
        elif isinstance(file_input, (bytes, bytearray)):
            size = len(file_input)
        elif hasattr(file_input, "seek") and hasattr(file_input, "tell"):
            pos = file_input.tell()
            file_input.seek(0, os.SEEK_END)
            size = file_input.tell()
            file_input.seek(pos)
        else:
            return False, "Unsupported file input type for size calculation."

        if size == 0:
            return False, "The uploaded file is empty. Please upload a valid resume."

        if size > effective_max_bytes:
            return False, f"The uploaded file exceeds the maximum allowed size of {max_mb} MB. Please upload a smaller file."

        return True, ""
    except Exception as exc:
        logger.error(f"Error checking resume file size: {exc}")
        return False, f"Failed to check resume file size: {str(exc)}"


def validate_resume_file(
    file_input: Union[str, bytes, io.BytesIO, Any],
    filename: str = "",
    max_bytes: Optional[int] = None
) -> Tuple[bool, str]:
    """
    Performs comprehensive pre-parsing validation on an uploaded resume:
    1. Validates file extension against ALLOWED_RESUME_EXTENSIONS (.pdf, .docx).
    2. Validates file size against configured maximum threshold.
    3. Verifies true file content type using magic bytes (e.g. %PDF- for PDF).

    Returns (is_valid, error_message).
    """
    name_to_check = filename or (
        file_input if isinstance(file_input, str) else getattr(file_input, "filename", "")
    )
    if name_to_check:
        ext = os.path.splitext(name_to_check)[1].lower()
        if ext not in ALLOWED_RESUME_EXTENSIONS:
            ext_display = f"'{ext}'" if ext else "none"
            return False, f"Unsupported file format (Invalid file format {ext_display}). Only PDF (.pdf) and Word (.docx) resumes are supported."
    else:
        ext = ""

    # Size validation
    is_valid_size, size_err = validate_file_size(file_input, max_bytes=max_bytes)
    if not is_valid_size:
        return False, size_err

    # Magic byte signature check
    if ext == ".pdf":
        is_valid_pdf, pdf_err = validate_pdf_content(file_input)
        if not is_valid_pdf:
            return False, pdf_err
    elif ext == ".docx":
        is_valid_docx, docx_err = validate_docx_content(file_input)
        if not is_valid_docx:
            return False, docx_err
    else:
        is_pdf, _ = validate_pdf_content(file_input)
        is_docx, _ = validate_docx_content(file_input)
        if not (is_pdf or is_docx):
            return False, "The uploaded file is not a valid PDF or Word document. Please upload a genuine resume."

    return True, ""


class ScannedPDFError(ValueError):
    """
    Raised when an uploaded PDF has no extractable text or is image-only/scanned.
    Inherits from ValueError for seamless backward compatibility.
    """
    def __init__(
        self,
        message: Optional[str] = None,
        extracted_length: int = 0,
        min_required: int = 100,
    ):
        if message:
            user_message = message
        elif extracted_length == 0:
            user_message = (
                f"{IMAGE_ONLY_PDF_MESSAGE} "
                "(The uploaded PDF appears to be scanned or image-based with no readable text. "
                "Scanned images are not supported. "
                "PyPDF2 could not extract text from this document. "
                "Please upload a text-based PDF resume or paste your resume text directly.)"
            )
        else:
            user_message = (
                f"{IMAGE_ONLY_PDF_MESSAGE} "
                f"(The uploaded PDF appears to be scanned or image-based: found only {extracted_length} "
                f"readable characters, minimum {min_required} required. "
                "Scanned images are not supported. "
                "Please upload a text-based PDF resume or paste your resume text directly.)"
            )
        super().__init__(user_message)
        self.message = user_message
        self.extracted_length = extracted_length
        self.min_required = min_required


# Alias for unified scanned resume handling across document types
ScannedResumeError = ScannedPDFError


class PasswordProtectedPDFError(ValueError):
    """Raised when a PDF requires a password before its text can be read."""

    def __init__(self) -> None:
        super().__init__(UNLOCKED_PDF_MESSAGE)



def validate_resume_text(text: str) -> Tuple[bool, str]:
    """
    Validates whether resume text satisfies length, word count, and content criteria.
    Returns (is_valid, error_message).
    """
    if not text or not text.strip():
        return False, "Resume content cannot be empty. Please provide your resume details."

    cleaned = text.strip()
    if len(cleaned) < MIN_RESUME_TEXT_CHARS:
        return False, f"Resume content is too short (minimum {MIN_RESUME_TEXT_CHARS} characters required for analysis)."

    words = [w for w in cleaned.split() if w.strip()]
    if len(words) < MIN_RESUME_WORD_COUNT:
        return False, f"Resume content must contain at least {MIN_RESUME_WORD_COUNT} words (education, skills, or experience)."

    return True, ""


_SAFE_ANNOTATION_SCHEMES = ("http://", "https://", "mailto:", "tel:")


def extract_pdf_uri_annotations(
    pdf_source: Union[str, bytes, bytearray, io.BytesIO]
) -> List[Dict[str, Any]]:
    """
    Fault-tolerant wrapper returning PDF `/Link` URI annotations paired with
    their visible display text (`[{"uri": ..., "display_text": ..., "page": ...}]`).
    Never raises on annotation parsing failures.
    """
    try:
        from utils.pdf_link_inspector import extract_pdf_uri_annotations as _extract_annots

        return _extract_annots(pdf_source)
    except Exception as exc:
        logger.warning(f"Non-blocking PDF URI annotation extraction failure: {exc}")
        return []


def format_uri_annotations_for_text(
    annotations: List[Dict[str, Any]],
    existing_text: str = "",
) -> str:
    """
    Formats extracted PDF URI annotations (paired with display text) into clean
    plain-text lines for downstream profile/link checks, skipping duplicates and
    already-visible URLs.
    """
    if not annotations:
        return ""
    lowered_existing = (existing_text or "").lower()
    seen_uris = set()
    lines: List[str] = []

    for item in annotations:
        if not isinstance(item, dict):
            continue
        uri = str(item.get("uri") or "").strip()
        if not uri:
            continue
        low_uri = uri.lower()
        if not low_uri.startswith(_SAFE_ANNOTATION_SCHEMES):
            continue
        bare_uri = re.sub(r"^https?://(?:www\.)?", "", low_uri).rstrip("/")
        if low_uri in seen_uris:
            continue
        seen_uris.add(low_uri)
        if low_uri in lowered_existing or (bare_uri and bare_uri in lowered_existing):
            continue
        display_text = str(item.get("display_text") or "").strip()
        if display_text and low_uri not in display_text.lower():
            lines.append(f"{display_text}: {uri}")
        else:
            lines.append(uri)

    return "\n".join(lines)


def merge_uri_annotations_into_text(
    cleaned_text: str,
    annotations: List[Dict[str, Any]],
) -> str:
    """
    Integrates hidden PDF URI annotations alongside their visible display text
    in ``cleaned_text`` so header, contact, and profile link checks detect them
    without duplicating visible URLs or disturbing candidate name extraction.
    """
    if not annotations or not cleaned_text:
        return cleaned_text

    result = cleaned_text
    seen_uris = set()
    unmatched_lines: List[str] = []

    for item in annotations:
        if not isinstance(item, dict):
            continue
        uri = str(item.get("uri") or "").strip()
        if not uri:
            continue
        low_uri = uri.lower()
        if not low_uri.startswith(_SAFE_ANNOTATION_SCHEMES) or low_uri in seen_uris:
            continue
        seen_uris.add(low_uri)

        bare_uri = re.sub(r"^https?://(?:www\.)?", "", low_uri).rstrip("/")
        lowered_result = result.lower()
        if low_uri in lowered_result or (bare_uri and bare_uri in lowered_result):
            continue

        display_text = str(item.get("display_text") or "").strip()
        replaced = False
        if display_text and len(display_text) >= 2 and low_uri not in display_text.lower():
            pattern = re.compile(
                rf"(?<![/@.\w]){re.escape(display_text)}(?![.\w/])",
                re.IGNORECASE,
            )
            new_result, n_subs = pattern.subn(f"{display_text} ({uri})", result, count=1)
            if n_subs > 0:
                result = new_result
                replaced = True

        if not replaced:
            unmatched_lines.append(f"{display_text}: {uri}" if display_text else uri)

    if unmatched_lines:
        # Insert after first line (candidate header) or before first section boundary
        lines = result.splitlines()
        insert_idx = min(2, len(lines))
        extra_block = "\n".join(unmatched_lines)
        lines.insert(insert_idx, extra_block)
        result = "\n".join(lines).strip()

    return result


def extract_pdf_text_and_annotations(
    pdf_source: Union[str, bytes, bytearray, io.BytesIO]
) -> Dict[str, Any]:
    """Extract PDF text alongside structured URI annotation records safely."""
    raw_bytes = None
    try:
        if isinstance(pdf_source, (bytes, bytearray)):
            raw_bytes = bytes(pdf_source)
        elif isinstance(pdf_source, io.BytesIO):
            pos = pdf_source.tell()
            pdf_source.seek(0)
            raw_bytes = pdf_source.read()
            pdf_source.seek(pos)
        elif isinstance(pdf_source, str) and os.path.exists(pdf_source):
            with open(pdf_source, "rb") as fh:
                raw_bytes = fh.read()
    except Exception:
        raw_bytes = None

    text = extract_text_from_pdf(raw_bytes if raw_bytes is not None else pdf_source)
    annotations = extract_pdf_uri_annotations(raw_bytes if raw_bytes is not None else pdf_source)
    return {"text": text, "uri_annotations": annotations}


def extract_text_from_pdf(pdf_source: Union[str, bytes, bytearray, io.BytesIO]) -> str:
    """
    Extracts and returns text content from a PDF file path or in-memory bytes/BytesIO.
    Enforces file size limits, verifies genuine PDF content signature, enforces maximum page limits,
    verifies encryption status, and validates extracted text.
    """
    is_path = isinstance(pdf_source, str)
    if is_path and not os.path.exists(pdf_source):
        logger.error(f"File not found: {pdf_source}")
        raise FileNotFoundError(f"Resume file was not found at path: {pdf_source}")

    if isinstance(pdf_source, (bytes, bytearray)):
        pdf_stream: Union[str, io.BytesIO] = io.BytesIO(bytes(pdf_source))
        source_label = "<memory_pdf>"
    elif isinstance(pdf_source, io.BytesIO):
        pdf_source.seek(0)
        pdf_stream = pdf_source
        source_label = "<memory_pdf>"
    else:
        pdf_stream = pdf_source
        source_label = str(pdf_source)

    # Enforce file size limit before parsing
    is_valid_size, size_err = validate_file_size(pdf_stream)
    if not is_valid_size:
        logger.warning(f"PDF size validation failed for {source_label}: {size_err}")
        raise ValueError(size_err)

    # Enforce genuine PDF content signature (magic bytes) before parsing
    is_valid_type, type_err = validate_pdf_content(pdf_stream)
    if not is_valid_type:
        logger.warning(f"PDF content validation failed for {source_label}: {type_err}")
        raise ValueError(type_err)

    # Scan uploaded PDF with ClamAV before handing bytes to PyPDF2 (#1812)
    raw_pdf_bytes: Optional[bytes] = None
    if is_path:
        scan_upload_before_parsing(file_path=pdf_source, filename=pdf_source)
        try:
            with open(pdf_source, "rb") as fh:
                raw_pdf_bytes = fh.read()
        except Exception:
            raw_pdf_bytes = None
    else:
        pos = pdf_stream.tell()
        pdf_stream.seek(0)
        raw_pdf_bytes = pdf_stream.read()
        scan_upload_before_parsing(file_bytes=raw_pdf_bytes, filename="uploaded.pdf")
        pdf_stream.seek(pos)

    text_content = ""
    min_chars = getattr(config, "MIN_PDF_TEXT_CHARS", getattr(config, "MIN_PDF_EXTRACTED_CHARS", MIN_PDF_EXTRACTED_CHARS))
    pdf_reader_cls = _get_pdf_reader_class()
    pdf_read_error = _get_pdf_read_error_type()
    try:
        logger.info(f"Initiating text extraction from PDF: {source_label}")
        if pdf_reader_cls is not None:
            if isinstance(pdf_stream, io.BytesIO):
                pdf_stream.seek(0)
            reader = pdf_reader_cls(pdf_stream)

            if getattr(reader, "is_encrypted", False):
                raise PasswordProtectedPDFError()

            num_pages = len(reader.pages)
            if num_pages == 0:
                raise ScannedPDFError(
                    message=(
                        "The PDF file contains no readable pages. "
                        "Scanned images and empty documents are not supported. "
                        "Please upload a text-based PDF resume or paste your resume text directly."
                    ),
                    extracted_length=0,
                    min_required=min_chars
                )

            if num_pages > MAX_PDF_PAGES:
                raise ValueError(
                    f"The uploaded PDF contains {num_pages} pages, exceeding the {MAX_PDF_PAGES}-page limit for resumes. "
                    "Please upload a standard concise campus placement resume."
                )

            pages_text: List[str] = []
            for page_idx, page in enumerate(reader.pages):
                page_text = page.extract_text()
                if page_text:
                    pages_text.append(page_text)
                    text_content += page_text + "\n"
        elif raw_pdf_bytes is not None:
            if _is_pdf_encryption_error(ValueError("check"), raw_pdf_bytes[:65536]):
                raise PasswordProtectedPDFError()
            from utils.pdf_link_inspector import _decode_pdf_bytes_fallback

            _, fallback_text = _decode_pdf_bytes_fallback(raw_pdf_bytes)
            pages_text = [fallback_text] if fallback_text else []
            text_content = fallback_text
        else:
            raise ValueError("PDF reader is unavailable.")

        # Apply artifact normalization (ligatures, hyphenated wraps, bullets, headers) (#645)
        cleaned_text = normalize_resume_text(
            text_content,
            pages_text=pages_text if len(pages_text) > 1 else None,
            store_raw=True,
            text_id=source_label,
        )

        # Detect empty or scanned/image-only PDFs (< min_chars characters)
        if len(cleaned_text) < min_chars:
            logger.warning(
                f"Extracted PDF text density is low ({len(cleaned_text)} characters extracted, "
                f"minimum {min_chars} required). PDF appears to be scanned or image-based."
            )

            # Check if local OCR fallback is explicitly enabled in configuration
            if getattr(config, "ENABLE_OCR_FALLBACK", False) and is_path:
                logger.info("Attempting local OCR fallback as ENABLE_OCR_FALLBACK is enabled...")
                try:
                    ocr_candidate = extract_text_with_ocr_fallback(pdf_source)
                    normalized_ocr = normalize_resume_text(ocr_candidate, store_raw=False)
                    if len(normalized_ocr) >= min_chars:
                        cleaned_text = normalized_ocr
                        logger.info(f"Local OCR fallback succeeded ({len(cleaned_text)} characters extracted).")
                    else:
                        logger.warning("Local OCR fallback yielded insufficient text.")
                except Exception as ocr_err:
                    logger.warning(f"Local OCR fallback encountered error: {ocr_err}")

        # If still below threshold after optional OCR fallback, halt analysis with ScannedPDFError
        if len(cleaned_text) < min_chars:
            logger.warning(
                f"Halting analysis: PDF '{source_label}' appears to be scanned or image-based "
                f"({len(cleaned_text)} chars extracted, minimum {min_chars} required)."
            )
            raise ScannedPDFError(extracted_length=len(cleaned_text), min_required=min_chars)

        is_valid, validation_msg = validate_resume_text(cleaned_text)
        if not is_valid:
            logger.warning(f"Extracted PDF text validation failed: {validation_msg}")
            raise ValueError(
                f"Could not extract sufficient text from PDF: {validation_msg} "
                "Please upload a readable text-based PDF resume or paste your resume text directly."
            )

        # Extract hidden PDF URI annotations with display text (#2950).
        # Annotation failures must never block text extraction or analysis.
        try:
            annot_source = raw_pdf_bytes if raw_pdf_bytes is not None else pdf_source
            extracted_annotations = extract_pdf_uri_annotations(annot_source)
            if extracted_annotations:
                cleaned_text = merge_uri_annotations_into_text(
                    cleaned_text,
                    extracted_annotations,
                )
        except Exception as annot_err:
            logger.warning(f"Non-blocking URI annotation extraction failure for {source_label}: {annot_err}")

        # Enforce maximum character boundary to avoid excessive token consumption
        if len(cleaned_text) > MAX_RESUME_TEXT_CHARS:
            logger.warning(
                f"PDF text length ({len(cleaned_text)} chars) exceeded limit. Truncating to {MAX_RESUME_TEXT_CHARS} chars."
            )
            cleaned_text = cleaned_text[:MAX_RESUME_TEXT_CHARS]

        logger.info(f"PDF text extraction completed successfully ({len(cleaned_text)} characters).")
        return cleaned_text

    except FileNotFoundError:
        logger.error(f"File not found: {source_label}")
        raise FileNotFoundError(f"Resume file was not found at path: {source_label}")
    except PasswordProtectedPDFError:
        logger.warning("Rejected password-protected PDF upload.")
        raise
    except (ScannedPDFError, ValueError) as ve:
        logger.error("Validation error reading PDF: %s", str(ve))
        raise ve
    except pdf_read_error as pre:
        if _is_pdf_encryption_error(pre):
            logger.warning("Rejected password-protected PDF after parser decryption failure.")
            raise PasswordProtectedPDFError() from pre
        logger.error(f"PyPDF2 ReadError encountered: {str(pre)}")
        raise ValueError("The uploaded PDF is corrupted or unreadable. Please check the file and try again.")
    except Exception as e:
        raw_bytes = None
        try:
            with open(pdf_path, "rb") as fh:
                raw_bytes = fh.read(65536)
        except Exception:
            raw_bytes = None
        if _is_pdf_encryption_error(e, raw_bytes):
            logger.warning("Rejected password-protected PDF upload after parser exception.")
            raise PasswordProtectedPDFError() from e
        logger.error(f"Unexpected error reading PDF: {str(e)}")
        raise ValueError("Unable to read PDF file. Please upload a valid, unlocked PDF resume.")


def extract_text_with_ocr_fallback(pdf_path: str) -> str:
    """
    Optional optical character recognition (OCR) fallback using pytesseract.
    Only triggered when ENABLE_OCR_FALLBACK is enabled in config.
    Enforces file size, page count, and time limits.
    Does not trigger any LLM/AI API calls.
    """
    if not getattr(config, "ENABLE_OCR_FALLBACK", False):
        logger.info("OCR fallback is disabled (ENABLE_OCR_FALLBACK=False).")
        return ""

    import time

    max_file_bytes = int(getattr(config, "OCR_MAX_FILE_BYTES", 5 * 1024 * 1024))
    max_pages = int(getattr(config, "OCR_MAX_PAGES", 5))
    timeout_seconds = float(getattr(config, "OCR_TIMEOUT_SECONDS", 20.0))

    if os.path.exists(pdf_path):
        file_size = os.path.getsize(pdf_path)
        if file_size > max_file_bytes:
            raise ValueError(
                f"File size ({file_size} bytes) exceeds OCR limit ({max_file_bytes} bytes)."
            )

    logger.info(f"Triggering local OCR fallback for PDF: {pdf_path}")
    start_time = time.monotonic()
    try:
        import pytesseract
        from pdf2image import convert_from_path

        logger.info(f"Attempting pytesseract OCR extraction for {pdf_path}")
        images = convert_from_path(pdf_path, first_page=1, last_page=max_pages + 1)
        if len(images) > max_pages:
            raise ValueError(
                f"PDF has more than {max_pages} pages, exceeding the OCR page limit."
            )

        tesseract_lines = []
        for img in images:
            if (time.monotonic() - start_time) > timeout_seconds:
                raise TimeoutError(
                    f"OCR processing exceeded the {timeout_seconds:g}s time limit."
                )
            page_str = pytesseract.image_to_string(img)
            if page_str.strip():
                tesseract_lines.append(page_str.strip())

        combined_tess = "\n".join(tesseract_lines).strip()
        if combined_tess:
            logger.info(f"pytesseract OCR extraction succeeded ({len(combined_tess)} chars).")
            return combined_tess
    except ImportError:
        logger.warning("pytesseract or pdf2image is not installed. Skipping local OCR fallback.")
    except (ValueError, TimeoutError):
        raise
    except Exception as tess_err:
        logger.warning(f"pytesseract OCR attempt failed: {tess_err}")

    return ""


OCR_QUALITY_WARNING = (
    "This text was extracted using local OCR from a scanned document and may contain "
    "recognition errors. Please review and correct the text before relying on the results."
)


def extract_pdf_with_ocr_metadata(
    pdf_path: str,
    run_ocr: bool = False,
) -> Dict[str, Any]:
    """
    Extract text from a PDF, detecting low-text/scanned PDFs and optionally
    running local OCR when ENABLE_OCR_FALLBACK is enabled.

    Returns a dict with:
    - text: extracted text
    - is_scanned: bool (True if native PDF text < MIN_PDF_TEXT_CHARS)
    - ocr_enabled: bool (reflects config.ENABLE_OCR_FALLBACK)
    - is_ocr_based: bool
    - ocr_quality_warning: str (non-empty when is_ocr_based is True)
    """
    ocr_enabled = bool(getattr(config, "ENABLE_OCR_FALLBACK", False))
    min_chars = int(getattr(config, "MIN_PDF_TEXT_CHARS", 100))

    reader = _get_pdf_reader_class()(pdf_path)
    native_parts = []
    for page in reader.pages:
        txt = page.extract_text() or ""
        if txt.strip():
            native_parts.append(txt.strip())
    native_text = "\n".join(native_parts).strip()

    if len(native_text) >= min_chars:
        return {
            "text": native_text,
            "is_scanned": False,
            "ocr_enabled": ocr_enabled,
            "is_ocr_based": False,
            "ocr_quality_warning": "",
        }

    # Low extractable text -> scanned / image-only PDF
    if not run_ocr or not ocr_enabled:
        return {
            "text": native_text,
            "is_scanned": True,
            "ocr_enabled": ocr_enabled,
            "is_ocr_based": False,
            "ocr_quality_warning": "",
        }

    ocr_text = extract_text_with_ocr_fallback(pdf_path)
    return {
        "text": ocr_text,
        "is_scanned": True,
        "ocr_enabled": ocr_enabled,
        "is_ocr_based": bool(ocr_text.strip()),
        "ocr_quality_warning": OCR_QUALITY_WARNING if ocr_text.strip() else "",
    }


def extract_text_from_docx(docx_source: Union[str, io.BytesIO, bytes, bytearray]) -> str:
    """
    Extracts structured text content from a Microsoft Word (.docx) document.

    Iterates through body paragraphs, tables (rows and cells), and section headers/footers
    where applicable to assemble a complete textual resume profile.

    Parameters:
        docx_source: File path (str), binary stream (io.BytesIO), or raw bytes pointing to the .docx file.

    Returns:
        Cleaned, extracted text string from the DOCX document.

    Raises:
        ImportError: If python-docx library is not installed in the environment.
        FileNotFoundError: If the specified file path does not exist on disk.
        ValueError: If file is malformed, password-locked, empty, or fails validation checks.
        RuntimeError: For other unexpected document processing errors.
    """
    docx_mod, pkg_not_found_err = _get_docx_module_and_error()
    if docx_mod is None:
        logger.error("python-docx package is not available for DOCX parsing.")
        raise ImportError(
            "DOCX parsing support requires the 'python-docx' library. Please install python-docx."
        )

    if isinstance(docx_source, (bytes, bytearray)):
        docx_source = io.BytesIO(docx_source)

    logger.info(f"Initiating text extraction from DOCX source: {docx_source}")
    if isinstance(docx_source, str) and not os.path.exists(docx_source):
        logger.error(f"DOCX file not found: {docx_source}")
        raise FileNotFoundError(f"Resume file was not found at path: {docx_source}")

    # Pre-parse ZIP bomb & archive structure guard before opening with python-docx (#2071)
    from utils.docx_archive_guard import validate_docx_archive

    archive_guard = validate_docx_archive(docx_source)
    if not archive_guard.get("safe"):
        guard_msg = str(
            archive_guard.get("message")
            or "The uploaded DOCX file failed archive safety checks and was rejected."
        )
        logger.warning(
            "DOCX rejected by pre-parse archive guard (reason=%s): %s",
            archive_guard.get("reason"),
            guard_msg,
        )
        raise ValueError(guard_msg)

    # Scan uploaded DOCX with ClamAV before parsing (#1812)
    raw_docx = None
    if isinstance(docx_source, str):
        scan_upload_before_parsing(file_path=docx_source, filename=docx_source)
    elif hasattr(docx_source, "read") and hasattr(docx_source, "seek"):
        pos = docx_source.tell()
        raw_docx = docx_source.read()
        docx_source.seek(pos)
        scan_upload_before_parsing(file_bytes=raw_docx, filename="uploaded.docx")

    try:
        doc = docx_mod.Document(docx_source)
    except FileNotFoundError:
        logger.error(f"DOCX file not found: {docx_source}")
        raise FileNotFoundError(f"Resume file was not found at path: {docx_source}")
    except pkg_not_found_err as pnfe:
        logger.error(f"DOCX package corrupted or not a valid zip archive: {pnfe}")
        raise ValueError(
            "The uploaded file is not a valid or readable Word document (.docx). "
            "Please ensure it is not corrupt or saved in legacy binary .doc format."
        )
    except Exception as exc:
        logger.error(f"Unexpected error opening DOCX document: {exc}")
        raise ValueError(f"Unable to read Word document (.docx): {str(exc)}")

    extracted_lines: List[str] = []

    try:
        paragraph_count = len(doc.paragraphs)
        if paragraph_count > MAX_DOCX_PARAGRAPHS:
            logger.warning(
                f"DOCX contains {paragraph_count} paragraphs, which is unusually long for a resume."
            )

        from utils.docx_structure_extractor import extract_docx_structured_lines

        structured_source = raw_docx if raw_docx is not None else docx_source
        structured_lines = extract_docx_structured_lines(structured_source)
        if structured_lines is not None:
            extracted_lines = structured_lines
        else:
            seen_headers: List[str] = []
            seen_footers: List[str] = []
            for section in doc.sections:
                try:
                    for header_para in section.header.paragraphs:
                        h_text = header_para.text.strip()
                        if h_text and h_text not in seen_headers:
                            seen_headers.append(h_text)
                except Exception as hdr_err:
                    logger.debug(f"Could not read section header: {hdr_err}")

            extracted_lines.extend(seen_headers)
            for paragraph in doc.paragraphs:
                text = paragraph.text.strip()
                if text:
                    extracted_lines.append(text)

            seen_tc_ids = set()

            def _walk_table(tbl) -> None:
                for row in tbl.rows:
                    row_cells_text = []
                    nested_tables = []
                    for cell in row.cells:
                        tc_id = id(getattr(cell, "_tc", cell))
                        if tc_id in seen_tc_ids:
                            continue
                        seen_tc_ids.add(tc_id)
                        c_val = cell.text.strip()
                        if c_val and (not row_cells_text or row_cells_text[-1] != c_val):
                            row_cells_text.append(c_val)
                        nested_tables.extend(getattr(cell, "tables", []))
                    if row_cells_text:
                        extracted_lines.append(" | ".join(row_cells_text))
                    for nested_tbl in nested_tables:
                        _walk_table(nested_tbl)

            for table in doc.tables:
                _walk_table(table)

            for section in doc.sections:
                try:
                    for footer_para in section.footer.paragraphs:
                        f_text = footer_para.text.strip()
                        if f_text and f_text not in seen_footers:
                            seen_footers.append(f_text)
                except Exception as ftr_err:
                    logger.debug(f"Could not read section footer: {ftr_err}")
            extracted_lines.extend(seen_footers)

        raw_combined_text = "\n".join(extracted_lines).strip()
        combined_text = normalize_resume_text(
            raw_combined_text,
            store_raw=True,
            text_id=str(docx_source),
        )

        # Validate extracted text content
        if not combined_text:
            logger.warning(
                "Halting analysis: DOCX document contains no extractable text. Document appears to contain scanned images or empty blocks."
            )
            raise ValueError(
                "Could not extract sufficient text from DOCX document: No extractable text found. "
                "Scanned images and image-only documents are not supported. "
                "Please upload a text-based resume (PDF or DOCX) with selectable text, or paste your resume text directly."
            )

        is_valid, validation_msg = validate_resume_text(combined_text)
        if not is_valid:
            logger.warning(f"Extracted DOCX text validation failed: {validation_msg}")
            raise ValueError(
                f"Could not extract sufficient text from DOCX document: {validation_msg} "
                "Scanned images and image-only documents are not supported. "
                "Ensure your Word document contains actual text rather than embedded images or empty sections."
            )

        # Enforce maximum character boundary
        if len(combined_text) > MAX_RESUME_TEXT_CHARS:
            logger.warning(
                f"DOCX text length ({len(combined_text)} chars) exceeded limit. Truncating to {MAX_RESUME_TEXT_CHARS} chars."
            )
            combined_text = combined_text[:MAX_RESUME_TEXT_CHARS]

        logger.info(
            f"DOCX text extraction completed successfully ({len(combined_text)} characters, "
            f"{len(extracted_lines)} content blocks)."
        )
        return combined_text

    except ValueError as ve:
        raise ve
    except Exception as e:
        logger.error(f"Error parsing DOCX content: {str(e)}")
        raise RuntimeError(f"Failed to parse Word document: {str(e)}")


def deinterleave_two_column_text(text: str) -> str:
    """
    Detects if text contains a side-by-side two-column layout separated by '|'
    and un-interleaves it into sequential column text blocks.
    """
    if not text:
        return ""
    lines = text.splitlines()
    pipe_indices = []
    for line in lines:
        if line.count("|") == 1:
            idx = line.find("|")
            if idx > 15:
                pipe_indices.append(idx)

    if len(pipe_indices) < 3:
        return text

    from collections import Counter
    c = Counter(pipe_indices)
    modal_idx, count = c.most_common(1)[0]

    # Only treat as 2-column layout if at least 3 lines share a vertically aligned column divider
    if count >= 3:
        top_lines: List[str] = []
        left_col: List[str] = []
        right_col: List[str] = []
        in_columns = False

        for line in lines:
            split_pos = None
            for p in range(modal_idx - 4, modal_idx + 5):
                if p < len(line) and line[p] == '|':
                    split_pos = p
                    break
            if split_pos is not None:
                in_columns = True
                l_part = line[:split_pos].strip()
                r_part = line[split_pos + 1:].strip()
                if l_part:
                    left_col.append(l_part)
                if r_part:
                    right_col.append(r_part)
            elif not in_columns:
                top_lines.append(line)
            else:
                left_col.append(line)

        return "\n".join(top_lines) + "\n\n" + "\n".join(left_col) + "\n\n" + "\n".join(right_col)

    return text


def standardize_resume_sections(text: str) -> Dict[str, str]:
    """
    Parses unstructured or semi-structured resume text into standardized canonical sections:
    - Education
    - Technical Skills
    - Work Experience / Internships
    - Projects
    - Certifications & Achievements
    - Summary & Profile

    Returns a dictionary of {section_name: section_content}.
    """
    if not text or not text.strip():
        return {}

    raw_text = deinterleave_two_column_text(text.strip())

    from utils.resume_heading_normalizer import DIVIDER_LINE_RE, find_section_heading_matches

    allowed_sections = (
        "summary",
        "education",
        "skills",
        "experience",
        "projects",
        "certifications",
    )
    filtered_matches = find_section_heading_matches(
        raw_text,
        allowed_sections=allowed_sections,
        allow_inline_colon=True,
    )

    sections: Dict[str, str] = {
        "summary": "",
        "education": "",
        "skills": "",
        "experience": "",
        "projects": "",
        "certifications": "",
    }

    if not filtered_matches:
        sections["summary"] = raw_text
        return {k: v for k, v in sections.items() if v}

    first_start = int(filtered_matches[0]["start"])
    if first_start > 0:
        intro_lines = raw_text[:first_start].strip().splitlines()
        while intro_lines and DIVIDER_LINE_RE.match(intro_lines[-1].strip()):
            intro_lines.pop()
        intro_content = "\n".join(intro_lines).strip()
        if intro_content:
            sections["summary"] = intro_content

    for idx, match_info in enumerate(filtered_matches):
        sec_key = str(match_info["key"])
        content_start = int(match_info["end"])
        content_end = (
            int(filtered_matches[idx + 1]["start"])
            if idx + 1 < len(filtered_matches)
            else len(raw_text)
        )
        chunk_lines = raw_text[content_start:content_end].strip().splitlines()
        while chunk_lines and DIVIDER_LINE_RE.match(chunk_lines[-1].strip()):
            chunk_lines.pop()
        chunk = "\n".join(chunk_lines).strip()

        if chunk:
            if sections.get(sec_key):
                sections[sec_key] += "\n" + chunk
            else:
                sections[sec_key] = chunk

    return {k: v.strip() for k, v in sections.items() if v.strip()}


def format_standardized_resume(sections: Dict[str, str]) -> str:
    """
    Assembles a standardized, cleanly formatted Markdown representation of the resume
    from structured section blocks for downstream agent consumption.
    """
    if not sections:
        return ""

    label_map = [
        ("summary", "Contact & Professional Summary"),
        ("education", "Education & Qualifications"),
        ("skills", "Technical Skills & Competencies"),
        ("experience", "Work Experience & Internships"),
        ("projects", "Key Projects & Portfolio"),
        ("certifications", "Certifications, Awards & Achievements"),
    ]

    parts: List[str] = []
    for key, title in label_map:
        content = sections.get(key, "").strip()
        if content:
            parts.append(f"### {title}\n{content}")

    for key, content in sections.items():
        if key not in dict(label_map) and content.strip():
            clean_title = key.replace("_", " ").title()
            parts.append(f"### {clean_title}\n{content.strip()}")

    return "\n\n".join(parts).strip()


def extract_text_from_file(
    file_source: Union[str, bytes, bytearray, io.BytesIO],
    standardize: bool = True,
    filename: str = "",
) -> str:
    """
    Unified resume text extractor supporting file paths or in-memory PDF/DOCX streams (#1996).
    """
    is_valid_file, file_err = validate_resume_file(
        file_source,
        filename=filename or (file_source if isinstance(file_source, str) else ""),
    )
    if not is_valid_file:
        raise ValueError(file_err)

    start_extraction_time = time.perf_counter()
    try:
        name_hint = (filename or (file_source if isinstance(file_source, str) else "")).lower()
        if name_hint.endswith(".pdf") or (not name_hint and validate_pdf_content(file_source)[0]):
            raw_text = extract_text_from_pdf(file_source)
        elif name_hint.endswith(".docx") or (not name_hint and validate_docx_content(file_source)[0]):
            raw_text = extract_text_from_docx(file_source)
        else:
            raise ValueError(
                "Unsupported file format. Only PDF (.pdf) and Word documents (.docx) are supported."
            )

        if standardize:
            sections = standardize_resume_sections(raw_text)
            standardized_text = format_standardized_resume(sections)
            if standardized_text:
                return standardized_text
        return raw_text
    finally:
        extraction_dur_ms = (time.perf_counter() - start_extraction_time) * 1000.0
        try:
            from utils.performance_monitor import record_file_timing
            record_file_timing(extraction_dur_ms, op_count=1)
        except Exception:
            pass


def check_pdf_format(file_path: str) -> Dict[str, Any]:
    """
    Format check in the PDF reading step (Issue #474).
    Reports: number of pages, estimated multi-column layout, presence of tables,
    embedded images, and text extraction legibility.
    """
    return check_pdf_format_compatibility(file_path)
