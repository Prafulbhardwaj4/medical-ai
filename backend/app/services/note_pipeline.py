"""The code path between the model's reply and the doctor's screen. The endpoint and the evaluation share it."""
from app.utils import guardrails
from app.utils.note_fields import clean_structured
from app.utils.patient_context import reconcile


def process(reply: dict, ctx: dict, said: str):
    note = clean_structured(reply)
    note["medicines"] = reconcile(note["medicines"], ctx, said)
    note["tests"] = list(note.get("tests") or []) + list(note.pop("imaging", None) or [])
    return note, guardrails.apply(note, said, ctx["aliases"])