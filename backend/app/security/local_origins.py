"""Allow localhost, RFC1918, and .local origins; reject public third-party sites."""
from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from fastapi import HTTPException, Request

from app.config import settings

# CORSMiddleware takes a single regex. Keep it in one place with the Python check.
TRUSTED_ORIGIN_REGEX = (
    r"^https?://("
    r"localhost"
    r"|127\.0\.0\.1"
    r"|\[::1\]"
    r"|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}"
    r"|[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.local"
    r")(?::\d+)?$"
)


def is_trusted_host(host: str | None) -> bool:
    """True for loopback, RFC1918, and mDNS .local names."""
    if not host:
        return False
    hostname = host.strip().lower().rstrip(".")
    if hostname in {"localhost", "127.0.0.1", "::1", "[::1]"}:
        return True
    if (
        len(hostname) > len(".local")
        and hostname.endswith(".local")
        and not hostname.startswith(".")
    ):
        return True
    raw = hostname[1:-1] if hostname.startswith("[") and hostname.endswith("]") else hostname
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return False
    if address.is_loopback:
        return True
    if not isinstance(address, ipaddress.IPv4Address):
        return False
    return bool(
        address in ipaddress.ip_network("10.0.0.0/8")
        or address in ipaddress.ip_network("172.16.0.0/12")
        or address in ipaddress.ip_network("192.168.0.0/16")
    )


def is_trusted_origin(origin: str | None) -> bool:
    """True when Origin is the configured frontend, loopback, RFC1918, or .local."""
    if not origin or not origin.strip():
        return False
    origin = origin.strip()
    configured = (settings.frontend_origin or "").strip()
    if configured and origin == configured:
        return True
    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"}:
        return False
    if parsed.username or parsed.password:
        return False
    return is_trusted_host(parsed.hostname)


def reject_untrusted_origin(request: Request) -> None:
    """Reject browser writes from a public third-party Origin.

    Requests with no Origin (non-browser or same-machine tools) are allowed so
    the LAN stays directly usable without a token or allow-list setting.
    """
    origin = request.headers.get("origin")
    if origin and not is_trusted_origin(origin):
        raise HTTPException(status_code=403, detail="仅允许本机或局域网工作台访问")
