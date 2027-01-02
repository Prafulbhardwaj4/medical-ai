from datetime import datetime, timedelta

import pytest

from app.models.audit_log import AuditLog
from app.models.pharmacy import PharmacyProfile, PharmacyTierHistory
from app.models.whatsapp_message import WhatsappMessage
from app.utils.timezone import ist_today, now_ist_naive

SA = "/admin/sa/pharmacies"


@pytest.fixture()
def admin(make_user, auth_headers):
    return auth_headers(make_user(None, "super_admin"))


def _form(**kw):
    data = dict(name="Sharma Medicos", owner_name="Asha Sharma", licence_no="HR 20B/77", licence_holder="Asha Sharma",
                pharmacist_name="Ravi", pharmacist_reg_no="HP-12", mobile="9876543210", email="",
                address="12 Mall Road", state="Haryana", city="Ambala", username="",
                business_type="wholesale", tier_code="free_trial")
    data.update(kw)
    return data


def _add(client, admin, **kw):
    return client.post(SA, json=_form(**kw), headers=admin)


def test_add_creates_trial_and_sends_password(client, db, admin):
    r = _add(client, admin)
    assert r.status_code == 201, r.text
    assert r.json()["login_id"] == "sharma-medicos@login.scribekare.com"
    assert r.json()["missing_documents"] and r.json()["days_left"] >= 89
    p = db.query(PharmacyProfile).one()
    assert (p.tier_code, p.status, p.business_type) == ("free_trial", "trial", "wholesale")
    assert (p.documents_due_at - now_ist_naive()).days in (6, 7)
    assert db.query(WhatsappMessage).count() >= 1
    assert db.query(AuditLog).filter(AuditLog.action == "pharmacy_added").count() == 1


def test_add_refuses_duplicates_and_bad_values(client, admin):
    assert _add(client, admin, username="sharma-one").status_code == 201
    for change, code in (({}, "licence_taken"),
                         ({"licence_no": "B-2", "username": "sharma-one"}, "username_taken"),
                         ({"licence_no": "B-3", "username": "admin"}, "username_reserved"),
                         ({"licence_no": "B-4", "tier_code": "gold"}, "tier_unknown")):
        assert _add(client, admin, **change).json()["detail"] == code


def test_foundation_payment_and_tier_change(client, db, admin):
    made = _add(client, admin, tier_code="foundation").json()
    url = f"{SA}/{made['id']}"
    paid = {"amount": "1000", "paid_on": ist_today().isoformat()}
    first = client.post(f"{url}/payment", json=paid, headers=admin).json()
    second = client.post(f"{url}/payment", json=paid, headers=admin).json()
    gap = datetime.fromisoformat(second["paid_until"]) - datetime.fromisoformat(first["paid_until"])
    assert gap == timedelta(days=30)
    assert db.query(PharmacyTierHistory).filter_by(action="payment").count() == 2
    longer = client.post(f"{url}/action", json={"action": "extend", "days": 5}, headers=admin)
    assert longer.json()["days_left"] >= 63
    changed = client.post(f"{url}/tier", json={"tier_code": "free_trial"}, headers=admin).json()
    assert (changed["tier_code"], changed["paid_until"]) == ("free_trial", None)
    assert client.post(f"{url}/payment", json=paid, headers=admin).json()["detail"] == "not_paid_tier"


def test_future_payment_date_is_refused(client, admin):
    made = _add(client, admin, tier_code="foundation").json()
    r = client.post(f"{SA}/{made['id']}/payment", headers=admin,
                    json={"amount": "1000", "paid_on": (ist_today() + timedelta(days=1)).isoformat()})
    assert r.json()["detail"] == "date_future"


def test_tier_filter(client, admin):
    _add(client, admin)
    _add(client, admin, licence_no="B-2", tier_code="foundation")
    items = client.get(f"{SA}?tier=foundation", headers=admin).json()["items"]
    assert [x["tier_code"] for x in items] == ["foundation"]


@pytest.mark.parametrize("role", ["admin", "pharmacy", "doctor"])
def test_only_super_admin(client, make_hospital, make_user, auth_headers, role):
    headers = auth_headers(make_user(make_hospital(facility_type="pharmacy"), role))
    for method, url, body in (("post", SA, _form()), ("get", f"{SA}/tiers", None),
                              ("get", f"{SA}/suggest-username?name=abcd", None),
                              ("post", f"{SA}/1/tier", {"tier_code": "foundation"}),
                              ("post", f"{SA}/1/payment", {"amount": 1, "paid_on": "2026-01-01"})):
        kwargs = {"json": body} if body else {}
        assert getattr(client, method)(url, headers=headers, **kwargs).status_code == 403, url


def test_a_pharmacy_sees_only_its_own_data(client, db, admin, auth_headers):
    from app.models.doctor import Doctor
    first = _add(client, admin).json()
    second = _add(client, admin, name="Gupta Store", licence_no="B-9", mobile="9876500001").json()
    owner = db.query(Doctor).filter(Doctor.hospital_id == first["id"]).one()
    owner.must_change_password = False
    db.commit()
    headers = auth_headers(owner)
    r = client.get("/pharmacy-account/profile", headers=headers)
    assert r.status_code == 200 and r.json()["username"] == first["username"]
    assert second["username"] not in r.text
    assert client.get(f"{SA}?q=gupta", headers=headers).status_code == 403