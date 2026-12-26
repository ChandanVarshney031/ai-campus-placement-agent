"""
Static PDF Hyperlink Annotation vs. Plain-Text URL Auditor (#1242)
==================================================================
Inspects uploaded PDF resumes purely locally (ZERO outbound network requests):
1. Extracts clickable PDF `/Link` annotations (`/Annots` -> `/A` -> `/URI`).
2. Extracts URL-like strings from the extracted PDF page text (filtering out
   emails and code/file names such as `Node.js` or `resume.pdf`).
3. Reports:
   - Plain-text URLs lacking clickable PDF link annotations (with suggestion to make them clickable)
   - Links with malformed domains or syntax
   - Missing GitHub or LinkedIn links for technical roles
"""

from __future__ import annotations

import base64
import io
import os
import re
import urllib.parse
import zlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple, Union

PdfReader = None


def _get_pdf_reader_class():
    if PdfReader is not None:
        return PdfReader
    try:
        from PyPDF2 import PdfReader as _PdfReader  # type: ignore

        return _PdfReader
    except ImportError:
        return None


def __getattr__(name: str) -> Any:
    if name == "HAS_PYPDF2":
        return _get_pdf_reader_class() is not None
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

# Non-URL extensions frequently found in technical resumes (`React.js`, `resume.pdf`, `config.yaml`)
_NON_URL_SUFFIXES: Set[str] = {
    "js", "jsx", "ts", "tsx", "py", "java", "cpp", "cc", "c", "h", "hpp",
    "cs", "go", "rs", "rb", "php", "sh", "sql", "json", "yaml", "yml",
    "xml", "html", "css", "scss", "md", "txt", "csv", "pdf", "docx", "doc",
    "png", "jpg", "jpeg", "gif", "svg", "webp", "zip", "tar", "gz", "env",
}

_TRAILING_PUNCT = ".,;:!?)'\"}]>/"

_TEXT_URL_REGEX = re.compile(
    r"""(?xi)
    (?<![A-Za-z0-9_.+-]@)
    (?<![A-Za-z0-9_@.-])
    (?:
        (?:[a-z][a-z0-9+.-]{1,12}://[^\s<>"'{}|\\^`]+)
        |
        (?:www\.[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s<>"'{}|\\^`]*)?)
        |
        (?:(?:github\.com|linkedin\.com|gitlab\.com|bitbucket\.org|leetcode\.com|hackerrank\.com|kaggle\.com|medium\.com|dev\.to)(?:/[^\s<>"'{}|\\^`]*)?)
        |
        (?:[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:dev|io|ai|me|app|tech|codes|org|com|net|edu)(?:/[^\s<>"'{}|\\^`]*)?)
    )
    """
)

_NON_TECH_ROLE_KEYWORDS = (
    "human resources",
    "hr ",
    "recruiter",
    "talent acquisition",
    "sales",
    "marketing",
    "business development",
    "operations coordinator",
    "customer support",
    "finance",
    "accounting",
    "content writer",
)

_HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_TLD_RE = re.compile(r"^[a-z]{2,24}$")


def is_technical_target_role(target_role: Optional[str]) -> bool:
    """Return True for engineering/technical campus roles (default True when unspecified)."""
    clean = f" {str(target_role or '').strip().lower()} "
    if not clean.strip():
        return True
    return not any(kw in clean for kw in _NON_TECH_ROLE_KEYWORDS)


def _read_pdf_bytes(file_input: Union[str, bytes, bytearray, io.BytesIO, Path]) -> Optional[bytes]:
    if isinstance(file_input, (bytes, bytearray)):
        return bytes(file_input)
    if isinstance(file_input, (str, Path)):
        s_path = str(file_input)
        if os.path.exists(s_path):
            with open(s_path, "rb") as fh:
                return fh.read()
        return None
    if hasattr(file_input, "read"):
        pos = file_input.tell() if hasattr(file_input, "tell") else None
        raw = file_input.read()
        if pos is not None and hasattr(file_input, "seek"):
            file_input.seek(pos)
        return raw if isinstance(raw, bytes) else None
    return None


def _unescape_pdf_literal(raw: str) -> str:
    return (
        raw.replace(r"\(", "(")
        .replace(r"\)", ")")
        .replace(r"\\", "\\")
        .replace(r"\r", "")
        .replace(r"\n", " ")
    )


def _extract_positioned_text_spans(decoded_stream: str) -> List[Tuple[float, float, str]]:
    """Extract ``(x, y, text)`` spans from a decoded PDF content stream."""
    spans: List[Tuple[float, float, str]] = []
    tm_x, tm_y = 0.0, 0.0
    lm_x, lm_y = 0.0, 0.0
    leading = 14.0

    token_re = re.compile(
        r"BT\b|ET\b|"
        r"([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s+"
        r"([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s+Tm\b|"
        r"([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s+(Td|TD)\b|"
        r"([-+]?\d*\.?\d+)\s+TL\b|"
        r"T\*|"
        r"\[([^\]]*)\]\s*TJ|"
        r"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj"
    )
    for m in token_re.finditer(decoded_stream):
        tok = m.group(0)
        if tok == "BT":
            tm_x = tm_y = lm_x = lm_y = 0.0
        elif tok == "ET":
            continue
        elif m.group(5) is not None and m.group(6) is not None:
            tm_x = float(m.group(5))
            tm_y = float(m.group(6))
            lm_x, lm_y = tm_x, tm_y
        elif m.group(7) is not None and m.group(8) is not None:
            dx, dy = float(m.group(7)), float(m.group(8))
            if m.group(9) == "TD":
                leading = -dy
            lm_x += dx
            lm_y += dy
            tm_x, tm_y = lm_x, lm_y
        elif m.group(10) is not None:
            leading = float(m.group(10))
        elif tok == "T*":
            lm_y -= leading
            tm_x, tm_y = lm_x, lm_y
        elif m.group(11) is not None:
            parts = [
                _unescape_pdf_literal(p)
                for p in re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)", m.group(11))
            ]
            joined = "".join(parts).strip()
            if joined:
                spans.append((tm_x, tm_y, joined))
        elif m.group(12) is not None:
            cleaned = _unescape_pdf_literal(m.group(12)).strip()
            if cleaned:
                spans.append((tm_x, tm_y, cleaned))
    return spans


def _match_text_in_rect(
    spans: List[Tuple[float, float, str]],
    rect: Optional[Tuple[float, float, float, float]],
) -> str:
    if not rect or not spans:
        return ""
    x1, y1, x2, y2 = rect
    lo_x, hi_x = min(x1, x2) - 4.0, max(x1, x2) + 4.0
    lo_y, hi_y = min(y1, y2) - 4.0, max(y1, y2) + 1.5
    matched = [
        txt
        for (tx, ty, txt) in spans
        if lo_x <= tx <= hi_x and lo_y <= ty <= hi_y
    ]
    return re.sub(r"\s+", " ", " ".join(matched)).strip()


def _parse_rect_coords(rect_obj: Any) -> Optional[Tuple[float, float, float, float]]:
    if hasattr(rect_obj, "get_object"):
        rect_obj = rect_obj.get_object()
    if not isinstance(rect_obj, (list, tuple)) or len(rect_obj) != 4:
        return None
    try:
        return tuple(float(v) for v in rect_obj)  # type: ignore[return-value]
    except Exception:
        return None


def _decode_pdf_stream_bytes(raw_stream: bytes) -> Optional[str]:
    stream_data = raw_stream.strip()
    for decoder in (
        lambda b: zlib.decompress(base64.a85decode(b, adobe=True)),
        lambda b: base64.a85decode(b, adobe=True),
        lambda b: zlib.decompress(b),
        lambda b: b,
    ):
        try:
            decoded_stream = decoder(stream_data)
            return decoded_stream.decode("latin-1", errors="ignore")
        except Exception:
            continue
    return None


def _extract_uri_annotations_from_raw_pdf(raw_pdf: bytes) -> Tuple[List[Dict[str, Any]], str]:
    """
    Lightweight pure-Python PDF `/URI` annotation (with paired display text via
    `/Rect`) and content-stream text extractor used when `PyPDF2` is unavailable.
    Never raises on malformed PDF structures.
    """
    positioned_spans: List[Tuple[float, float, str]] = []
    text_chunks: List[str] = []

    for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", raw_pdf, re.S):
        try:
            decoded = _decode_pdf_stream_bytes(m.group(1))
            if decoded is None:
                continue
            spans = _extract_positioned_text_spans(decoded)
            if spans:
                positioned_spans.extend(spans)
                prev_y: Optional[float] = None
                line_buf: List[str] = []
                for _, sy, txt in spans:
                    if prev_y is not None and abs(sy - prev_y) >= 6.0 and line_buf:
                        text_chunks.append(" ".join(line_buf))
                        line_buf = []
                    line_buf.append(txt)
                    prev_y = sy
                if line_buf:
                    text_chunks.append(" ".join(line_buf))
            else:
                for lit in re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)", decoded):
                    cleaned = _unescape_pdf_literal(lit)
                    if cleaned.strip():
                        text_chunks.append(cleaned)
        except Exception:
            continue

    # Map indirect object ID -> page number when /Page /Annots [...] exists
    annot_page_map: Dict[int, int] = {}
    page_idx = 0
    for obj_m in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", raw_pdf, re.S):
        obj_body = obj_m.group(2)
        if re.search(rb"/Type\s*/Page\b", obj_body):
            page_idx += 1
            annots_m = re.search(rb"/Annots\s*\[([^\]]*)\]", obj_body, re.S)
            if annots_m:
                for ref_m in re.finditer(rb"(\d+)\s+\d+\s+R", annots_m.group(1)):
                    annot_page_map[int(ref_m.group(1))] = page_idx

    annotations: List[Dict[str, Any]] = []
    seen_pairs: Set[Tuple[str, int]] = set()

    def _parse_uri_from_blob(blob: bytes) -> str:
        lit_m = re.search(rb"/URI\s*\(([^)]+)\)", blob)
        if lit_m:
            return lit_m.group(1).decode("latin-1", errors="ignore").strip()
        hex_m = re.search(rb"/URI\s*<([0-9A-Fa-f]+)>", blob)
        if hex_m:
            raw_hex = bytes.fromhex(hex_m.group(1).decode("ascii"))
            return raw_hex.decode("utf-16-be" if raw_hex.startswith(b"\xfe\xff") else "latin-1", errors="ignore").strip()
        return ""

    for obj_m in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", raw_pdf, re.S):
        try:
            obj_id = int(obj_m.group(1))
            obj_body = obj_m.group(2)
            uri = _parse_uri_from_blob(obj_body)
            if not uri:
                continue
            rect = None
            rect_m = re.search(
                rb"/Rect\s*\[\s*([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s+([-+]?\d*\.?\d+)\s*\]",
                obj_body,
            )
            if rect_m:
                rect = tuple(float(rect_m.group(k)) for k in range(1, 5))
            display_text = _match_text_in_rect(positioned_spans, rect)
            if not display_text:
                tu_m = re.search(rb"/(?:TU|Contents)\s*\(([^)]+)\)", obj_body)
                if tu_m:
                    display_text = _unescape_pdf_literal(tu_m.group(1).decode("latin-1", errors="ignore")).strip()
            pno = annot_page_map.get(obj_id, 1)
            key = (uri, pno)
            if key not in seen_pairs:
                seen_pairs.add(key)
                annotations.append({"uri": uri, "display_text": display_text, "page": pno})
        except Exception:
            continue

    # Catch any inline /URI outside standard obj blocks if object parsing yielded nothing
    if not annotations:
        for m in re.finditer(rb"/URI\s*\(([^)]+)\)", raw_pdf):
            uri = m.group(1).decode("latin-1", errors="ignore").strip()
            if uri and (uri, 1) not in seen_pairs:
                seen_pairs.add((uri, 1))
                annotations.append({"uri": uri, "display_text": "", "page": 1})

    return annotations, "\n".join(text_chunks)


def _decode_pdf_bytes_fallback(raw_pdf: bytes) -> Tuple[List[str], str]:
    """
    Lightweight pure-Python PDF `/URI` annotation and content-stream text extractor
    used only when `PyPDF2` is unavailable in the runtime environment.
    """
    annotations, text = _extract_uri_annotations_from_raw_pdf(raw_pdf)
    return [a["uri"] for a in annotations], text


def extract_pdf_uri_annotations(
    pdf_input: Union[str, bytes, bytearray, io.BytesIO, Path],
) -> List[Dict[str, Any]]:
    """
    Extract all PDF `/Link` URI annotations along with their visible display text
    and 1-based page number. Fault-tolerant: annotation parsing errors never raise.
    """
    try:
        raw_bytes = _read_pdf_bytes(pdf_input)
    except Exception:
        return []
    if not raw_bytes:
        return []

    pdf_reader_cls = _get_pdf_reader_class()
    if pdf_reader_cls is not None:
        try:
            reader = pdf_reader_cls(io.BytesIO(raw_bytes))
            results: List[Dict[str, Any]] = []
            seen: Set[Tuple[str, int]] = set()
            for page_idx, page in enumerate(reader.pages, start=1):
                page_spans: List[Tuple[float, float, str]] = []
                try:
                    def _visitor(text, cm, tm, font_dict, font_size):
                        if text and text.strip() and tm and len(tm) >= 6:
                            page_spans.append((float(tm[4]), float(tm[5]), text.strip()))

                    page.extract_text(visitor_text=_visitor)
                except Exception:
                    page_spans = []

                try:
                    annots = page.get("/Annots") or []
                    if hasattr(annots, "get_object"):
                        annots = annots.get_object()
                    if not isinstance(annots, (list, tuple)):
                        continue
                except Exception:
                    continue

                for annot_ref in annots:
                    try:
                        annot = annot_ref.get_object() if hasattr(annot_ref, "get_object") else annot_ref
                        if not isinstance(annot, dict):
                            continue
                        subtype = annot.get("/Subtype")
                        if subtype is not None and str(subtype) != "/Link":
                            continue
                        action = annot.get("/A")
                        if hasattr(action, "get_object"):
                            action = action.get_object()
                        uri_val = ""
                        if isinstance(action, dict) and action.get("/URI"):
                            uri_val = str(action.get("/URI")).strip()
                        elif annot.get("/URI"):
                            uri_val = str(annot.get("/URI")).strip()
                        if not uri_val:
                            continue

                        rect = _parse_rect_coords(annot.get("/Rect"))
                        display_text = _match_text_in_rect(page_spans, rect)
                        if not display_text:
                            for alt_key in ("/TU", "/Contents"):
                                alt_val = annot.get(alt_key)
                                if alt_val:
                                    display_text = str(alt_val).strip()
                                    break
                        key = (uri_val, page_idx)
                        if key not in seen:
                            seen.add(key)
                            results.append({
                                "uri": uri_val,
                                "display_text": display_text,
                                "page": page_idx,
                            })
                    except Exception:
                        continue
            return results
        except Exception:
            pass

    try:
        fallback_annots, _ = _extract_uri_annotations_from_raw_pdf(raw_bytes)
        return fallback_annots
    except Exception:
        return []


def extract_pdf_annotations_and_text(
    pdf_input: Union[str, bytes, bytearray, io.BytesIO, Path],
    extracted_text: Optional[str] = None,
) -> Tuple[List[str], str]:
    """
    Extract all `/Link` annotation URIs and visible text from a PDF without any network access.
    Prefers `PyPDF2.PdfReader` when available, falling back cleanly to pure-Python parsing.
    """
    try:
        raw_bytes = _read_pdf_bytes(pdf_input)
    except Exception:
        raw_bytes = None
    if not raw_bytes:
        return [], str(extracted_text or "")

    annotations: List[str] = []
    text_parts: List[str] = []

    try:
        structured = extract_pdf_uri_annotations(raw_bytes)
        annotations = [item["uri"] for item in structured if item.get("uri")]
    except Exception:
        annotations = []

    if extracted_text is not None:
        return annotations, str(extracted_text)

    pdf_reader_cls = _get_pdf_reader_class()
    if pdf_reader_cls is not None:
        try:
            reader = pdf_reader_cls(io.BytesIO(raw_bytes))
            for page in reader.pages:
                try:
                    text_parts.append(page.extract_text() or "")
                except Exception:
                    pass
            return annotations, "\n".join(text_parts)
        except Exception:
            pass

    try:
        fallback_uris, fallback_text = _decode_pdf_bytes_fallback(raw_bytes)
        if not annotations:
            annotations = fallback_uris
        return annotations, fallback_text
    except Exception:
        return annotations, ""


def _strip_trailing_punct(raw: str) -> str:
    val = str(raw or "").strip()
    while val and val[-1] in _TRAILING_PUNCT:
        val = val[:-1]
    return val


def _canonical_comparison_key(url: str) -> str:
    """Normalize URL string for matching annotation URIs against text-extracted URLs."""
    trimmed = _strip_trailing_punct(url)
    if not re.match(r"^[a-z][a-z0-9+.-]*://", trimmed, re.IGNORECASE):
        trimmed = "https://" + trimmed
    parsed = urllib.parse.urlparse(trimmed)
    host = parsed.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{host}{path}{query}".lower()


def validate_domain_and_url_syntax(raw_url: str) -> Tuple[bool, str, Optional[str], Optional[str]]:
    """
    Strictly validate URL scheme, domain labels, and platform path offline (no DNS/HTTP calls).
    Returns `(is_valid, link_type, error_reason, suggestion)`.
    """
    cleaned = _strip_trailing_punct(raw_url)
    if not cleaned:
        return False, "portfolio", "Empty URL.", "Provide a valid full URL."

    has_scheme = bool(re.match(r"^[a-z][a-z0-9+.-]*://", cleaned, re.IGNORECASE))
    candidate = cleaned if has_scheme else f"https://{cleaned}"
    try:
        parsed = urllib.parse.urlparse(candidate)
    except Exception:
        return False, "malformed", "Malformed URL syntax.", "Use a standard URL format like https://github.com/username."

    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return (
            False,
            "malformed",
            f"Unsupported URL scheme '{scheme}'.",
            f"Replace '{scheme}://' with 'https://'.",
        )

    host = parsed.netloc.lower().split(":")[0]
    if not host or "." not in host or ".." in host:
        return (
            False,
            "malformed",
            f"Malformed domain name '{host or cleaned}'.",
            "Include a valid full domain (for example https://github.com/username).",
        )

    labels = host.split(".")
    if any(not _HOST_LABEL_RE.match(lbl) for lbl in labels) or not _TLD_RE.match(labels[-1]):
        return (
            False,
            "malformed",
            f"Malformed domain '{host}'.",
            f"Check the domain spelling in '{cleaned}'.",
        )

    base_host = host[4:] if host.startswith("www.") else host
    path_segments = [seg for seg in parsed.path.strip("/").split("/") if seg]

    if base_host == "github.com":
        if not path_segments or not re.match(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$", path_segments[0]):
            return (
                False,
                "github",
                "GitHub link is missing a valid username.",
                "Use your full profile URL: https://github.com/<username>.",
            )
        return True, "github", None, None

    if base_host == "linkedin.com":
        if len(path_segments) < 2 or path_segments[0] != "in":
            return (
                False,
                "linkedin",
                "LinkedIn URL should point to a profile path (/in/<handle>).",
                "Use your public LinkedIn profile URL: https://linkedin.com/in/<your-handle>.",
            )
        return True, "linkedin", None, None

    if base_host in ("gitlab.com", "bitbucket.org", "leetcode.com", "hackerrank.com"):
        if not path_segments:
            return (
                False,
                base_host.split(".")[0],
                f"{base_host} link is missing a profile path.",
                f"Include your username in {cleaned}.",
            )
        return True, base_host.split(".")[0], None, None

    return True, "portfolio", None, None


def extract_url_like_text(text: str) -> List[str]:
    """Extract URL-like tokens from text while ignoring emails and filenames (`React.js`, `resume.pdf`)."""
    if not text or not isinstance(text, str):
        return []

    found: List[str] = []
    seen_keys: Set[str] = set()

    for match in _TEXT_URL_REGEX.finditer(text):
        start_idx = match.start()
        if start_idx > 0 and text[start_idx - 1] == "@":
            continue
        raw = _strip_trailing_punct(match.group(0))
        if not raw:
            continue

        # Ignore email domains matched right after '@' or filenames/degree titles without scheme
        if "@" in raw:
            continue
        if re.fullmatch(r"[BM]\.Tech", raw):
            continue
        if not re.match(r"^(?:https?://|www\.)", raw, re.IGNORECASE) and "/" not in raw:
            ext = raw.rsplit(".", 1)[-1].lower()
            if ext in _NON_URL_SUFFIXES:
                continue

        key = _canonical_comparison_key(raw)
        if key not in seen_keys:
            seen_keys.add(key)
            found.append(raw)

    return found


def audit_pdf_resume_links(
    pdf_input: Union[str, bytes, bytearray, io.BytesIO, Path],
    *,
    extracted_text: Optional[str] = None,
    target_role: Optional[str] = None,
    is_technical_role: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Compare PDF `/Link` annotations against URL-like text in the PDF without any network calls.
    Flags:
    - Plain-text URLs with no clickable hyperlink annotation
    - Links (annotation or plain text) with malformed domains/syntax
    - Missing GitHub or LinkedIn links for technical roles
    """
    tech_role = is_technical_target_role(target_role) if is_technical_role is None else bool(is_technical_role)
    try:
        uri_annotations = extract_pdf_uri_annotations(pdf_input)
    except Exception:
        uri_annotations = []
    try:
        raw_annots, raw_text = extract_pdf_annotations_and_text(pdf_input, extracted_text=extracted_text)
    except Exception:
        raw_annots, raw_text = [], str(extracted_text or "")

    # Deduplicate annotation URIs (ignore mailto:/tel:)
    annot_map: Dict[str, str] = {}
    annot_labels: Dict[str, str] = {}
    for entry in uri_annotations:
        uri = str(entry.get("uri") or "").strip()
        low = uri.lower()
        if not uri or low.startswith(("mailto:", "tel:", "#")):
            continue
        key = _canonical_comparison_key(uri)
        if key not in annot_map:
            annot_map[key] = _strip_trailing_punct(uri)
            annot_labels[key] = str(entry.get("display_text") or "").strip()
    for uri in raw_annots:
        low = uri.strip().lower()
        if low.startswith(("mailto:", "tel:", "#")):
            continue
        key = _canonical_comparison_key(uri)
        if key not in annot_map:
            annot_map[key] = _strip_trailing_punct(uri)
            annot_labels[key] = ""

    text_urls = extract_url_like_text(raw_text)

    clickable_links: List[Dict[str, Any]] = []
    plain_text_links: List[Dict[str, Any]] = []
    malformed_links: List[Dict[str, Any]] = []
    detected_types: Set[str] = set()

    # 1. Inspect annotation URIs
    for key, uri in annot_map.items():
        is_valid, link_type, err_reason, suggestion = validate_domain_and_url_syntax(uri)
        if is_valid:
            detected_types.add(link_type)
            clickable_links.append(
                {
                    "url": uri,
                    "link_type": link_type,
                    "is_clickable": True,
                    "display_text": annot_labels.get(key, ""),
                }
            )
        else:
            malformed_links.append(
                {
                    "url": uri,
                    "source": "annotation",
                    "link_type": link_type,
                    "reason": err_reason,
                    "suggestion": suggestion,
                }
            )

    # 2. Inspect URL-like text and check whether backed by a real PDF annotation
    for txt_url in text_urls:
        key = _canonical_comparison_key(txt_url)
        if key in annot_map:
            continue
        is_valid, link_type, err_reason, suggestion = validate_domain_and_url_syntax(txt_url)
        if not is_valid:
            malformed_links.append(
                {
                    "url": txt_url,
                    "source": "plain_text",
                    "link_type": link_type,
                    "reason": err_reason,
                    "suggestion": suggestion,
                }
            )
        else:
            detected_types.add(link_type)
            plain_text_links.append(
                {
                    "url": txt_url,
                    "link_type": link_type,
                    "is_clickable": False,
                    "suggestion": (
                        f"Make '{txt_url}' a clickable hyperlink before exporting to PDF so recruiters can open it directly."
                    ),
                }
            )

    has_github = "github" in detected_types
    has_linkedin = "linkedin" in detected_types
    missing_github = tech_role and not has_github
    missing_linkedin = tech_role and not has_linkedin

    missing_profiles: List[str] = []
    suggestions: List[str] = []
    if plain_text_links:
        suggestions.append(
            f"Convert {len(plain_text_links)} plain-text link(s) into clickable PDF hyperlinks rather than flat text or images."
        )
    if malformed_links:
        suggestions.append(
            f"Fix {len(malformed_links)} link(s) with malformed domains or incomplete profile paths."
        )
    if missing_github:
        missing_profiles.append("GitHub")
        suggestions.append("Add a clickable GitHub profile link (recommended for technical roles).")
    if missing_linkedin:
        missing_profiles.append("LinkedIn")
        suggestions.append("Add a clickable LinkedIn profile link (https://linkedin.com/in/<your-handle>).")

    has_issues = bool(plain_text_links or malformed_links or missing_profiles)
    if not has_issues:
        summary = "All detected resume links have valid domains and clickable PDF hyperlink annotations."
    else:
        parts = []
        if plain_text_links:
            parts.append(f"{len(plain_text_links)} plain-text URL(s) without clickable link annotations")
        if malformed_links:
            parts.append(f"{len(malformed_links)} malformed link(s)")
        if missing_profiles:
            parts.append(f"missing {', '.join(missing_profiles)} profile link(s)")
        summary = "PDF link check found: " + "; ".join(parts) + "."

    return {
        "has_issues": has_issues,
        "has_unlinked_urls": bool(plain_text_links),
        "has_malformed_links": bool(malformed_links),
        "annotation_links": list(annot_map.values()),
        "uri_annotations": uri_annotations,
        "text_urls": text_urls,
        "clickable_links": clickable_links,
        "plain_text_links": plain_text_links,
        "malformed_links": malformed_links,
        "has_github": has_github,
        "has_linkedin": has_linkedin,
        "missing_github": missing_github,
        "missing_linkedin": missing_linkedin,
        "missing_profiles": missing_profiles,
        "is_technical_role": tech_role,
        "suggestions": suggestions,
        "summary": summary,
        "network_calls_made": 0,
    }
