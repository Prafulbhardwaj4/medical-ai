import asyncio
import base64
import json
import websockets
from urllib.parse import urlencode
from app.config import settings
from app.utils.breaker import SARVAM

SARVAM_STT_BASE = "wss://api.sarvam.ai/speech-to-text/ws"
SARVAM_TRANSLATE_BASE = "wss://api.sarvam.ai/speech-to-text-translate/ws"
KEEP_ALIVE_SECONDS = 20               # Sarvam closes a socket after 60 s without audio (for example a long pause)
SILENCE_CHUNK = bytes(8192)           # about a quarter second of silence, same shape as a browser chunk
FLUSH_QUIET_AFTER_TEXT = 1.0          # seconds of quiet that end the wait once the flushed text arrived
FLUSH_QUIET_NO_TEXT = 3.0             # nothing came back: there was nothing left to flush
FLUSH_MAX_SECONDS = 8.0


async def _wait_for_tail(state: dict):
    """After a flush, give Sarvam time to send the last words before the socket is closed."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    while not state["done"]:
        now = loop.time()
        got = state["last"] > start
        quiet = now - (state["last"] if got else start)
        if quiet >= (FLUSH_QUIET_AFTER_TEXT if got else FLUSH_QUIET_NO_TEXT) or now - start >= FLUSH_MAX_SECONDS:
            return
        await asyncio.sleep(0.05)

async def stream_transcribe(
    audio_queue: asyncio.Queue,
    transcript_queue: asyncio.Queue,
    language_code: str = "unknown",
    translate: bool = True,
):
    params = {
        "model": "saaras:v3",
        "language-code": language_code,
        "sample_rate": 16000,
        "input_audio_codec": "wav",
        "flush_signal": "true",
    }
    if translate:
        base_url = SARVAM_TRANSLATE_BASE
    else:
        params["mode"] = "transcribe"
        base_url = SARVAM_STT_BASE

    url = f"{base_url}?{urlencode(params)}"
    headers = {"api-subscription-key": settings.SARVAM_API_KEY}

    connected = False
    try:
        if SARVAM.is_open():
            raise RuntimeError("The speech service is temporarily unavailable. Please try again in a minute.")
        async with websockets.connect(
            url,
            open_timeout=10,
            additional_headers=headers,
            ping_interval=None,
            close_timeout=10,
            max_size=10 * 1024 * 1024
        ) as ws:
            connected = True
            SARVAM.success()
            state = {"last": 0.0, "done": False}

            async def send_audio():
                while True:
                    try:
                        chunk = await asyncio.wait_for(audio_queue.get(), timeout=KEEP_ALIVE_SECONDS)
                    except asyncio.TimeoutError:
                        chunk = SILENCE_CHUNK
                    if chunk is None:
                        try:
                            await ws.send(json.dumps({"type": "flush"}))
                            await _wait_for_tail(state)
                        except Exception:
                            pass
                        try:
                            await ws.close()
                        except Exception:
                            pass
                        break
                    try:
                        payload = {
                            "audio": {
                                "data": base64.b64encode(chunk).decode(),
                                "sample_rate": 16000,
                                "encoding": "audio/wav",
                            }
                        }
                        await ws.send(json.dumps(payload))
                    except Exception:
                        break

            async def receive_transcript():
                try:
                    async for message in ws:
                        try:
                            data = json.loads(message)
                            if data.get("type") == "data":
                                inner = data.get("data", {})
                                text = inner.get("transcript", "")
                                if text:
                                    state["last"] = asyncio.get_running_loop().time()
                                    await transcript_queue.put({
                                        "type": "transcript",
                                        "text": text,
                                    })
                        except Exception:
                            continue
                except Exception:
                    pass
                finally:
                    state["done"] = True

            await asyncio.gather(send_audio(), receive_transcript())

    except websockets.exceptions.ConnectionClosedError as e:
        await transcript_queue.put({"type": "error", "message": f"Connection closed: code={e.code} reason={e.reason}"})
    except Exception as e:
        if not connected and not SARVAM.is_open():
            SARVAM.failure()
        await transcript_queue.put({"type": "error", "message": str(e)})
    finally:
        await transcript_queue.put({"type": "end"})