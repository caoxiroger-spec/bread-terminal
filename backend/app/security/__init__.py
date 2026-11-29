"""Shared request-origin helpers for local and LAN access."""
from app.security.local_origins import (
    TRUSTED_ORIGIN_REGEX,
    is_trusted_origin,
    reject_untrusted_origin,
)

__all__ = [
    "TRUSTED_ORIGIN_REGEX",
    "is_trusted_origin",
    "reject_untrusted_origin",
]
