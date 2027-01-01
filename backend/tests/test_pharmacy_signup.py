import re
from datetime import timedelta

import pytest

from app.config import settings
from app.models.doctor import Doctor
from app.models.notification import Notification
from app.models.pharmacy import PharmacyProfile, PharmacySignup
from app.models.superadmin_event import SuperAdminEvent
from app.models.whatsapp_message import WhatsappMessage
from app.services import pharmacy_daily, whatsapp_messages as wa
from app.utils.timezone import now_ist_naive

BASE, SA = "/public/pharmacy-signup", "/admin/sa/pharmacies"


@pytest.fixture()
def form(captcha):
    return dict(name="Ravi Kumar", pharmacy_name="Kumar Medical Store", owner_name="Ravi Kumar",
                licence_no="UP 20B/1", mobile="9876543210", email="", address="12 Civil Lines",
                state="Uttar Pradesh", city="Bijnor", username="", consent=True, **captcha)


def _code(db):
    row = db.query(WhatsappMessage).filter(WhatsappMessage.recipient_kind == "signup") \
        .order_by(WhatsappMessage.id.desc()).first()
    return re.search(r"\d{6}", wa.decrypt_secret_text(row)).group()


def _age(db, **delta):
    for row in db.query(PharmacySignup):
        row.created_at -= timedelta(**delta)
    db.commit()


def _signup(client, db, form):
    r = client.post(f"{BASE}/start", json=form)
    assert r.status_code == 200, r.text
    return client.post(f"{BASE}/verify", json={"request_id": r.json()["request_id"], "code": _code(db)})


def test_signup_creates_trial_and_owner(client, db, form):
    r = _signup(client, db, form)
    assert r.status_code == 201
    assert r.json() == {"username": "kumar-medical-store",
                        "login_id": "kumar-medical-store@login.scribekare.com"}
    p = db.query(PharmacyProfile).one()
    assert p.status == "trial" and (p.trial_end - p.trial_start).days == 90
    owner = db.query(Doctor).one()
    assert owner.role.value == "admin" and owner.must_change_password
    # no public page until the pharmacist is filled in
    assert client.get("/public/pharmacies/kumar-medical-store/details").status_code == 404


def test_one_trial_per_number_and_licence(client, db, form):
    assert _signup(client, db, form).status_code == 201
    for change in ({"licence_no": "OTHER-1"}, {"mobile": "9876500000"}):
        r = client.post(f"{BASE}/start", json={**form, **change})
        assert (r.status_code, r.json()["detail"]) == (409, "not_eligible")
    db.query(PharmacyProfile).one().mobile = "9000000009"  # a changed number does not free the old one
    db.commit()
    assert client.post(f"{BASE}/start", json={**form, "licence_no": "OTHER-1"}).status_code == 409


@pytest.mark.parametrize("change,detail", [
    ({"consent": False}, "consent_required"), ({"captcha_answer": "no"}, "captcha"),
    ({"username": "admin"}, "username_reserved"), ({"email": "x@y"}, "email_format"),
    ({"mobile": "12345"}, "Enter a valid 10-digit mobile number")])
def test_bad_input(client, form, change, detail):
    r = client.post(f"{BASE}/start", json={**form, **change})
    assert (r.status_code, r.json()["detail"]) == (400, detail)


def test_five_tries_then_locked(client, db, form):
    rid = client.post(f"{BASE}/start", json=form).json()["request_id"]
    good = _code(db)
    wrong = "000000" if good != "000000" else "111111"
    for _ in range(5):
        assert client.post(f"{BASE}/verify", json={"request_id": rid, "code": wrong}).json()["detail"] == "code_wrong"
    assert client.post(f"{BASE}/verify", json={"request_id": rid, "code": good}).status_code == 429
    assert db.query(PharmacyProfile).count() == 0


def test_code_expires_and_resend_kills_the_old_one(client, db, form):
    rid = client.post(f"{BASE}/start", json=form).json()["request_id"]
    old = _code(db)
    assert client.post(f"{BASE}/resend", json={"request_id": rid}).json()["detail"] == "otp_wait"
    _age(db, minutes=2)
    assert client.post(f"{BASE}/resend", json={"request_id": rid}).status_code == 200
    assert client.post(f"{BASE}/verify", json={"request_id": rid, "code": old}).json()["detail"] == "code_expired"


def test_send_limits(client, db, form, monkeypatch):
    for _ in range(3):
        assert client.post(f"{BASE}/start", json=form).status_code == 200
        _age(db, minutes=2)
    assert client.post(f"{BASE}/start", json=form).json()["detail"] == "otp_limit"
    monkeypatch.setattr(settings, "PHARMACY_SIGNUP_OTP_DAILY_CAP", 0)
    other = {**form, "mobile": "9876500001"}
    assert client.post(f"{BASE}/start", json=other).json()["detail"] == "otp_daily_cap"
    assert client.post(f"{BASE}/start", json=other).status_code == 429  # 6th request from this IP


def test_code_is_not_stored_or_returned(client, db, form):
    r = client.post(f"{BASE}/start", json=form)
    code = _code(db)
    assert list(r.json()) == ["request_id"]
    assert code != db.query(PharmacySignup).one().code_hash
    assert code not in db.query(WhatsappMessage).one().message_text


ROUTES = [("GET", SA), ("GET", f"{SA}/plans"), ("POST", f"{SA}/plans"), ("POST", f"{SA}/1/action"),
          ("PATCH", f"{SA}/1")]


@pytest.mark.parametrize("role", ["admin", "pharmacy"])
def test_only_super_admin(client, make_hospital, make_user, auth_headers, role):
    head = auth_headers(make_user(make_hospital(facility_type="pharmacy"), role))
    for method, url in ROUTES:
        assert client.request(method, url, headers=head, json={}).status_code == 403
        assert client.request(method, url, json={}).status_code in (401, 403)


def test_super_admin_lifecycle(client, db, form, make_hospital, make_user, auth_headers):
    _signup(client, db, form)
    head = auth_headers(make_user(make_hospital("Platform"), "super_admin"))
    item = client.get(SA, headers=head).json()["items"][0]
    url = f"{SA}/{item['id']}"
    assert item["status"] == "trial" and len(item["missing_documents"]) == 4

    def act(**body):
        return client.post(f"{url}/action", headers=head, json=body)

    assert act(action="extend", days=30).json()["days_left"] >= 119
    assert act(action="deactivate").json()["status"] == "inactive"
    assert act(action="reactivate").json()["status"] == "trial"
    plan = client.post(f"{SA}/plans", headers=head, json={"code": "tier-1", "name": "Tier 1"}).json()
    assert act(action="activate", plan_id=plan["id"]).json()["status"] == "active"
    assert act(action="extend", days=5).status_code == 400
    assert client.patch(url, headers=head, json={"username": "kumar-new", "notes": "Called"}).json()["notes"] == "Called"
    assert client.patch(url, headers=head, json={"username": "login"}).status_code == 400


def test_daily_alerts_start_day_80_once_a_day(client, db, form):
    _signup(client, db, form)
    p = db.query(PharmacyProfile).one()
    start = p.trial_start
    assert pharmacy_daily.run(db, start + timedelta(days=78)) == 0
    assert pharmacy_daily.run(db, start + timedelta(days=79)) == 1
    assert pharmacy_daily.run(db, start + timedelta(days=79)) == 0
    assert pharmacy_daily.run(db, start + timedelta(days=80)) == 1
    assert db.query(SuperAdminEvent).count() == 2 and db.query(Notification).count() == 2
    p.trial_banner_off = True
    db.commit()
    assert pharmacy_daily.run(db, start + timedelta(days=81)) == 0