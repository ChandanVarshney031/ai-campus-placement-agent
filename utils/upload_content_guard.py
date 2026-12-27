"""Magic-byte file-upload content verification beyond filename extension (#2770)."""

from __future__ import annotations

MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF-",),
    ".docx": (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
}


def verify_upload_magic_bytes(filename: str, content: bytes, *, max_bytes: int = 10 * 1024 * 1024) -> tuple[bool, str]:
    """Verifies uploaded content size and magic-byte header match the extension."""
    if not content:
        return False, "Uploaded file is empty."
    if len(content) > max_bytes:
        return False, f"Uploaded file exceeds maximum allowed size ({max_bytes} bytes)."
    name = str(filename or "").strip().lower()
    for ext, sigs in MAGIC_SIGNATURES.items():
        if name.endswith(ext):
            if any(content.startswith(sig) for sig in sigs):
                return True, ""
            return False, f"File content does not match expected {ext} signature."
    return False, "Unsupported file extension."
