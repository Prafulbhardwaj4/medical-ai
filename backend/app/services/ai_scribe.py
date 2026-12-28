"""Transcript -> structured note."""
import json

from app.services.llm import LLMError, chat
from app.services.scribe_prompts import PROMPTS

_TEXT = ("chief_complaint", "diagnosis", "advice", "followup", "nurse_instructions", "past_history",
         "current_medicines", "allergies", "red_flags", "referral")


def parse_reply(content: str) -> dict:
    """Models sometimes wrap the JSON in fences or a sentence. Missing keys become empty."""
    start, end = content.find("{"), content.rfind("}")
    try:
        data = json.loads(content[start:end + 1])
    except ValueError:
        raise LLMError("The model returned invalid JSON") from None
    if not isinstance(data, dict):
        raise LLMError("The model returned invalid JSON")
    for key in _TEXT:
        data[key] = data.get(key) or ""
    data["vitals"] = {k: str((data.get("vitals") or {}).get(k) or "") for k in ("bp", "temperature", "pulse", "weight", "spo2")}
    for key in ("tests", "medicines"):
        data[key] = data.get(key) or []
    for med in data["medicines"]:
        if isinstance(med, dict):
            for key in ("name", "brand_name", "dosage", "frequency", "duration"):
                med[key] = str(med.get(key) or "")
    return data


async def structure_transcript(transcript: str, patient_history: str = "", mode: str = "consultation") -> dict:
    user = f"Transcript:\n{transcript}"
    if patient_history:
        user = f"Patient record (context only):\n{patient_history}\n\n{user}"
    return parse_reply(await chat(PROMPTS.get(mode, PROMPTS["consultation"]), user))