"""Compare both speech-to-text modes on your own recordings. Calls the paid APIs.

    python scripts/compare_stt.py [--mode dictation|consultation] a.wav b.wav

Files must be 16 kHz mono 16-bit WAV:  ffmpeg -i in.mp3 -ar 16000 -ac 1 -sample_fmt s16 out.wav
Output holds patient words: it is printed only, never saved. Do not paste it anywhere."""
import argparse
import asyncio
import difflib
import json
import os
import sys
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def transcribe(path: str, translate: bool) -> str:
    from app.services.sarvam_stream import stream_transcribe
    audio, text = asyncio.Queue(), asyncio.Queue()
    task = asyncio.create_task(stream_transcribe(audio, text, translate=translate))
    with wave.open(path) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
            raise SystemExit(f"{path}: not 16 kHz mono 16-bit WAV")
        while chunk := w.readframes(4096):
            await audio.put(chunk)
            await asyncio.sleep(0.25)  # real time, like a live recording
    await audio.put(None)
    parts = []
    while (item := await text.get())["type"] != "end":
        if item["type"] == "error":
            raise SystemExit(f"Speech-to-text failed: {item['message']}")
        parts.append(item["text"])
    await task
    return " ".join(parts)


async def main():
    from app.services.ai_scribe import structure_transcript
    args = argparse.ArgumentParser()
    args.add_argument("files", nargs="+")
    args.add_argument("--mode", default="consultation", choices=["dictation", "consultation"])
    args = args.parse_args()
    for path in args.files:
        results = {}
        for label, translate in (("translate", True), ("transcribe", False)):
            said = await transcribe(path, translate)
            results[label] = (said, await structure_transcript(said, mode=args.mode) if said else {})
            print(f"\n== {path} [{label}] ==\n{said}\n{json.dumps(results[label][1], ensure_ascii=False, indent=2)}")
        a, b = (results[k][0].lower().split() for k in ("translate", "transcribe"))
        print(f"\n== {path}: word differences (translate -> transcribe) ==")
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
            if tag != "equal":
                print(f"  {tag}: {' '.join(a[i1:i2])!r} -> {' '.join(b[j1:j2])!r}")


if __name__ == "__main__":
    asyncio.run(main())