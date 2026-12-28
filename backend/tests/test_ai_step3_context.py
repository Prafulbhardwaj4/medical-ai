"""Step 3: patient context, reconciliation with current medicines, and deterministic warnings."""
import json
from datetime import timedelta

from app.models.consultation import Consultation
from app.utils.patient_context import asks_to_repeat, build_context, context_for_ai, not_mentioned, reconcile
from app.utils.safety_checks import check
from app.utils.timezone import now_ist_naive
from plan_helpers import plan_kwargs


def _world(db, make_hospital, make_user, make_patient):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "consultation"))
    doc, p = make_user(h, "doctor"), make_patient(h)
    p.past_history = "Diabetes 10 years"
    meds = [{"name": "Metformin", "dosage": "500mg", "frequency": "twice daily", "duration": ""},
            {"name": "Amlodipine", "dosage": "5mg", "frequency": "once daily", "duration": ""},
            {"name": "Azithromycin", "dosage": "500mg", "duration": "3 days"}]
    old = Consultation(patient_id=p.id, doctor_id=doc.id, token_number="T-0", medicines=json.dumps(meds),
                       tests=json.dumps(["CBC"]), created_at=now_ist_naive() - timedelta(days=10))
    new = Consultation(patient_id=p.id, doctor_id=doc.id)
    db.add_all([old, new])
    db.commit()
    return h, doc, p, new


def _ctx(db, make_hospital, make_user, make_patient):
    h, _, p, new = _world(db, make_hospital, make_user, make_patient)
    return build_context(db, new, p, h.id)


def test_context_has_ongoing_drugs_and_no_identity(db, make_hospital, make_user, make_patient):
    ctx = _ctx(db, make_hospital, make_user, make_patient)
    assert [m["name"] for m in ctx["current"]] == ["Metformin", "Amlodipine"]  # the 3 day course is over
    text = context_for_ai(ctx)
    assert "Diabetes" in text and "CBC" not in text and "Azithromycin" not in text


def test_current_drug_is_never_new_and_a_leaked_one_is_dropped(db, make_hospital, make_user, make_patient):
    ctx = _ctx(db, make_hospital, make_user, make_patient)
    ai = [{"name": "Metformin", "dosage": "500mg", "action": "NEW"},
          {"name": "Amlodipine", "dosage": "5mg", "action": "NEW"}]
    out = reconcile(ai, ctx, "continue metformin")
    assert [(m["name"], m["action"]) for m in out] == [("Metformin", "CONTINUE")]
    assert [m["name"] for m in not_mentioned(out, ctx)] == ["Amlodipine"]


def test_stop_and_dose_change(db, make_hospital, make_user, make_patient):
    ctx = _ctx(db, make_hospital, make_user, make_patient)
    ai = [{"name": "Amlodipine", "action": "STOP"}, {"name": "Metformin", "dosage": "1000mg", "action": "NEW"}]
    out = reconcile(ai, ctx, "stop amlodipine, metformin 1000")
    assert [m["action"] for m in out] == ["STOP", "CHANGE DOSE"]
    assert not_mentioned(out, ctx) == []


def test_repeat_copies_the_last_visit_marked_for_checking(db, make_hospital, make_user, make_patient):
    ctx = _ctx(db, make_hospital, make_user, make_patient)
    out = reconcile([], ctx, "give the same medicines as last time")
    assert {m["name"] for m in out} == {"Metformin", "Amlodipine", "Azithromycin"}
    assert all(m["action"] == "CONTINUE" and "check" in m["check"] for m in out)
    assert not asks_to_repeat("do not give the same medicines") and not asks_to_repeat("repeat CBC next week")


def test_warnings(db, make_hospital, make_user, make_patient):
    ctx = _ctx(db, make_hospital, make_user, make_patient)
    meds = [{"name": "Amoxicillin"}, {"name": "Domperidone"}, {"name": "Azithromycin"},
            {"name": "Ibuprofen"}, {"name": "Diclofenac"}]
    text = "\n".join(check(meds, [], ["Penicillin"], ["CBC"], ctx))
    for part in ("ALLERGY: Amoxicillin", "Domperidone + Azithromycin", "one class (NSAID)", "CBC was already advised"):
        assert part in text
    assert check([{"name": "Amoxicillin", "action": "STOP"}], [], ["Penicillin"], [], ctx) == []


def test_endpoints_are_for_the_owning_doctor(client, db, make_hospital, make_user, make_patient, auth_headers):
    h, doc, p, new = _world(db, make_hospital, make_user, make_patient)
    r = client.post(f"/consultations/safety-check/{new.id}", json={"medicines": [{"name": "Telmisartan"}]},
                    headers=auth_headers(doc))
    assert r.status_code == 200, r.text
    assert [m["name"] for m in r.json()["not_mentioned"]] == ["Metformin", "Amlodipine"]
    other = make_user(h, "doctor")
    assert client.put(f"/consultations/patient-record/{new.id}", json={}, headers=auth_headers(other)).status_code == 404
    r = client.put(f"/consultations/patient-record/{new.id}", json={"past_history": "Asthma"}, headers=auth_headers(doc))
    assert r.status_code == 200, r.text
    db.refresh(p)
    assert p.past_history == "Asthma"