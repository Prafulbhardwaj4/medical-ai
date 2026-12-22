"""Streams a PDF that was built in memory. Nothing is saved anywhere."""
import io

from fastapi.responses import StreamingResponse


def pdf_response(data: bytes, filename: str, inline: bool = True) -> StreamingResponse:
    safe = "".join(ch for ch in (filename or "document.pdf") if ch.isalnum() or ch in "._-") or "document.pdf"
    return StreamingResponse(
        io.BytesIO(data), media_type="application/pdf",
        headers={"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{safe}"', "Cache-Control": "no-store"},
    )