"""
Public Google Docs & Google Drive Resume Import Service (#2218).

Accepts a public Google Docs or Google Drive share URL, strictly validates the
URL scheme and domain allowlist (including HTTP redirects), fetches exported
plain text or PDF/DOCX bytes within a bounded streaming size limit and timeout,
detects private/restricted documents with clear sharing instructions, and runs
the imported content through the exact same size, malware, magic-byte, and
extraction checks used for normal file uploads.
"""

from __future__ import annotations

import io
import ipaddress
import logging
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Optional, Tuple

import config
from utils.malware_scanner import MalwareDetectedError, MalwareScanError
from utils.pdf_reader import (
    MAX_RESUME_FILE_SIZE_BYTES,
    MAX_RESUME_TEXT_CHARS,
    PasswordProtectedPDFError,
    ScannedPDFError,
    extract_text_from_docx,
    extract_text_from_pdf,
    normalize_resume_text,
    validate_docx_content,
    validate_pdf_content,
    validate_resume_text,
)

logger = logging.getLogger(__name__)

ALLOWED_SHARE_HOSTS = frozenset({"docs.google.com", "drive.google.com"})
ALLOWED_DOWNLOAD_HOSTS = frozenset(
    {
        "docs.google.com",
        "drive.google.com",
        "drive.usercontent.google.com",
        "usercontent.google.com",
    }
)
DEFAULT_GOOGLE_DOC_TIMEOUT_SECONDS = max(
    2, int(getattr(config, "GOOGLE_DOC_FETCH_TIMEOUT_SECONDS", 10))
)
STREAM_CHUNK_BYTES = 16384

_DOC_ID_PATTERNS = (
    re.compile(r"^/document/d/([a-zA-Z0-9_-]{10,})"),
    re.compile(r"^/document/u/\d+/d/([a-zA-Z0-9_-]{10,})"),
)
_DRIVE_ID_PATTERNS = (
    re.compile(r"^/file/d/([a-zA-Z0-9_-]{10,})"),
    re.compile(r"^/file/u/\d+/d/([a-zA-Z0-9_-]{10,})"),
)

PRIVATE_DOCUMENT_INSTRUCTIONS = (
    "This Google Docs or Google Drive document appears to be private or restricted. "
    "Open Share settings on the document, set General access to 'Anyone with the link' "
    "(Viewer), copy the share link, and try again."
)


class GoogleDocsImportError(ValueError):
    """Base error raised when a Google Docs/Drive link cannot be imported."""


class InvalidGoogleDocDomainError(GoogleDocsImportError):
    """Raised when the URL uses an unsupported scheme or non-Google domain."""


class PrivateGoogleDocumentError(GoogleDocsImportError):
    """Raised when Google returns a login gate or access-denied response."""


class GoogleDocValidationError(GoogleDocsImportError):
    """Raised when response size, MIME type, or extracted resume content fails validation."""


def is_allowed_download_host(hostname: str) -> bool:
    """Checks whether `hostname` belongs strictly to allowed Google export/download hosts."""
    host = (hostname or "").strip().lower().rstrip(".")
    if not host:
        return False
    if host in ALLOWED_DOWNLOAD_HOSTS:
        return True
    return host.endswith(".googleusercontent.com") and len(host) > len(".googleusercontent.com")


def assert_public_ip_for_host(hostname: str) -> str:
    """Resolves `hostname` once and rejects private/loopback/link-local/reserved IPs (#2762)."""
    host = (hostname or "").strip().lower().rstrip(".")
    if not is_allowed_download_host(host):
        raise InvalidGoogleDocDomainError(f"Disallowed Google Docs/Drive host: {host}")
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise InvalidGoogleDocDomainError(f"Could not resolve host '{host}': {exc}") from exc
    for info in infos:
        ip_str = info[4][0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise InvalidGoogleDocDomainError(
                f"Blocked non-public IP address ({ip_str}) resolved for host '{host}'."
            )
    return infos[0][4][0] if infos else ""


def parse_google_doc_share_url(raw_url: str) -> Dict[str, str]:
    """
    Validates a user-supplied share URL and resolves its Google export URL.

    Only `https://docs.google.com/...` and `https://drive.google.com/...` URLs are
    permitted; all other hosts, non-HTTPS schemes, and malformed URLs are rejected.
    """
    url = str(raw_url or "").strip()
    if not url:
        raise InvalidGoogleDocDomainError("Please enter a public Google Docs or Google Drive share link.")

    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() != "https":
        raise InvalidGoogleDocDomainError(
            "Only HTTPS Google Docs or Google Drive links (docs.google.com / drive.google.com) are supported."
        )

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host not in ALLOWED_SHARE_HOSTS:
        raise InvalidGoogleDocDomainError(
            "Unsupported domain. Only public links from docs.google.com or drive.google.com are accepted."
        )

    if host == "docs.google.com":
        for pat in _DOC_ID_PATTERNS:
            m = pat.match(parsed.path or "")
            if m:
                doc_id = m.group(1)
                return {
                    "source_type": "google_doc",
                    "doc_id": doc_id,
                    "export_url": f"https://docs.google.com/document/d/{doc_id}/export?format=txt",
                    "display_filename": f"Google_Doc_{doc_id[:12]}.txt",
                }
        raise GoogleDocValidationError(
            "Could not find a Google Docs document ID in this URL. Expected a link like https://docs.google.com/document/d/<id>/edit."
        )

    # drive.google.com
    for pat in _DRIVE_ID_PATTERNS:
        m = pat.match(parsed.path or "")
        if m:
            file_id = m.group(1)
            return {
                "source_type": "google_drive",
                "doc_id": file_id,
                "export_url": f"https://drive.google.com/uc?export=download&id={file_id}",
                "display_filename": f"Google_Drive_{file_id[:12]}.pdf",
            }

    qs = urllib.parse.parse_qs(parsed.query or "")
    q_ids = qs.get("id") or []
    if q_ids and re.match(r"^[a-zA-Z0-9_-]{10,}$", q_ids[0]):
        file_id = q_ids[0]
        return {
            "source_type": "google_drive",
            "doc_id": file_id,
            "export_url": f"https://drive.google.com/uc?export=download&id={file_id}",
            "display_filename": f"Google_Drive_{file_id[:12]}.pdf",
        }

    raise GoogleDocValidationError(
        "Could not find a Google Drive file ID in this URL. Expected a link like https://drive.google.com/file/d/<id>/view."
    )


class _SafeGoogleRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Blocks redirects away from allowlisted Google HTTPS download hosts (SSRF guard)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        abs_url = urllib.parse.urljoin(req.full_url, newurl)
        parsed = urllib.parse.urlparse(abs_url)
        if parsed.scheme.lower() != "https" or not is_allowed_download_host(parsed.hostname or ""):
            raise InvalidGoogleDocDomainError(
                "Redirect target left allowed Google domains and was blocked for security."
            )
        if parsed.hostname and parsed.hostname.lower().startswith("accounts.google."):
            raise PrivateGoogleDocumentError(PRIVATE_DOCUMENT_INSTRUCTIONS)
        return super().redirect_request(req, fp, code, msg, headers, abs_url)


def default_google_doc_fetcher(
    export_url: str,
    *,
    max_bytes: int = MAX_RESUME_FILE_SIZE_BYTES,
    timeout_seconds: int = DEFAULT_GOOGLE_DOC_TIMEOUT_SECONDS,
) -> Tuple[int, Dict[str, str], bytes]:
    """
    Fetches `export_url` via HTTPS with strict redirect validation and chunked
    size enforcement before loading bytes into memory.
    """
    req = urllib.request.Request(
        export_url,
        headers={
            "User-Agent": "AICampusPlacementAgent/1.0 (+https://docs.google.com)",
            "Accept": "text/plain, application/pdf, application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        },
        method="GET",
    )
    opener = urllib.request.build_opener(_SafeGoogleRedirectHandler())

    try:
        with opener.open(req, timeout=timeout_seconds) as resp:
            status = int(getattr(resp, "status", 200) or 200)
            headers_lower = {str(k).lower(): str(v) for k, v in resp.headers.items()}
            final_url = str(resp.geturl() or export_url)
            final_host = (urllib.parse.urlparse(final_url).hostname or "").lower()
            if "accounts.google." in final_host:
                raise PrivateGoogleDocumentError(PRIVATE_DOCUMENT_INSTRUCTIONS)

            raw_len = headers_lower.get("content-length")
            if raw_len:
                try:
                    if int(raw_len) > max_bytes:
                        raise GoogleDocValidationError(
                            f"Imported document exceeds the {max_bytes // (1024 * 1024) or 5} MB maximum size limit."
                        )
                except ValueError:
                    pass

            buf = io.BytesIO()
            total_read = 0
            while True:
                chunk = resp.read(STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                total_read += len(chunk)
                if total_read > max_bytes:
                    raise GoogleDocValidationError(
                        f"Imported document exceeds the {max_bytes // (1024 * 1024) or 5} MB maximum size limit."
                    )
                buf.write(chunk)
            return status, headers_lower, buf.getvalue()
    except GoogleDocsImportError:
        raise
    except urllib.error.HTTPError as http_err:
        code = int(getattr(http_err, "code", 500) or 500)
        if code in (401, 403):
            raise PrivateGoogleDocumentError(PRIVATE_DOCUMENT_INSTRUCTIONS) from http_err
        if code == 404:
            raise GoogleDocValidationError(
                "The Google Docs or Drive document could not be found. Check that the link is valid."
            ) from http_err
        raise GoogleDocValidationError(
            f"Google returned HTTP {code} while exporting this document. Please try again or upload a PDF."
        ) from http_err
    except (urllib.error.URLError, TimeoutError) as net_err:
        raise GoogleDocValidationError(
            f"Could not reach Google Docs/Drive right now ({net_err}). Please check your connection or upload a PDF."
        ) from net_err


def _looks_like_private_google_html(body: bytes) -> bool:
    head = body[:4096].decode("utf-8", errors="ignore").lower()
    if any(
        marker in head
        for marker in (
            "accounts.google.com",
            "servicelogin",
            "you need access",
            "request access",
            "sign in",
            "google-signin",
        )
    ):
        return True
    return "<html" in head or "<!doctype html" in head


def _process_downloaded_resume(
    status: int,
    headers: Dict[str, str],
    body: bytes,
    doc_info: Dict[str, str],
    max_bytes: int,
) -> Tuple[str, str]:
    """Validates HTTP status, response size, content type/magic bytes, and extracts resume text."""
    if status in (401, 403):
        raise PrivateGoogleDocumentError(PRIVATE_DOCUMENT_INSTRUCTIONS)
    if status == 404:
        raise GoogleDocValidationError(
            "The Google Docs or Drive document could not be found. Check that the link is valid."
        )
    if status >= 400:
        raise GoogleDocValidationError(
            f"Google returned HTTP {status} while fetching the shared document."
        )

    if not body:
        raise GoogleDocValidationError("The shared document is empty.")
    if len(body) > max_bytes:
        raise GoogleDocValidationError(
            f"Imported document exceeds the {max_bytes // (1024 * 1024) or 5} MB maximum size limit."
        )

    norm_headers = {str(k).lower(): str(v).lower() for k, v in (headers or {}).items()}
    content_type = norm_headers.get("content-type", "").split(";")[0].strip()

    if "text/html" in content_type or _looks_like_private_google_html(body):
        raise PrivateGoogleDocumentError(PRIVATE_DOCUMENT_INSTRUCTIONS)

    sniff_head = body[:32].lstrip(b"\xef\xbb\xbf \t\r\n")
    is_pdf_bytes = sniff_head.startswith(b"%PDF-")
    is_docx_bytes = body.startswith(b"PK\x03\x04")

    if content_type in ("application/pdf", "application/x-pdf") or is_pdf_bytes:
        is_valid_pdf, pdf_err = validate_pdf_content(body)
        if not is_valid_pdf:
            raise GoogleDocValidationError(pdf_err)
        try:
            text = extract_text_from_pdf(io.BytesIO(body))
        except (MalwareDetectedError, MalwareScanError, ScannedPDFError, PasswordProtectedPDFError, ValueError) as exc:
            raise GoogleDocValidationError(str(exc)) from exc
        normalized = normalize_resume_text(text)[:MAX_RESUME_TEXT_CHARS]
        is_ok, val_err = validate_resume_text(normalized)
        if not is_ok:
            raise GoogleDocValidationError(val_err)
        filename = f"Google_Doc_{doc_info['doc_id'][:12]}.pdf"
        return normalized, filename

    if content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document" or is_docx_bytes:
        is_valid_docx, docx_err = validate_docx_content(body)
        if not is_valid_docx:
            raise GoogleDocValidationError(docx_err)
        try:
            text = extract_text_from_docx(io.BytesIO(body))
        except (MalwareDetectedError, MalwareScanError, ValueError) as exc:
            raise GoogleDocValidationError(str(exc)) from exc
        normalized = normalize_resume_text(text)[:MAX_RESUME_TEXT_CHARS]
        is_ok, val_err = validate_resume_text(normalized)
        if not is_ok:
            raise GoogleDocValidationError(val_err)
        filename = f"Google_Drive_{doc_info['doc_id'][:12]}.docx"
        return normalized, filename

    if content_type in ("text/plain", "text/txt", "") and not (is_pdf_bytes or is_docx_bytes):
        if b"\x00" in body[:4096]:
            raise GoogleDocValidationError(
                "Unsupported binary content returned by shared link. Only plain text, PDF, or DOCX resumes are accepted."
            )
        decoded = body.decode("utf-8", errors="replace").lstrip("\ufeff")
        normalized = normalize_resume_text(decoded)[:MAX_RESUME_TEXT_CHARS]
        is_ok, val_err = validate_resume_text(normalized)
        if not is_ok:
            raise GoogleDocValidationError(val_err)
        filename = f"Google_Doc_{doc_info['doc_id'][:12]}.txt"
        return normalized, filename

    raise GoogleDocValidationError(
        f"Unsupported response content type '{content_type or 'unknown'}'. Please share a public Google Doc, PDF, or DOCX resume."
    )


def import_resume_from_google_url(
    raw_url: str,
    *,
    fetcher: Optional[Callable[..., Tuple[int, Dict[str, str], bytes]]] = None,
    max_bytes: Optional[int] = None,
) -> Tuple[str, str]:
    """
    Imports and validates resume text from a public Google Docs or Google Drive share URL.

    Returns `(clean_resume_text, display_filename)`.
    """
    doc_info = parse_google_doc_share_url(raw_url)
    effective_max = int(
        max_bytes
        if max_bytes is not None
        else getattr(
            config,
            "MAX_RESUME_FILE_SIZE_BYTES",
            MAX_RESUME_FILE_SIZE_BYTES,
        )
    )
    active_fetcher = fetcher or default_google_doc_fetcher
    status, headers, body = active_fetcher(
        doc_info["export_url"],
        max_bytes=effective_max,
        timeout_seconds=DEFAULT_GOOGLE_DOC_TIMEOUT_SECONDS,
    )
    return _process_downloaded_resume(status, headers, body, doc_info, effective_max)
