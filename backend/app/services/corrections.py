"""What the doctor changed after the AI note. No patient or visit id, so real mistakes can become test cases."""
import json

from app.models.consultation import AICorrection
from app.utils.sensitive_tests import is_sensitive_test
from app.utils.transcript_mask import mask_identifiers

TEXT = ("chief_complaint", "diagnosis", "advice", "followup", "past_history", "current_medicines",
        "allergies", "red_flags", "referral", "nurse_instructions")
MED_KEYS = ("name", "dosage", "frequency", "duration", "action")


def _loads(text) -> list:
    try:
        return json.loads(text or "[]")
    except ValueError:
        return []


def _view(consultation) -> dict:
    out = {f: (getattr(consultation, f) or "").strip() for f in TEXT}
    out["medicines"] = sorted(" | ".join(str(m.get(k) or ("NEW" if k == "action" else "")) for k in MED_KEYS)
                              for m in _loads(consultation.medicines) if isinstance(m, dict))
    out["tests"] = sorted(str(t) for t in _loads(consultation.tests))
    return out


def snapshot(consultation) -> str:
    return json.dumps(_view(consultation), ensure_ascii=False)


def _safe(value: str, name: str, phone: str) -> str:
    """A sensitive test name (HIV) never enters the log."""
    return "[withheld]" if is_sensitive_test(None, value) else mask_identifiers(value, name, phone)


def log_changes(db, consultation, hospital_id: int, mode: str, name: str, phone: str):
    """Call at approval; the caller commits. The snapshot is cleared either way."""
    if not consultation.ai_note:
        return
    before, after = json.loads(consultation.ai_note), _view(consultation)
    for field, new in after.items():
        old = before.get(field)
        if old != new:
            as_text = lambda v: "\n".join(v) if isinstance(v, list) else (v or "")
            db.add(AICorrection(hospital_id=hospital_id, mode=mode, field=field,
                                ai_value=_safe(as_text(old), name, phone),
                                doctor_value=_safe(as_text(new), name, phone)))
    consultation.ai_note = None