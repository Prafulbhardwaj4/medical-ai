"""Patient portal Records: prescriptions, reports and invoices of the patient's own profiles only, each with an export path."""
import json

from app.models.consultation import Consultation
from app.models.patient import Patient


def _patient(db, hospital):
    p = Patient(name="Asha Verma", phone="9000000001", age=30, gender="female", hospital_id=hospital.id,
                patient_uid=f"P{hospital.id}001", url_token=f"tok{hospital.id}abc123")
    db.add(p)
    db.commit()
    return p


def test_portal_records_list_filter_and_profile_scope(db, make_hospital, make_user):
    """Patient portal Records: prescriptions, reports and invoices of the patient's own profiles only, with an export path each."""
    from datetime import date, datetime
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.models.checkin import Checkin
    from app.models.invoice import Invoice
    from app.models.test_order import TestOrder
    from app.routers import portal_records
    from app.utils.portal_auth import get_current_patient_account

    h = make_hospital(name="City Clinic")
    doc = make_user(h, "doctor")
    mine, other = _patient(db, h), Patient(name="Other Person", phone="9000000002", age=40, gender="male",
                                           hospital_id=h.id, patient_uid="P9002", url_token="tokother999")
    db.add(other)
    db.commit()
    c = Consultation(patient_id=mine.id, doctor_id=doc.id, medicines=json.dumps([{"name": "Paracetamol"}]),
                     diagnosis="Fever", token_number="TKN-9", is_voided=False)
    db.add(c)
    db.commit()
    db.add(Checkin(patient_id=mine.id, hospital_id=h.id, doctor_id=doc.id, token_number="TKN-9", issue_category="General", created_by=doc.id, visit_date=date(2026, 12, 1)))
    db.add(TestOrder(patient_id=mine.id, hospital_id=h.id, consultation_id=c.id, test_name="CBC", status="verified_released",
                     result_data=json.dumps({"value": "13.5"}), verified_at=datetime(2026, 12, 1, 12, 0)))
    db.add(Invoice(patient_id=mine.id, hospital_id=h.id, items_json=json.dumps([{"name": "Consultation", "line_total": 500}]),
                   grand_total=500, receipt_number="R-9", generated_at=datetime(2026, 12, 1, 13, 0)))
    db.add(Invoice(patient_id=other.id, hospital_id=h.id, items_json="[]", grand_total=1, generated_at=datetime(2026, 12, 1)))
    db.commit()
    account = SimpleNamespace(profiles=[SimpleNamespace(patient_id=mine.id, relation="self")])
    app = FastAPI()
    app.include_router(portal_records.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_patient_account] = lambda: account
    cl = TestClient(app)
    data = cl.get("/portal/records").json()
    assert {r["kind"] for r in data["records"]} == {"prescription", "report", "invoice"}
    assert all(r["patient_id"] == mine.id for r in data["records"])       # nothing of the other person
    assert all(r["export"] for r in data["records"])
    assert [r["kind"] for r in cl.get("/portal/records?kind=invoice").json()["records"]] == ["invoice"]
    assert cl.get(f"/portal/records?patient_id={other.id}").status_code == 404