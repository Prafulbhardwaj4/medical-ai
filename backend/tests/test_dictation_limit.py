"""The 2-minute dictation: cap, per-second billing, and nothing else cutting a long take short."""
import asyncio
import json
import time
from datetime import datetime

from app.routers import consultations as cons
from app.services import sarvam_stream
from app.utils import credit_engine as ce
from test_credit_engine import _hospital
from test_phase3_ws_ticket import env, _world, _ticket  # noqa: F401  (env is a fixture)


def test_full_two_minute_dictation_costs_ten_credits(db, make_hospital):
    start = datetime(2026, 12, 1, 9, 0)
    h = _hospital(db, make_hospital, "clinic", "dictation", 1, start)
    r = ce.bill_seconds(db, h, ce.DICTATION_CAP_SECONDS, now=start)
    assert r["units"] == 10 * 60            # 120 s x 5 units per second


def test_speech_socket_is_kept_alive_while_no_audio_arrives(monkeypatch):
    sent = []

    class FakeSarvam:
        def __init__(self):
            self.closed = asyncio.Event()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def send(self, data):
            sent.append(json.loads(data))

        async def close(self):
            self.closed.set()

        def __aiter__(self):
            return self

        async def __anext__(self):
            await self.closed.wait()
            raise StopAsyncIteration

    monkeypatch.setattr(sarvam_stream.websockets, "connect", lambda *a, **k: FakeSarvam())
    monkeypatch.setattr(sarvam_stream, "KEEP_ALIVE_SECONDS", 0.05)

    async def scenario():
        audio, text = asyncio.Queue(), asyncio.Queue()
        task = asyncio.create_task(sarvam_stream.stream_transcribe(audio, text))
        await asyncio.sleep(0.3)
        await audio.put(None)
        await asyncio.wait_for(task, timeout=6)  # closing now waits for the last words

    asyncio.run(scenario())
    assert len(sent) >= 3


def test_long_unbroken_speech_does_not_end_the_take(monkeypatch, env):  # noqa: F811
    db, state, client = env

    async def _stream(audio_q, transcript_q):
        await asyncio.sleep(0.8)            # no text yet: the speaker has not paused
        await transcript_q.put({"type": "transcript", "text": "late words"})
        while await audio_q.get() is not None:
            pass
        await transcript_q.put({"type": "end"})

    monkeypatch.setattr(cons, "stream_transcribe", _stream)
    monkeypatch.setattr(cons, "SILENCE_LIMIT_SECONDS", 0.3)
    h, users, p = _world(db)
    ticket = _ticket(client, state, users, p)
    with client.websocket_connect(f"/consultations/ws/transcribe/{p.id}?ticket={ticket}") as ws:
        for _ in range(12):
            ws.send_bytes(bytes(320))
            time.sleep(0.1)
        msg = ws.receive_json()
        assert msg["type"] == "transcript" and msg["text"] == "late words"
        ws.send_json({"type": "stop"})