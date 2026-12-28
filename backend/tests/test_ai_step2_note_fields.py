"""Step 2: medicine actions, new note fields, and what reaches the patient record only on approval."""
import io
import json

import pdfplumber
import pytest

from app.models.checkin import Checkin
from app.models.consultation import Consultation
from app.models.medicine_order import MedicineOrder
from app.models.patient_allergy import PatientAllergy
from app.routers import consultations as cons
from app.services.pdf_service import generate_prescription_pdf
from app.utils import note_fields as nf
from app.utils.timezone import ist_today
from plan_helpers import plan_kwargs

WARNING = "Come to emergency if severe chest pain"


@pytest.mark.parametrize("said,action", [("stop", "STOP"), ("Discontinue", "STOP"), ("continue", "CONTINUE"),
                                         ("change_dose", "CHANGE DOSE"), ("replace", "REPLACE"), (None, "NEW")])
def test_actions_are_normalised(said, action):
    assert nf.normalize_action(said) == action


def test_allergy_list_ignores_none():
    assert nf.allergy_list("none") == [] and nf.allergy_list("No known allergies") == []
    assert nf.allergy_list("Penicillin allergy and sulfa") == ["Penicillin", "sulfa"]


def _world(db, make_hospital, make_user, make_patient, **fields):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "consultation"))
    doc, p = make_user(h, "doctor"), make_patient(h)
    p.current_medicines = "Amlodipine 5 mg\nMetformin 500 mg"
    meds = [{"name": "Amlodipine", "dosage": "", "frequency": "", "duration": "", "action": "STOP"},
            {"name": "Telmisartan", "dosage": "40mg", "frequency": "morning", "duration": "7 days", "action": "NEW"},
            {"name": "Metformin", "dosage": "500mg", "frequency": "twice", "duration": "", "action": "CONTINUE"}]
    c = Consultation(patient_id=p.id, doctor_id=doc.id, medicines=json.dumps(meds), tests="[]", red_flags=WARNING, **fields)
    db.add_all([c, Checkin(hospital_id=h.id, patient_id=p.id, doctor_id=doc.id, token_number="T-1",
                           issue_category="bp", visit_date=ist_today(), is_paid=True)])
    db.commit()
    return h, doc, p, c


def test_record_changes_only_on_confirm_and_stop_is_never_ordered(client, db, make_hospital, make_user,
                                                                  make_patient, auth_headers):
    h, doc, p, c = _world(db, make_hospital, make_user, make_patient,
                          past_history="Diabetes 10 years", allergies="Penicillin")
    assert db.query(PatientAllergy).filter_by(patient_id=p.id).count() == 0 and not p.past_history
    r = client.post(f"/consultations/confirm/{c.id}", json={}, headers=auth_headers(doc))
    assert r.status_code == 200, r.text
    db.expire_all()
    assert [a.allergen for a in db.query(PatientAllergy).filter_by(patient_id=p.id)] == ["Penicillin"]
    assert p.past_history == "Diabetes 10 years"
    assert p.current_medicines == "Metformin 500 mg"
    assert [o.medicine_name for o in db.query(MedicineOrder).filter_by(consultation_id=c.id)] == ["Telmisartan"]


def test_allergy_heard_in_this_note_warns_before_it_is_saved(db, make_hospital, make_user, make_patient):
    _, _, p, _ = _world(db, make_hospital, make_user, make_patient)
    assert cons._allergy_conflicts(db, p.id, [{"name": "Amoxicillin"}], ["Penicillin"])
    assert not cons._allergy_conflicts(db, p.id, [{"name": "Amoxicillin", "action": "STOP"}], ["Penicillin"])


def test_pdf_prints_stop_and_emergency_warning(db, make_hospital, make_user, make_patient):
    _, doc, p, c = _world(db, make_hospital, make_user, make_patient)
    with pdfplumber.open(io.BytesIO(generate_prescription_pdf(doc, p, c, "T-1", "h1"))) as pdf:
        text = " ".join(" ".join(pg.extract_text() for pg in pdf.pages).split())
    assert "STOP these medicines (do not take): Amlodipine" in text
    assert f"Emergency warning: {WARNING}" in text
    assert text.count("Amlodipine") == 1  # never listed as a medicine to take


def test_emergency_warning_and_stop_survive_structure(client, db, make_hospital, make_user, make_patient,
                                                      auth_headers, monkeypatch):
    _, doc, p, c = _world(db, make_hospital, make_user, make_patient)

    async def fake(*a, **k):
        return {"medicines": [{"name": "Amlodipine", "action": "stop"}], "red_flags": [WARNING], "tests": []}

    monkeypatch.setattr(cons, "structure_transcript", fake)
    monkeypatch.setattr(cons, "get_ai_scribe_status", lambda *a: {"allowed": True, "reason": None})
    monkeypatch.setattr(cons, "consume_ai_scribe_credit", lambda *a: None)
    r = client.post(f"/consultations/structure/{c.id}", json={"transcript": "stop amlodipine. " + WARNING},
                    headers=auth_headers(doc))
    assert r.status_code == 200, r.text
    s = r.json()["structured"]
    assert s["red_flags"] == WARNING and s["medicines"][0]["action"] == "STOP"
    db.refresh(c)
    assert c.red_flags == WARNING