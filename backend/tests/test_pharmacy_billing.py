from datetime import timedelta

import pytest

from app.models.doctor import Doctor
from app.models.hospital_medicine import HospitalMedicine
from app.models.patient import Patient
from app.models.pharmacy import PharmacyProfile
from app.models.portal import PatientAccount, PatientProfileLink
from app.utils.portal_auth import get_current_patient_account
from app.utils.timezone import now_ist_naive


@pytest.fixture()
def shop(db, make_hospital, make_user):
    def _make(username="shop-one"):
        h = make_hospital(username, facility_type="pharmacy", plan_id=None, state="Uttar Pradesh")
        admin = make_user(h, role="admin")
        pharmacist = make_user(h, role="pharmacy")
        now = now_ist_naive()
        db.add(PharmacyProfile(hospital_id=h.id, username=username, licence_no=username, licence_holder="H",
                               owner_name="O", mobile="9000000001", email="o@example.com", pharmacist_name="P",
                               pharmacist_reg_no="R", status="active", trial_start=now,
                               documents_due_at=now + timedelta(days=7)))
        med = HospitalMedicine(hospital_id=h.id, generic_name="Paracetamol", price=2.0, stock_quantity=20)
        db.add(med)
        db.commit()
        return h, admin, pharmacist, med
    return _make


def _sale(client, headers, med, name="Asha Devi", qty=5):
    return client.post("/pharmacy-billing/sales", headers=headers, json={
        "patient_name": name, "mobile": "+91 98765 43210", "notice_shown": True, "payment_method": "upi",
        "items": [{"medicine_id": med.id, "quantity": qty}]})


def test_sale_creates_one_account_and_reduces_stock(client, db, shop, auth_headers):
    _, _, pharmacist, med = shop()
    h = auth_headers(pharmacist)
    first = _sale(client, h, med)
    assert first.status_code == 201, first.text
    assert first.json()["grand_total"] == 10.0
    assert _sale(client, h, med).status_code == 201
    assert db.query(PatientAccount).count() == 1 and db.query(Patient).count() == 1
    db.refresh(med)
    assert med.stock_quantity == 10
    assert _sale(client, h, med, qty=11).json()["detail"] == "out_of_stock"
    assert client.get(f"/pharmacy-billing/sales/{first.json()['invoice_id']}/pdf", headers=h).status_code == 200


def test_other_name_on_same_phone_waits_for_confirmation(client, db, shop, auth_headers):
    _, _, pharmacist, med = shop()
    h = auth_headers(pharmacist)
    _sale(client, h, med)
    _sale(client, h, med, name="Ravi")
    assert sorted(x.relation for x in db.query(PatientProfileLink)) == ["pending_confirmation", "self"]


def test_pharmacy_cannot_see_other_bills(client, shop, auth_headers):
    _, _, a, med_a = shop()
    _, _, b, _ = shop("shop-two")
    invoice = _sale(client, auth_headers(a), med_a).json()["invoice_id"]
    assert client.get("/pharmacy-billing/sales", headers=auth_headers(b)).json() == []
    assert client.get(f"/pharmacy-billing/sales/{invoice}/pdf", headers=auth_headers(b)).status_code == 404
    assert _sale(client, auth_headers(b), med_a).status_code == 404


def test_schedule_h1_blocked(client, db, shop, auth_headers):
    _, _, pharmacist, med = shop()
    med.schedule = "h1"
    db.commit()
    assert _sale(client, auth_headers(pharmacist), med).json()["detail"] == "schedule_register_required"


def test_portal_card_and_rating(client, db, shop, auth_headers):
    _, _, pharmacist, med = shop()
    invoice = _sale(client, auth_headers(pharmacist), med).json()["invoice_id"]
    account = db.query(PatientAccount).one()
    client.app.dependency_overrides[get_current_patient_account] = lambda: account
    try:
        card = client.get("/portal/records").json()["records"][0]
        assert card["title"] == "Pharmacy" and card["feedback"]["allowed"]
        url = f"/portal/records/pharmacy/{invoice}/feedback"
        assert client.post(url, json={"rating": 5}).status_code == 201
        assert client.post(url, json={"rating": 1}).status_code == 400
        assert client.get(f"/portal/dashboard/invoices/{invoice}/pdf").status_code == 200
    finally:
        client.app.dependency_overrides.pop(get_current_patient_account)


@pytest.mark.parametrize("method,path", [
    ("get", "/pharmacy-account/profile"), ("get", "/pharmacy-account/qr.png"),
    ("get", "/pharmacy-account/counter-sign.pdf"), ("post", "/pharmacy-account/address-code"),
    ("post", "/admin/medicines"), ("patch", "/admin/medicines/1"),
    ("patch", "/pharmacy-account/profile"), ("post", "/pharmacy-account/files"),
    ("post", "/pharmacy-account/assisted/1/files"),
])
def test_pharmacist_gets_403_on_admin_endpoints(client, shop, auth_headers, method, path):
    _, _, pharmacist, _ = shop()
    assert getattr(client, method)(path, headers=auth_headers(pharmacist)).status_code == 403


def test_view_switch_creates_no_account(client, db, shop, auth_headers):
    _, admin, _, med = shop()
    before = db.query(Doctor).count()
    assert _sale(client, {**auth_headers(admin), "X-Act-As": "pharmacist"}, med).status_code == 201
    assert db.query(Doctor).count() == before

def test_default_location_is_saved_per_account(client, db):
    account = PatientAccount(phone="9876500000", password_hash="x")
    db.add(account)
    db.commit()
    client.app.dependency_overrides[get_current_patient_account] = lambda: account
    try:
        url = "/portal/records/location"
        assert client.get(url).json() == {"state": None, "city": None}
        assert client.patch(url, json={"state": "Uttar Pradesh", "city": "Bijnor"}).status_code == 200
        assert client.get(url).json()["city"] == "Bijnor"
    finally:
        client.app.dependency_overrides.pop(get_current_patient_account)
    assert client.get("/portal/records/location").status_code in (401, 403)