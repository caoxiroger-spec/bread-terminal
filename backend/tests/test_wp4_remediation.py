"""WP4 regressions: safe XML parsing size limits and entity guards."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.services.stock_news_service import parse_feed
from app.utils import safe_xml


def test_fromstring_parses_ordinary_xml():
    root = safe_xml.fromstring("<rss><channel><item><title>ok</title></item></channel></rss>")
    assert root.find("./channel/item/title").text == "ok"


def test_fromstring_accepts_bytes():
    root = safe_xml.fromstring(b"<root attr='1'>value</root>")
    assert root.tag == "root"
    assert root.text == "value"


def test_fromstring_rejects_oversized_payload():
    payload = "<root>" + ("a" * 80) + "</root>"
    with pytest.raises(safe_xml.UnsafeXmlError, match="size limit"):
        safe_xml.fromstring(payload, max_bytes=16)


def test_untrusted_limit_rejects_payload_allowed_for_workbooks():
    padding = "a" * (safe_xml.UNTRUSTED_MAX_BYTES - len("<root></root>") + 1)
    payload = f"<root>{padding}</root>"
    assert len(payload.encode("utf-8")) == safe_xml.UNTRUSTED_MAX_BYTES + 1
    with pytest.raises(safe_xml.UnsafeXmlError, match="size limit"):
        safe_xml.fromstring(payload)
    root = safe_xml.fromstring_workbook(payload)
    assert root.tag == "root"
    assert len(root.text or "") == len(padding)


@pytest.mark.parametrize(
    "payload",
    [
        '<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        "<rss><channel/></rss>",
        "<rss><channel><item><!ENTITY hidden SYSTEM 'file:///etc/passwd'></item></channel></rss>",
        b"<?xml version='1.0'?><!doctype note [<!entity xxe SYSTEM 'file:///etc/passwd'>]>"
        b"<note>&xxe;</note>",
    ],
)
def test_fromstring_rejects_doctype_and_entity(payload):
    with pytest.raises(safe_xml.UnsafeXmlError, match="DOCTYPE or ENTITY"):
        safe_xml.fromstring(payload)


def test_parse_feed_rejects_entity_expansion():
    raw = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE rss [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        b"<rss><channel><item><title>&xxe;</title>"
        b"<link>https://example.com</link>"
        b"<pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate>"
        b"</item></channel></rss>"
    )
    with pytest.raises(safe_xml.UnsafeXmlError, match="DOCTYPE or ENTITY"):
        parse_feed(raw, "google", "NVDA", datetime.now(timezone.utc), 7)

def test_validate_bytes_accepts_raw_payload_and_rejects_entity():
    raw = b"<root>ok</root>"
    assert safe_xml.validate_bytes(raw) == raw
    assert safe_xml.validate_bytes(raw, max_bytes=safe_xml.WORKBOOK_MAX_BYTES) == raw
    entity = (
        b"<?xml version='1.0'?>"
        b"<!DOCTYPE note [<!ENTITY xxe SYSTEM 'file:///etc/passwd'>]>"
        b"<note>&xxe;</note>"
    )
    with pytest.raises(safe_xml.UnsafeXmlError, match="DOCTYPE or ENTITY"):
        safe_xml.validate_bytes(entity, max_bytes=safe_xml.WORKBOOK_MAX_BYTES)


def test_validate_bytes_rejects_oversized_workbook_part():
    payload = b"<root>" + (b"a" * 80) + b"</root>"
    with pytest.raises(safe_xml.UnsafeXmlError, match="size limit"):
        safe_xml.validate_bytes(payload, max_bytes=16)
