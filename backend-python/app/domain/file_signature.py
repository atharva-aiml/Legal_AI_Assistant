"""REQ-003 enforced on the bytes, not just the label: the upload's MIME type
comes from the browser (client-controlled), so the content must actually be
what it claims before it's stored, parsed, or served back for download."""

import io
import zipfile

# A DOCX is a zip; a small one can inflate to gigabytes (a "zip bomb") inside
# python-docx. Real 60-page legal DOCX fixtures inflate to a few MB.
DOCX_MAX_UNCOMPRESSED_BYTES = 300 * 1024 * 1024
DOCX_MAX_ENTRIES = 10_000

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def content_matches_mime_type(mime_type: str, content: bytes) -> bool:
    if mime_type == "application/pdf":
        # The PDF spec tolerates leading bytes before the header; readers look in the first 1 KB.
        return b"%PDF" in content[:1024]
    if mime_type == "image/png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    if mime_type == "image/jpeg":
        return content.startswith(b"\xff\xd8\xff")
    if mime_type == "image/tiff":
        return content.startswith((b"II*\x00", b"MM\x00*"))
    if mime_type == "image/webp":
        return content[:4] == b"RIFF" and content[8:12] == b"WEBP"
    if mime_type == DOCX_MIME:
        return _is_safe_docx(content)
    return False


def _is_safe_docx(content: bytes) -> bool:
    if not content.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, ValueError, OSError):
        return False
    if len(entries) > DOCX_MAX_ENTRIES:
        return False
    if sum(e.file_size for e in entries) > DOCX_MAX_UNCOMPRESSED_BYTES:
        return False
    return any(e.filename == "word/document.xml" for e in entries)
