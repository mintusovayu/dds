"""Client-IP canonicalization at the supervisor trust boundary."""

from __future__ import annotations

import ipaddress
import os
from typing import Any


def _trusted_proxy_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    raw = os.environ.get("DDS_TRUSTED_PROXY_CIDRS", "127.0.0.1/32,::1/128")
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for item in raw.split(","):
        value = item.strip()
        if not value:
            continue
        try:
            networks.append(ipaddress.ip_network(value, strict=False))
        except ValueError:
            continue
    return networks


def canonical_client_ip(peer: str, headers: Any) -> str:
    """Compute the client IP, trusting X-Real-IP only from known proxies."""
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    trusted = any(peer_ip in network for network in _trusted_proxy_networks())
    if trusted:
        candidate = str(headers.get("X-Real-IP", "") or "").strip()
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            pass
    return str(peer_ip)


# Backward-compatible private alias used by existing callers/tests.
_canonical_client_ip = canonical_client_ip


def send_security_headers(handler: Any) -> None:
    """Emit security headers for supervisor-rendered responses."""
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Referrer-Policy", "same-origin")
    handler.send_header(
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'",
    )


def proxy_timeout_for(path: str) -> int:
    """Return a proxy timeout budget matching the worker operation."""
    if "/api/index/status" in path and "refresh=true" in path:
        return 620
    if "/api/database/health" in path:
        return 3000
    if any(
        marker in path
        for marker in (
            "/api/database/backup",
            "/api/database/restore",
            "/api/system/file-names-export",
            "/api/system/rb-doc-card/",
            "/api/system/tqr-registry/",
            "/archive",
        )
    ):
        return 620
    return 60


HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}
