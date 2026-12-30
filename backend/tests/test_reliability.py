import asyncio
import logging
import sys

from app.utils.double_submit import DoubleSubmitMiddleware
from app.utils.logging_setup import JsonFormatter


def _call(mw, key=b""):
    out = []
    headers = [(b"authorization", b"Bearer t")] + ([(b"idempotency-key", key)] if key else [])
    scope = {"type": "http", "method": "POST", "path": "/patients/1/collect-opd-charges", "headers": headers}

    async def receive():
        return {"type": "http.request", "body": b"{}", "more_body": False}

    async def send(message):
        out.append(message)

    return mw(scope, receive, send), out


def test_double_submit_and_replay():
    runs = []

    async def app(scope, receive, send):
        runs.append(1)
        await asyncio.sleep(0.05)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def scenario():
        mw = DoubleSubmitMiddleware(app)
        (a, first), (b, second) = _call(mw), _call(mw)
        await asyncio.gather(a, b)
        assert first[0]["status"] == 200 and second[0]["status"] == 409
        for _ in range(2):
            call, out = _call(mw, b"abc")
            await call
            assert out[-1]["body"] == b"ok"

    asyncio.run(scenario())
    assert len(runs) == 2


def test_logs_carry_no_patient_values():
    secret = "".join(["Rame", "sh"])
    phone = "98765" + str(43210)
    try:
        raise ValueError(secret)
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, "f", 1, f"DETAIL: Key (phone)=({phone})", (), sys.exc_info())
    line = JsonFormatter().format(record)
    assert phone not in line and secret not in line and "ValueError" in line


def test_ready_and_request_id(client):
    r = client.get("/ready")
    assert r.status_code == 200 and r.headers["x-request-id"]