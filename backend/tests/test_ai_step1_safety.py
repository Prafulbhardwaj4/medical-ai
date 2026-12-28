"""Step 1 patient-safety regressions: schedules, allergies, confirmed notes, drafts, logs, limits, speech tail."""
import asyncio
import json

import pytest

from app.models.consultation import Consultation
from app.models.hospital_medicine import HospitalMedicine
from app.routers import consultations as cons
from app.services import ai_scribe, groq_service, sarvam_stream
from app.utils.drug_classes import class_conflict
from app.utils.schedules import apply_schedules, label
from plan_helpers import plan_kwargs


def test_schedule_comes_from_the_drug_list_never_from_the_ai(db, make_hospital):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "basic"))
    db.add(HospitalMedicine(hospital_id=h.id, generic_name="Alprazolam", brand_name="Alprax", schedule="h1"))
    db.commit()
    out = apply_schedules(db, h.id, [{"name": "Alprazolam", "schedule": "otc"},
                                     {"name": "Zzz", "brand_name": "Alprax 0.5mg", "schedule": "otc"},
                                     {"name": "Unknownmycin", "schedule": "otc"}])
    assert [m["schedule"] for m in out] == ["h1", "h1", "rx_verify"]
    assert label("controlled") == "Rx - verify" and label(None) == "Rx - verify" and label("h1") == "H1"


@pytest.mark.parametrize("allergen,medicine,hit", [
    ("Penicillin", "Amoxicillin", True), ("penicillin allergy", "Augmentin 625", True),
    ("Sulfa drugs", "Septran", True), ("Aspirin", "Diclofenac", True),
    ("Penicillin", "Azithromycin", False), ("Sulfa", "Ferrous sulfate", False),
])
def test_allergy_by_drug_class(allergen, medicine, hit):
    assert bool(class_conflict(allergen, medicine)) is hit


@pytest.mark.parametrize("field,value,code", [("token_number", "T-1", 409), ("is_voided", True, 400)])
def test_structure_never_overwrites_a_confirmed_or_voided_note(client, db, make_hospital, make_user, make_patient,
                                                               auth_headers, field, value, code):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "consultation"))
    doc, p = make_user(h, "doctor"), make_patient(h)
    c = Consultation(patient_id=p.id, doctor_id=doc.id, diagnosis="Original", **{field: value})
    db.add(c)
    db.commit()
    r = client.post(f"/consultations/structure/{c.id}", json={"transcript": "a long enough new transcript here"},
                    headers=auth_headers(doc))
    assert r.status_code == code, r.text
    db.refresh(c)
    assert c.diagnosis == "Original" and not c.raw_transcript


def test_ai_errors_carry_no_patient_words(monkeypatch):
    class Reply:
        status_code, text = 500, "SECRET-PATIENT-WORDS"

    class Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k): return Reply()

    monkeypatch.setattr(groq_service.httpx, "AsyncClient", Client)
    with pytest.raises(Exception) as e:
        asyncio.run(ai_scribe.structure_transcript("SECRET-PATIENT-WORDS"))
    assert "SECRET" not in str(e.value)


@pytest.mark.parametrize("fn,limit", [(groq_service.extract_medicines, 8000), (groq_service.extract_tests, 40000)])
def test_import_over_the_limit_is_refused_not_cut(fn, limit):
    with pytest.raises(ValueError, match="Nothing was imported"):
        asyncio.run(fn("x" * (limit + 1)))


def test_last_words_arrive_after_the_flush(monkeypatch):
    sent = []

    class FakeSarvam:
        def __init__(self):
            self.inbox = asyncio.Queue()

        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False

        async def send(self, data):
            msg = json.loads(data)
            sent.append(msg)
            if msg.get("type") == "flush":
                await self.inbox.put(json.dumps({"type": "data", "data": {"transcript": "stop amlodipine"}}))

        async def close(self):
            await self.inbox.put(None)

        def __aiter__(self): return self

        async def __anext__(self):
            item = await self.inbox.get()
            if item is None:
                raise StopAsyncIteration
            return item

    monkeypatch.setattr(sarvam_stream.websockets, "connect", lambda *a, **k: FakeSarvam())
    monkeypatch.setattr(sarvam_stream, "FLUSH_QUIET_AFTER_TEXT", 0.1)

    async def run():
        audio, text = asyncio.Queue(), asyncio.Queue()
        await audio.put(bytes(320))
        await audio.put(None)
        await asyncio.wait_for(sarvam_stream.stream_transcribe(audio, text), 5)
        return [text.get_nowait() for _ in range(text.qsize())]

    out = asyncio.run(run())
    assert sent[-1] == {"type": "flush"}
    assert {"type": "transcript", "text": "stop amlodipine"} in out


def test_allergy_warns_when_amoxicillin_is_checked(db, make_hospital, make_user, make_patient):
    from app.models.patient_allergy import PatientAllergy
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "basic"))
    doc, p = make_user(h, "doctor"), make_patient(h)
    db.add(PatientAllergy(patient_id=p.id, hospital_id=h.id, allergen="Penicillin", noted_by=doc.id))
    db.commit()
    assert cons._allergy_conflicts(db, p.id, [{"name": "Amoxicillin"}])[0]["allergen"] == "Penicillin"


def test_nurse_instructions_are_saved_and_not_wiped(client, db, make_hospital, make_user, make_patient, auth_headers):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "consultation"))
    doc, p = make_user(h, "doctor"), make_patient(h)
    c = Consultation(patient_id=p.id, doctor_id=doc.id)
    db.add(c)
    db.commit()
    for body in ({"nurse_instructions": "Dressing"}, {"diagnosis": "x"}):
        r = client.patch(f"/consultations/update/{c.id}", json=body, headers=auth_headers(doc))
        assert r.status_code == 200, r.text
    db.refresh(c)
    assert c.nurse_instructions == "Dressing"