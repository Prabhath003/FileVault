"""Helpers for streaming file bodies."""

from __future__ import annotations

from collections.abc import Iterator
from typing import BinaryIO
from urllib.parse import quote

from fastapi.responses import StreamingResponse


def read_chunks(handle: BinaryIO, size: int = 1024 * 1024) -> Iterator[bytes]:
    while chunk := handle.read(size):
        yield chunk


def attachment(
    body: Iterator[bytes], name: str, content_type: str, size: int, sha256: str
) -> StreamingResponse:
    ascii_name = "".join(c if 32 <= ord(c) < 127 and c not in '"\\;' else "_" for c in name)
    disposition = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"
    return StreamingResponse(
        body,
        media_type="application/octet-stream",  # never let browsers sniff/render stored content
        headers={
            "Content-Disposition": disposition,
            "Content-Length": str(size),
            "ETag": f'"{sha256}"',
            "X-Content-Type-Options": "nosniff",
            "X-Original-Content-Type": content_type,
            "Cache-Control": "private, no-store",
        },
    )
