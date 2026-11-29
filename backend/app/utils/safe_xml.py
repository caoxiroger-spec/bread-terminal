"""Safe XML parsing with size limits and entity-expansion guards."""
from __future__ import annotations

from xml.etree import ElementTree as ET

# Untrusted external RSS/Atom and similar payloads.
UNTRUSTED_MAX_BYTES = 5 * 1024 * 1024
# Local workbook parts such as sheet XML and sharedStrings.
WORKBOOK_MAX_BYTES = 50 * 1024 * 1024

_FORBIDDEN_MARKERS = (b"<!DOCTYPE", b"<!ENTITY")


class UnsafeXmlError(ValueError):
    """Raised when XML is oversized or contains forbidden DTD/entity markup."""


def _as_bytes(data: str | bytes) -> bytes:
    if isinstance(data, bytes):
        return data
    if isinstance(data, str):
        return data.encode("utf-8")
    raise TypeError(f"XML payload must be str or bytes, got {type(data).__name__}")


def validate_bytes(data: str | bytes, max_bytes: int = UNTRUSTED_MAX_BYTES) -> bytes:
    """Reject oversized payloads and forbidden DTD/entity markup."""
    raw = _as_bytes(data)
    if max_bytes <= 0:
        raise UnsafeXmlError("XML size limit must be positive")
    if len(raw) > max_bytes:
        raise UnsafeXmlError(
            f"XML payload exceeds the {max_bytes} byte size limit"
        )
    if any(marker in raw.upper() for marker in _FORBIDDEN_MARKERS):
        raise UnsafeXmlError("XML payload contains a forbidden DOCTYPE or ENTITY")
    return raw


def fromstring(data: str | bytes, max_bytes: int = UNTRUSTED_MAX_BYTES) -> ET.Element:
    validate_bytes(data, max_bytes=max_bytes)
    return ET.fromstring(data)


def fromstring_workbook(data: str | bytes) -> ET.Element:
    """Parse local workbook XML with the relaxed size limit."""
    return fromstring(data, max_bytes=WORKBOOK_MAX_BYTES)
