"""One patient visit end to end, plus the check that a second hospital can see none of it."""
import json

from plan_helpers import plan_kwargs, scribe_hospital

from app.models.checkin import Checkin
from app.models.consultation import Consultation
from app.utils import credit_engine as ce


def test_register_consult_prescribe_bill(client, db, make_hospital, make_user, auth_headers):
    hospital = make_hospital("Flow", **plan_kwargs(db))
    other = make_hospital("Other", **plan_kwargs(db))
    desk, doctor, admin = (make_user(hospital, role) for role in ("receptionist", "doctor", "admin"))
    stranger = make_user(other, "admin")

    r = client.post("/patients/", headers=auth_headers(desk),
                    json={"name": "Flow Patient", "phone": "9812345678", "age": 30, "gender": "female"})
    assert r.status_code == 201, r.text
    patient_id = r.json()["id"]

    r = client.post(f"/patients/{patient_id}/checkin", headers=auth_headers(desk),
                    json={"doctor_id": doctor.id, "issue_category": "general", "consultation_fee": 300, "is_paid": True, "payment_method": "cash"})
    assert r.status_code == 201, r.text
    checkin_id = db.query(Checkin).filter(Checkin.patient_id == patient_id).one().id
    client.patch(f"/patients/checkin/{checkin_id}/mark-paid", headers=auth_headers(desk), json={"payment_method": "cash"})

    r = client.post(f"/consultations/draft/{patient_id}", headers=auth_headers(doctor))
    assert r.status_code == 200, r.text
    consultation = db.get(Consultation, r.json()["consultation_id"])
    consultation.medicines = json.dumps([{"name": "Paracetamol", "dosage": "500 mg", "frequency": "1-0-1", "duration": "3 days"}])
    consultation.tests = "[]"
    db.commit()

    r = client.post(f"/consultations/confirm/{consultation.id}", headers=auth_headers(doctor), json={})
    assert r.status_code == 200, r.text
    db.refresh(consultation)
    assert consultation.token_number
    db.commit()  # end the test's own transaction, or SQLite blocks the request's writes

    r = client.post(f"/billing/checkins/{checkin_id}/finalize-invoice", headers=auth_headers(desk))
    assert r.status_code == 200, r.text
    assert "Flow Patient" in client.get("/billing/invoices", headers=auth_headers(admin)).text

    # tenant isolation
    assert client.get(f"/patients/{patient_id}", headers=auth_headers(stranger)).status_code == 404
    assert client.post(f"/billing/checkins/{checkin_id}/finalize-invoice", headers=auth_headers(stranger)).status_code == 404
    assert "Flow Patient" not in client.get("/billing/invoices", headers=auth_headers(stranger)).text
    assert "Flow Patient" not in client.get("/patients/", headers=auth_headers(stranger)).text


def test_recording_time_is_deducted_once_per_call(db, make_hospital):
    hospital = scribe_hospital(db, make_hospital)
    ce.grant_plan_credits(db, hospital)
    db.commit()
    before = ce.wallet_summary(db, hospital)
    first = ce.bill_seconds(db, hospital, 60)
    assert first["billed_seconds"] == 60 and first["units"] > 0
    assert ce.bill_seconds(db, hospital, 0)["units"] == 0
    assert ce.wallet_summary(db, hospital) != before