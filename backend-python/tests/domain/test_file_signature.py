import io
import zipfile

import pytest

from app.domain import file_signature
from app.domain.file_signature import DOCX_MIME, content_matches_mime_type


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


@pytest.mark.parametrize(
    "mime_type, content",
    [
        ("application/pdf", b"%PDF-1.7\n..."),
        ("application/pdf", b"\xef\xbb\xbf%PDF-1.4"),  # leading bytes before the header are legal
        ("image/png", b"\x89PNG\r\n\x1a\n...."),
        ("image/jpeg", b"\xff\xd8\xff\xe0...."),
        ("image/tiff", b"II*\x00...."),
        ("image/tiff", b"MM\x00*...."),
        ("image/webp", b"RIFF\x00\x00\x00\x00WEBPVP8 "),
    ],
)
def test_real_signatures_match(mime_type, content):
    assert content_matches_mime_type(mime_type, content)


@pytest.mark.parametrize("mime_type", ["application/pdf", "image/png", "image/jpeg", "image/tiff", "image/webp", DOCX_MIME, "text/html"])
def test_html_disguised_as_anything_is_rejected(mime_type):
    assert not content_matches_mime_type(mime_type, b"<html><script>alert(1)</script></html>")


def test_a_real_shaped_docx_matches_but_a_plain_zip_does_not():
    assert content_matches_mime_type(DOCX_MIME, _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<w/>"}))
    assert not content_matches_mime_type(DOCX_MIME, _zip({"readme.txt": b"hi"}))
    assert not content_matches_mime_type(DOCX_MIME, b"PK\x03\x04 truncated garbage")


def test_a_docx_zip_bomb_is_rejected(monkeypatch):
    monkeypatch.setattr(file_signature, "DOCX_MAX_UNCOMPRESSED_BYTES", 1000)
    bomb = _zip({"word/document.xml": b"0" * 5000})  # ~5 KB inflated from a few dozen bytes
    assert len(bomb) < 1000
    assert not content_matches_mime_type(DOCX_MIME, bomb)
