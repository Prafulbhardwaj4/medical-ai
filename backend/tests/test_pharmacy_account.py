import io
from datetime import timedelta

import pytest
from PIL import Image

from app.models.pharmacy import PharmacyFile, PharmacyProfile
from app.utils.timezone import now_ist_naive

BASE = "/pharmacy-account"
KINDS = ["front_photo", "pharmacist_photo", "owner_photo", "licence_copy"]


@pytest.fixture()
def shop(db, make_hospital, make_user):
    def _make(username="shop-one", **over):
        h = make_hospital(username, facility_type="pharmacy", plan_id=None,
                          address="Civil Lines", city="Bijnor", state="Uttar Pradesh")
        user = make_user(h, role="admin", email=f"{username}@example.com")
        now = now_ist_naive()
        data = dict(hospital_id=h.id, username=username, licence_no=username, licence_holder="H", owner_name="O",
                    mobile="9000000001", email="o@example.com", pharmacist_name="P", pharmacist_reg_no="R",
                    status="trial", trial_start=now, trial_end=now + timedelta(days=90),
                    documents_due_at=now + timedelta(days=7))
        data.update(over)
        db.add(PharmacyProfile(**data))
        db.commit()
        return h, user
    return _make


def _jpg():
    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "SECRETCAMERA"
    Image.new("RGB", (900, 600), "teal").save(out, "JPEG", exif=exif)
    return out.getvalue()


def _up(client, headers, kind="front_photo", data=None, consent="true"):
    return client.post(f"{BASE}/files", headers=headers, data={"kind": kind, "consent": consent},
                       files={"file": ("a.jpg", data or _jpg(), "image/jpeg")})


def test_upload_rules(client, db, shop, auth_headers):
    _, user = shop()
    h = auth_headers(user)
    assert _up(client, h, consent="false").status_code == 400
    assert _up(client, h, data=b"<svg/>").status_code == 400
    assert _up(client, h, data=b"0" * (5 * 1024 * 1024 + 1)).status_code == 413
    assert _up(client, h).status_code == 201
    assert _up(client, h).status_code == 201
    assert sorted(f.status for f in db.query(PharmacyFile)) == ["pending", "replaced"]


def test_seven_day_rule_blocks_stock_and_qr_until_uploaded(client, shop, auth_headers):
    _, user = shop(documents_due_at=now_ist_naive() - timedelta(minutes=1))
    h = auth_headers(user)
    assert client.get("/pharmacy/queue", headers=h).json()["detail"] == "pharmacy_blocked_documents"
    assert client.get("/admin/medicines", headers=h).status_code == 403
    assert client.get(f"{BASE}/qr.png", headers=h).status_code == 403
    for kind in KINDS:
        assert _up(client, h, kind).status_code == 201
    assert client.get("/pharmacy/queue", headers=h).status_code == 200
    assert client.get(f"{BASE}/qr.png", headers=h).content.startswith(b"\x89PNG")
    assert client.get(f"{BASE}/counter-sign.pdf", headers=h).content.startswith(b"%PDF")


def test_unpaid_after_trial_and_banner(client, shop, auth_headers):
    past = now_ist_naive() - timedelta(days=91)
    _, old = shop(trial_start=past, trial_end=past + timedelta(days=90), documents_due_at=None)
    assert client.get("/pharmacy/queue", headers=auth_headers(old)).json()["detail"] == "pharmacy_blocked_unpaid"
    _, late = shop("shop-two", trial_start=now_ist_naive() - timedelta(days=80))
    assert client.get(f"{BASE}/status", headers=auth_headers(late)).json()["trial_banner"] is True


def test_only_own_pharmacy_staff(client, shop, auth_headers, make_hospital, make_user):
    assert client.get(f"{BASE}/status").status_code in (401, 403)
    other = make_user(make_hospital("Clinic"), role="admin", email="c@example.com")
    assert client.get(f"{BASE}/status", headers=auth_headers(other)).status_code == 404
    mine, user = shop()
    staff = make_user(mine, role="pharmacy", email="s@example.com")
    assert _up(client, auth_headers(staff)).status_code == 403

ADMIN_ONLY = [("GET", f"{BASE}/profile"), ("PATCH", f"{BASE}/profile"), ("POST", f"{BASE}/address-code"),
              ("POST", f"{BASE}/files"), ("GET", f"{BASE}/qr.png"), ("GET", f"{BASE}/counter-sign.pdf"),
              ("POST", f"{BASE}/assisted/1/files"), ("POST", "/admin/doctors"), ("POST", "/admin/medicines"),
              ("PATCH", "/admin/medicines/1"), ("POST", "/admin/medicine-import/confirm"),
              ("GET", "/billing/revenue-history/daily"), ("GET", "/billing/revenue-history/monthly")]


@pytest.mark.parametrize("method,path", ADMIN_ONLY)
def test_pharmacist_is_refused(client, shop, make_user, auth_headers, method, path):
    h, _ = shop()
    pharmacist = make_user(h, role="pharmacy", email="p@example.com")
    body = {"hospital_id": h.id, "name": "N", "email": "n@example.com", "phone": "9876543210", "role": "pharmacy"}
    kwargs = {} if method == "GET" else {"json": body}
    if path.endswith("/files"):
        kwargs = {"data": {"kind": "front_photo"}, "files": {"file": ("a.jpg", b"x", "image/jpeg")}}
    assert client.request(method, path, headers=auth_headers(pharmacist), **kwargs).status_code == 403


def test_admin_adds_unlimited_pharmacists_only(client, shop, auth_headers):
    h, user = shop()
    head = auth_headers(user)
    for n in range(6):
        body = {"hospital_id": h.id, "name": "Pharma Person", "email": f"p{n}@example.com",
                "phone": f"98765432{n:02d}", "role": "pharmacy", "title": ""}
        assert client.post("/admin/doctors", headers=head, json=body).status_code == 201
    body.update(role="receptionist", email="r@example.com", phone="9876500099")
    assert client.post("/admin/doctors", headers=head, json=body).status_code == 403


def test_address_and_mobile_need_otp(client, shop, auth_headers):
    h, user = shop()
    head = auth_headers(user)
    current = client.get(f"{BASE}/profile", headers=head).json()
    current.update(address="New Road", city="Ambala", state="Haryana")
    assert client.patch(f"{BASE}/profile", headers=head, json=current).json()["detail"].startswith("Verify")
    current = client.get(f"{BASE}/profile", headers=head).json()
    current["mobile"] = "9812345678"
    assert client.patch(f"{BASE}/profile", headers=head, json=current).json()["detail"].startswith("Verify")
    current = client.get(f"{BASE}/profile", headers=head).json()
    current["owner_name"] = "New Owner"
    assert client.patch(f"{BASE}/profile", headers=head, json=current).status_code == 200



def test_pharmacist_cannot_add_medicines_from_master_list(client, shop, make_user, auth_headers):
    h, _ = shop()
    head = auth_headers(make_user(h, role="pharmacy", email="ms@example.com"))
    r = client.post("/admin/master-select/medicines/add", headers=head, json={})
    assert r.status_code == 403 and r.json()["detail"] == "pharmacy_admin_only"