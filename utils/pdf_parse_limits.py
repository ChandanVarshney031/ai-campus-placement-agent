"""Resource caps for PDF/OCR parsing to bound memory and CPU usage (#2785)."""

from __future__ import annotations

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 25
MAX_EXTRACTED_CHARS = 100_000


class PDFResourceLimitError(ValueError):
    """Raised when an uploaded PDF exceeds configured safety limits."""


def enforce_pdf_limits(*, size_bytes: int, page_count: int, max_bytes: int = MAX_PDF_BYTES, max_pages: int = MAX_PDF_PAGES) -> None:
    """Rejects oversized or excessively long PDFs before expensive OCR/text parsing."""
    if int(size_bytes) > max_bytes:
        raise PDFResourceLimitError(f"PDF size ({size_bytes} bytes) exceeds limit ({max_bytes} bytes).")
    if int(page_count) > max_pages:
        raise PDFResourceLimitError(f"PDF page count ({page_count}) exceeds limit ({max_pages}).")


def truncate_extracted_text(text: str, *, max_chars: int = MAX_EXTRACTED_CHARS) -> str:
    """Caps extracted text length to prevent downstream memory spikes."""
    raw = str(text or "")
    return raw[:max_chars] if len(raw) > max_chars else raw
