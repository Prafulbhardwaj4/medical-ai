import json
from datetime import timedelta

import pytest

from app.models.hospital_medicine import HospitalMedicine
from app.models.medicine_batch import MedicineBatch
from app.models.pharmacy import PharmacyFile, PharmacyProfile
from app.services import storage
from app.utils.rate_limit import FailureThrottle
from app.utils.timezone import ist_today, now_ist_naive

BASE = "/public/pharmacies"


@pytest.fixture(autouse=True)
def _reset_misses():
    FailureThrottle.reset_all_memory()


@pytest.fixture()
def make_pharmacy(db, make_hospital):
    def _make(username="demo-one", price=30.0, **profile):
        h = make_hospital(f"Shop {username}", facility_type="pharmacy", city="Bijnor",
                          state="Uttar Pradesh", address="Civil Lines")
        data = dict(hospital_id=h.id, username=username, licence_no=f"LIC-{username}", licence_holder="H",
                    owner_name="O", mobile="9000000001", email="o@example.com", pharmacist_name="P",
                    pharmacist_reg_no="R1", status="active")
        data.update(profile)
        db.add(PharmacyProfile(**data))
        for name, schedule, qty, days in [("Dolo", "otc", 48213, 300), ("Expired", "otc", 7, -2),
                                          ("Empty", "otc", 0, 300), ("Hidden", "h1", 9, 300)]:
            m = HospitalMedicine(hospital_id=h.id, generic_name=name, schedule=schedule, dosage_forms="Tablet",
                                 price_per_pack=price, pack_size=10, stock_quantity=qty)
            db.add(m)
            db.flush()
            db.add(MedicineBatch(medicine_id=m.id, hospital_id=h.id, batch_number="SECRETBATCH",
                                 quantity=qty, expiry_date=ist_today() + timedelta(days=days)))
        db.commit()
        return h
    return _make


def _add_file(db, user, hospital, kind):
    db.add(PharmacyFile(hospital_id=hospital.id, kind=kind, storage_key="SECRETKEY", thumb_key="t.webp",
                        medium_key="m.webp", consent_by=user.id, consent_at=now_ist_naive(),
                        consent_text="ok", uploaded_by=user.id))
    db.commit()


def _keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _keys(v)


def test_no_private_data_in_any_response(client, db, make_pharmacy, make_user, make_patient):
    h = make_pharmacy()
    make_patient(h, name="SECRETPATIENT")
    for kind in ("front_photo", "licence_copy"):
        _add_file(db, make_user(h, "admin"), h, kind)
    where = "state=Uttar Pradesh&city=Bijnor"
    for url in ["/states", "/cities?state=Uttar Pradesh", "/search/pharmacies?q=shop",
                f"/search/medicines?q=dolo&{where}", "/demo-one", "/demo-one/details"]:
        res = client.get(BASE + url)
        assert res.status_code == 200, url
        body = json.dumps(res.json())
        for secret in ("SECRET", "48213", "licence_copy"):
            assert secret not in body, (url, secret)
        for key in _keys(res.json()):
            assert key != "id" and not key.endswith("_id"), (url, key)
            assert not any(w in key for w in ("stock", "batch", "cost", "supplier", "quantity")), (url, key)
        assert res.headers["content-security-policy"].startswith("default-src 'none'")
        assert "max-age" in res.headers["cache-control"]


def test_availability_and_hidden_schedules(client, make_pharmacy):
    make_pharmacy()
    items = client.get(f"{BASE}/demo-one").json()["items"]
    assert {i["name"]: i["available"] for i in items} == {"Dolo": True, "Expired": False, "Empty": False}


def test_search_sorts_and_skips_unavailable(client, make_pharmacy):
    make_pharmacy("demo-one", price=50)
    make_pharmacy("demo-two", price=20)
    url = f"{BASE}/search/medicines?state=Uttar Pradesh&city=bijnor"
    assert [i["price"] for i in client.get(f"{url}&q=dolo").json()["items"]] == [20, 50]
    assert [i["price"] for i in client.get(f"{url}&q=dolo&sort=price_desc").json()["items"]] == [50, 20]
    for q in ("expired", "hidden", "%%", "__"):
        assert client.get(url, params={"q": q, "state": "Uttar Pradesh", "city": "Bijnor"}).json()["total"] == 0


@pytest.mark.parametrize("profile", [
    {"status": "inactive"},
    {"public_page_enabled": False},
    {"documents_due_at": now_ist_naive() - timedelta(days=1)},
    {"status": "grace", "trial_end": now_ist_naive() - timedelta(days=31)},
])
def test_hidden_looks_exactly_like_missing(client, make_pharmacy, profile):
    make_pharmacy(**profile)
    missing = client.get(f"{BASE}/no-such-shop")
    for url in ("/demo-one", "/demo-one/details", "/demo-one/photos/front/thumb", "/x"):
        res = client.get(BASE + url)
        assert (res.status_code, res.json()) == (404, missing.json()), url
        assert res.headers["cache-control"] == "no-store"
    assert client.get(f"{BASE}/states").json() == []


def test_grace_page_is_marked_stale_and_unlisted(client, make_pharmacy):
    make_pharmacy(status="grace", trial_end=now_ist_naive() - timedelta(days=5))
    page = client.get(f"{BASE}/demo-one").json()
    assert page["stale"] and all(i["available"] is None for i in page["items"])
    assert client.get(f"{BASE}/states").json() == []


def test_order_is_stable_for_a_seed_and_pages_are_capped(client, make_pharmacy):
    for n in range(6):
        make_pharmacy(f"demo-{n}")
    url = f"{BASE}/search/pharmacies?q=shop"
    order = lambda s: [i["username"] for i in client.get(f"{url}&seed={s}").json()["items"]]
    assert order("abc") == order("abc")
    assert len({tuple(order(s)) for s in "abcdef"}) > 1
    assert client.get(f"{url}&page_size=51").status_code == 422


def test_city_list(client, make_pharmacy):
    make_pharmacy()
    res = client.get(BASE, params={"state": "Uttar Pradesh", "city": "Bijnor"}).json()
    assert [i["username"] for i in res["items"]] == ["demo-one"] and res["seed"]


def test_photos(client, db, make_pharmacy, make_user, monkeypatch):
    h = make_pharmacy()
    user = make_user(h, "admin")
    for kind in ("front_photo", "licence_copy"):
        _add_file(db, user, h, kind)
    monkeypatch.setattr(storage, "get_bytes", lambda key: b"img")
    assert client.get(f"{BASE}/demo-one/photos/front/thumb").content == b"img"
    for kind in ("licence", "licence_copy", "owner"):
        assert client.get(f"{BASE}/demo-one/photos/{kind}/thumb").status_code == 404


def test_guessing_usernames_gets_blocked(client):
    codes = [client.get(f"{BASE}/guess-{n}").status_code for n in range(32)]
    assert codes[:30] == [404] * 30 and codes[-1] == 429


def test_general_rate_limit(client):
    assert 429 in [client.get(f"{BASE}/states").status_code for _ in range(125)]