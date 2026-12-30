"""A hard ceiling on every JSON request body, on top of per-field checks and MAX_BODY_BYTES."""
from fastapi import HTTPException
from starlette.requests import HTTPConnection

MAX_STRING = 800_000   # above the largest real value: the hospital logo data URL (700,000)
MAX_ITEMS = 5_000
MAX_DEPTH = 12


def _check(value, depth=0) -> None:
    if depth > MAX_DEPTH:
        raise HTTPException(status_code=422, detail="That request is nested too deeply.")
    if isinstance(value, str):
        if len(value) > MAX_STRING:
            raise HTTPException(status_code=422, detail="One of the fields is too long.")
    elif isinstance(value, (list, dict)):
        if len(value) > MAX_ITEMS:
            raise HTTPException(status_code=422, detail="That request has too many items.")
        for item in (value.values() if isinstance(value, dict) else value):
            _check(item, depth + 1)


async def enforce_input_limits(conn: HTTPConnection) -> None:
    # HTTPConnection, not Request: this also runs for websocket routes, which are skipped.
    if conn.scope["type"] != "http" or "json" not in conn.headers.get("content-type", ""):
        return
    try:
        data = await conn.json()  # cached by Starlette, so the body is not read twice
    except (ValueError, RecursionError):
        return  # FastAPI reports malformed JSON itself
    _check(data)