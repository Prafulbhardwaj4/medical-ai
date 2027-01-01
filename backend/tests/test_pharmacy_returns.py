from plan_helpers import plan_kwargs
from app.models.admission import Admission, AdmissionMedicationOrder
from app.models.hospital_medicine import HospitalMedicine
from app.models.medicine_batch import MedicineBatch
from app.models.pharmacy import DestructionRecord
from app.models.refund import Refund
from app.utils.timezone import now_ist_naive
from tests.test_pharmacy_billing import _sale, shop  # noqa: F401

URL = "/pharmacy-returns"


def _body(med, kind="customer_return", **over):
    return {"return_type": kind, "reason": "unopened strip", "medicine_id": med.id, "quantity": 2, **over}


def test_customer_return_never_restocks(client, db, shop, auth_headers):
    _, _, pharmacist, med = shop()
    h = auth_headers(pharmacist)
    inv = _sale(client, h, med).json()["invoice_id"]
    r = client.post(URL, headers=h, json=_body(med, invoice_id=inv, refund_channel="cash"))
    assert r.status_code == 201, r.text
    db.refresh(med)
    assert med.stock_quantity == 15 and db.query(Refund).one().amount == 4.0
    assert db.query(DestructionRecord).count() == 1
    assert client.post(URL, headers=h, json=_body(med, invoice_id=inv, quantity=4)).json()["detail"] == "too_many"


def test_error_is_counted_and_destroyed_once(client, shop, auth_headers):
    _, _, pharmacist, med = shop()
    h = auth_headers(pharmacist)
    inv = _sale(client, h, med).json()["invoice_id"]
    client.post(URL, headers=h, json=_body(med, "dispensing_error", invoice_id=inv))
    data = client.get(f"{URL}/register", headers=h).json()
    assert data["errors_this_month"] == 1
    url = f"{URL}/register/{data['rows'][0]['id']}"
    body = {"destroyed_on": data["rows"][0]["quarantined_at"][:10], "witness_name": "R Singh"}
    assert client.patch(url, headers=h, json=body).status_code == 200
    assert client.patch(url, headers=h, json=body).status_code == 400


def test_wholesaler_return_reduces_batch_and_stock(client, db, shop, auth_headers):
    h_row, _, pharmacist, med = shop()
    batch = MedicineBatch(medicine_id=med.id, hospital_id=h_row.id, batch_number="B1", quantity=20)
    db.add(batch)
    db.commit()
    h = auth_headers(pharmacist)
    body = _body(med, "wholesaler_return", supplier_credit_note_no="CN-1")
    assert client.post(URL, headers=h, json=body).json()["detail"] == "batch_required"
    assert client.post(URL, headers=h, json={**body, "batch_id": batch.id}).status_code == 201
    db.refresh(med)
    db.refresh(batch)
    assert (med.stock_quantity, batch.quantity) == (18, 18)


def test_other_pharmacy_cannot_touch(client, shop, auth_headers):
    _, _, a, med = shop()
    _, _, b, med_b = shop("shop-two")
    inv = _sale(client, auth_headers(a), med).json()["invoice_id"]
    h = auth_headers(b)
    assert client.get(f"{URL}/bill/{inv}", headers=h).status_code == 404
    assert client.post(URL, headers=h, json=_body(med, invoice_id=inv)).status_code == 404
    assert client.post(URL, headers=h, json=_body(med_b, invoice_id=inv)).status_code == 404


def test_ipd_return_to_stock_is_gone(client, db, make_hospital, make_user, make_patient, auth_headers):
    h = make_hospital("ipd-one", **plan_kwargs(db))
    helper = make_user(h, role="assistant")
    patient = make_patient(h)
    med = HospitalMedicine(hospital_id=h.id, generic_name="Ceftriaxone", price=50.0, stock_quantity=10)
    adm = Admission(public_token="adm-x", patient_id=patient.id, hospital_id=h.id,
                    admitting_doctor_id=helper.id, ward="W", bed_number="1", diagnosis="x")
    db.add_all([med, adm])
    db.flush()
    order = AdmissionMedicationOrder(admission_id=adm.id, medicine_id=med.id, medicine_name="Ceftriaxone",
                                     quantity=2, prescribed_by=helper.id, dispensed_at=now_ist_naive())
    db.add(order)
    db.commit()
    url = f"/admissions/adm-x/medications/{order.id}/return"
    call = lambda body: client.post(url, headers=auth_headers(helper), json={"quantity": 1, **body})
    assert call({"disposition": "restocked_to_shelf"}).status_code == 400
    assert call({"disposition": "discarded"}).status_code == 400  # a reason is required
    ok = call({"disposition": "discarded", "note": "strip damaged"})
    assert ok.status_code == 200, ok.text
    db.refresh(med)
    assert med.stock_quantity == 10