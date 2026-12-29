"""Step 8: swapped doses are flagged, HIV names stay out of the correction log, no silent OTC."""
from app.models.consultation import AICorrection, Consultation
from app.services.corrections import log_changes, snapshot
from app.utils import guardrails
from plan_helpers import plan_kwargs


def _med(name, dosage):
    return {"name": name, "brand_name": "", "dosage": dosage, "frequency": "", "duration": "", "action": "NEW"}


def test_swapped_doses_are_flagged():
    said = "telmisartan 40 mg and domperidone 10 mg"
    note = {"medicines": [_med("Telmisartan", "10 mg"), _med("Domperidone", "40 mg")], "tests": [], "vitals": {}}
    assert sum("beside another medicine" in a for a in guardrails.apply(note, said, {})) == 2
    note["medicines"] = [_med("Telmisartan", "40 mg"), _med("Domperidone", "10 mg")]
    assert guardrails.apply(note, said, {}) == []


def test_hiv_is_withheld_from_the_correction_log(db, make_hospital, make_user, make_patient):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "consultation"))
    doc, p = make_user(h, "doctor"), make_patient(h)
    c = Consultation(patient_id=p.id, doctor_id=doc.id, medicines="[]", tests="[]")
    db.add(c)
    db.commit()
    c.ai_note = snapshot(c)
    c.tests = '["HIV"]'
    log_changes(db, c, h.id, "consultation", p.name, p.phone)
    db.commit()
    assert db.query(AICorrection).one().doctor_value == "[withheld]"


def test_a_medicine_without_a_schedule_is_refused(client, db, make_hospital, make_user, auth_headers):
    admin = make_user(make_hospital("Clinic", **plan_kwargs(db, "clinic", "basic")), "admin")
    r = client.post("/admin/medicines", json={"generic_name": "Testol"}, headers=auth_headers(admin))
    assert r.status_code == 400 and "Choose the schedule" in r.text, r.text