"""Outbound HTTP(S) SSRF guard for webhook and careers-page fetchers (#2769)."""

from __future__ import annotations

import ipaddress
import socket
import urllib.parse


class OutboundFetchBlockedError(ValueError):
    """Raised when an outbound URL violates HTTPS or public-IP SSRF rules."""


def validate_outbound_url(raw_url: str, *, require_https: bool = True) -> str:
    """Validates `raw_url` scheme and verifies DNS resolves strictly to public IPs."""
    url = str(raw_url or "").strip()
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    if require_https and scheme != "https":
        raise OutboundFetchBlockedError(f"Only HTTPS outbound URLs are allowed (got '{scheme}').")
    if scheme not in ("http", "https"):
        raise OutboundFetchBlockedError(f"Unsupported outbound scheme: '{scheme}'.")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise OutboundFetchBlockedError("Outbound URL is missing a valid hostname.")

    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise OutboundFetchBlockedError(f"DNS resolution failed for '{host}': {exc}") from exc

    for info in infos:
        ip_obj = ipaddress.ip_address(info[4][0])
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise OutboundFetchBlockedError(f"Blocked non-public IP {ip_obj} for host '{host}'.")
    return url
