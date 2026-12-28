"""The AI note's extra fields: medicine actions, and what reaches the patient record on the doctor's approval."""
import re

TEXT_FIELDS = ("past_history", "current_medicines", "allergies", "red_flags", "referral")
_NO_ALLERGY = {"", "none", "nil", "no", "no known", "no known drug", "no drug", "nka", "nkda", "not known"}


def normalize_action(value) -> str:
    v = str(value or "").upper()
    for action, words in (("STOP", ("STOP", "DISCONT", "HOLD", "WITHHOLD")), ("CONTINUE", ("CONTIN",)),
                          ("REPLACE", ("REPLAC", "SWITCH")), ("CHANGE DOSE", ("CHANGE", "INCREAS", "DECREAS", "REDUC"))):
        if any(w in v for w in words):
            return action
    return "NEW"


def as_text(value) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(as_text(v) for v in value if v)
    return str(value or "").strip()


def clean_structured(data) -> dict:
    """Makes the model's reply predictable before anything is stored."""
    out = dict(data) if isinstance(data, dict) else {}
    for key in TEXT_FIELDS:
        out[key] = as_text(out.get(key))
    out["medicines"] = [{**m, "action": normalize_action(m.get("action")), "replaces": as_text(m.get("replaces"))}
                        for m in (out.get("medicines") or []) if isinstance(m, dict)]
    return out


def active(medicines) -> list:
    """What the patient should be taking: everything except STOP."""
    return [m for m in medicines if isinstance(m, dict) and normalize_action(m.get("action")) != "STOP"]


def dispensable(medicines) -> list:
    """Lines the pharmacy gets an order for. A plain "continue" with no duration is not a new supply."""
    return [m for m in active(medicines)
            if normalize_action(m.get("action")) != "CONTINUE" or m.get("duration_days") or m.get("duration")]


def stopped_names(medicines) -> list:
    names = []
    for m in medicines:
        if not isinstance(m, dict):
            continue
        action = normalize_action(m.get("action"))
        name = m.get("name") if action == "STOP" else m.get("replaces") if action == "REPLACE" else ""
        if name and str(name).strip():
            names.append(str(name).strip())
    return list({n.lower(): n for n in names}.values())


def action_note(m) -> str:
    action = normalize_action(m.get("action"))
    if action == "REPLACE" and m.get("replaces"):
        return f"Replaces {m['replaces']}"
    return {"CONTINUE": "Continue", "CHANGE DOSE": "Dose changed", "REPLACE": "Replacement", "STOP": "STOP"}.get(action, "")


def for_patient(medicines) -> list:
    """Medicine lines as the patient reads them: a stopped drug can never look like one to take."""
    medicines = [m for m in medicines if isinstance(m, dict)]
    out = []
    for m in active(medicines):
        note = action_note(m)
        out.append({**m, "name": f"{m.get('name', '')} ({note})" if note else m.get("name", "")})
    out += [{"name": f"STOP {n}", "frequency": "Do not take this any more"} for n in stopped_names(medicines)]
    return out


def allergy_list(text) -> list:
    out = []
    for part in re.split(r"[,;\n]|\band\b", str(text or ""), flags=re.IGNORECASE):
        name = re.sub(r"\b(allergic to|allergy to|allergies|allergy)\b", "", part, flags=re.IGNORECASE).strip(" .:-")
        if name.lower() not in _NO_ALLERGY:
            out.append(name)
    return out


def _merge(old, new, splitter) -> list:
    seen = {}
    for part in re.split(splitter, f"{old or ''}\n{new or ''}"):
        if part.strip():
            seen.setdefault(part.strip().lower(), part.strip())
    return list(seen.values())


def apply_to_patient(db, consultation, doctor):
    """Call only when the doctor approves the note. Adds to the record; the caller commits."""
    import json
    from app.models.patient import Patient
    from app.models.patient_allergy import PatientAllergy
    patient = db.query(Patient).filter(Patient.id == consultation.patient_id,
                                       Patient.hospital_id == doctor.hospital_id).first()
    if not patient:
        return
    history = _merge(patient.past_history, consultation.past_history, r"[;\n]")
    patient.past_history = "\n".join(history) or None
    stopped = [n.lower() for n in stopped_names(json.loads(consultation.medicines or "[]"))]
    current = _merge(patient.current_medicines, consultation.current_medicines, r"[,;\n]")
    patient.current_medicines = "\n".join(
        c for c in current if not any(re.search(rf"\b{re.escape(s)}\b", c.lower()) for s in stopped)) or None
    known = {(a.allergen or "").strip().lower() for a in db.query(PatientAllergy).filter(
        PatientAllergy.patient_id == patient.id, PatientAllergy.is_active == True)}  # noqa: E712
    for name in allergy_list(consultation.allergies):
        if name.lower() not in known:
            known.add(name.lower())
            db.add(PatientAllergy(patient_id=patient.id, hospital_id=patient.hospital_id,
                                  allergen=name, noted_by=doctor.id))