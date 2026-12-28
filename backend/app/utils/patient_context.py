"""What the record already knows about a patient, and how the AI note is reconciled with it (code, not AI)."""
import json
import re
from datetime import timedelta

from app.utils.note_fields import active, normalize_action, stopped_names
from app.utils.timezone import now_ist_naive

_STRENGTH = r"(\d+(?:\.\d+)?)\s*(mg|mcg|g|ml|iu|%)"
_REPEAT = re.compile(
    r"\b(?:same|previous|earlier)\s+(?:\w+\s+){0,2}?(?:medicines?|medications?|prescription|treatment|dawai?|davai?)\b"
    r"|\brepeat\s+(?:the\s+|all\s+)?(?:same\b|medicines?|medications?|prescription)"
    r"|\b(?:wahi|vahi|wohi|pehle wali|purani)\s+(?:dawai?|davai?|medicines?)\b", re.IGNORECASE)
_NEGATED = re.compile(r"(?:\bnot|n't|\bstop|\bmat)\s+(?:\w+\s+){0,3}$", re.IGNORECASE)


def _flat(text) -> str:
    return re.sub(r"[^a-z0-9+]", "", str(text or "").lower())


def drug_aliases(db, hospital_id) -> dict:
    """brand key -> generic key, from the hospital's own drug list."""
    from app.models.hospital_medicine import HospitalMedicine
    out = {}
    for r in db.query(HospitalMedicine).filter(HospitalMedicine.hospital_id == hospital_id,
                                               HospitalMedicine.is_active == True):  # noqa: E712
        for brand in [r.brand_name, *(r.brand_names or "").split(",")]:
            if _flat(brand) and _flat(r.generic_name):
                out[_flat(brand)] = _flat(r.generic_name)
    from app.models.master_medicine import MasterMedicine
    for r in db.query(MasterMedicine).filter(MasterMedicine.is_active == True,  # noqa: E712
                                             MasterMedicine.brand_names != None):  # noqa: E711
        for brand in r.brand_names.split(";"):
            if _flat(brand):
                out.setdefault(_flat(brand), _flat(r.generic_name))
    return out


def drug_keys(med: dict, aliases: dict) -> set:
    keys = set()
    for text in (med.get("name"), med.get("brand_name")):
        k = _flat(re.sub(r"\s*\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|%)?(?![a-z0-9]).*$", "", str(text or ""), flags=re.IGNORECASE))
        if k:
            keys.add(aliases.get(k, k))
    return keys


def _days(med: dict):
    if med.get("duration_days"):
        return int(med["duration_days"])
    m = re.search(r"(\d+)\s*(day|week|month)", str(med.get("duration") or ""), re.IGNORECASE)
    return int(m.group(1)) * {"day": 1, "week": 7, "month": 30}[m.group(2).lower()] if m else None


def _loads(text) -> list:
    try:
        value = json.loads(text or "[]")
        return value if isinstance(value, list) else []
    except ValueError:
        return []


def build_context(db, consultation, patient, hospital_id) -> dict:
    from app.models.consultation import Consultation
    from app.models.patient_allergy import PatientAllergy
    from app.models.test_order import TestOrder
    aliases = drug_aliases(db, hospital_id)
    now = now_ist_naive()
    visits = db.query(Consultation).filter(
        Consultation.patient_id == patient.id, Consultation.id != consultation.id,
        Consultation.token_number != None, Consultation.is_voided == False,  # noqa: E711,E712
    ).order_by(Consultation.created_at.desc()).limit(5).all()

    current, decided, last_meds = [], set(), []
    for index, visit in enumerate(visits):  # newest first: the latest word on a drug wins
        lines = [m for m in _loads(visit.medicines) if isinstance(m, dict)]
        if index == 0:
            last_meds = active(lines)
        for name in stopped_names(lines):
            decided |= drug_keys({"name": name}, aliases)
        for m in active(lines):
            keys = drug_keys(m, aliases)
            if not keys or keys & decided:
                continue
            decided |= keys
            days = _days(m)
            if days is None or visit.created_at + timedelta(days=days) >= now:
                current.append({**m, "since": visit.created_at.strftime("%d %b %Y")})
    for line in re.split(r"[\n;,]", patient.current_medicines or ""):
        m = {"name": line.strip(), "dosage": ""}
        strength = re.search(_STRENGTH, line, re.IGNORECASE)
        if strength:
            m = {"name": line[:strength.start()].strip(), "dosage": strength.group(0)}
        keys = drug_keys(m, aliases)
        if keys and not keys & decided:
            decided |= keys
            current.append({**m, "since": "patient record"})

    since = now - timedelta(days=30)
    tests = [(o.test_name, o.created_at) for o in db.query(TestOrder).filter(
        TestOrder.patient_id == patient.id, TestOrder.hospital_id == hospital_id, TestOrder.created_at >= since)]
    tests += [(t, v.created_at) for v in visits if v.created_at >= since for t in _loads(v.tests) if isinstance(t, str)]
    allergies = [a.allergen for a in db.query(PatientAllergy).filter(
        PatientAllergy.patient_id == patient.id, PatientAllergy.is_active == True)]  # noqa: E712
    return {"allergies": allergies, "history": patient.past_history or "", "current": current,
            "last_visit": last_meds, "tests": tests, "aliases": aliases}


def context_for_ai(ctx: dict) -> str:
    """Compact, and only what helps read the dictation. No past tests or diagnoses: the AI copied those."""
    lines = []
    if ctx["allergies"]:
        lines.append("Allergies: " + ", ".join(ctx["allergies"]))
    if ctx["history"]:
        lines.append("History: " + "; ".join(ctx["history"].splitlines())[:400])
    if ctx["current"]:
        lines.append("Current medicines: " + "; ".join(
            " ".join(filter(None, (m.get("name"), m.get("dosage"), m.get("frequency")))) for m in ctx["current"][:15]))
    return "\n".join(lines)


def asks_to_repeat(transcript: str) -> bool:
    return any(not _NEGATED.search(transcript[:m.start()]) for m in _REPEAT.finditer(transcript or ""))


def _spoken(med: dict, transcript_flat: str, aliases: dict) -> bool:
    keys = drug_keys(med, aliases)
    keys |= {brand for brand, generic in aliases.items() if generic in keys}
    return any(k in transcript_flat for k in keys)


def reconcile(medicines: list, ctx: dict, transcript: str) -> list:
    """A drug the patient already takes never comes out as a new one."""
    aliases, said, repeat = ctx["aliases"], _flat(transcript), asks_to_repeat(transcript)
    current = [(drug_keys(m, aliases), m) for m in ctx["current"]]
    out = []
    for med in medicines:
        keys = drug_keys(med, aliases)
        old = next((m for k, m in current if k & keys), None)
        action = normalize_action(med.get("action"))
        med = {**med, "action": action, "check": ""}
        if old and not _spoken(med, said, aliases):
            if action in ("NEW", "CONTINUE"):
                if not repeat:
                    continue  # leaked from the record: it stays in "current medicines, not mentioned"
                med["check"] = "Copied from the record: check"
            else:
                med["check"] = "Medicine name was not heard: confirm"
        if old and action == "NEW":
            a, b = (re.search(_STRENGTH, str(x.get("dosage") or x.get("name") or ""), re.IGNORECASE) for x in (old, med))
            changed = a and b and a.group(0).replace(" ", "").lower() != b.group(0).replace(" ", "").lower()
            med["action"] = "CHANGE DOSE" if changed else "CONTINUE"
            med["check"] = med["check"] or "Patient already takes this: check"
        out.append(med)
    if repeat:
        have = set().union(set(), *(drug_keys(m, aliases) for m in out))
        for name in stopped_names(out):
            have |= drug_keys({"name": name}, aliases)
        for m in ctx["last_visit"]:
            if not drug_keys(m, aliases) & have:
                out.append({**m, "action": "CONTINUE", "replaces": "", "check": "Copied from last visit: check"})
    return out


def not_mentioned(medicines: list, ctx: dict) -> list:
    aliases = ctx["aliases"]
    used = set().union(set(), *(drug_keys(m, aliases) for m in medicines))
    for name in stopped_names(medicines):
        used |= drug_keys({"name": name}, aliases)
    return [{k: m.get(k, "") for k in ("name", "dosage", "frequency", "since")}
            for m in ctx["current"] if not drug_keys(m, aliases) & used]