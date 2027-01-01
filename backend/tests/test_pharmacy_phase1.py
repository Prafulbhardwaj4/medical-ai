import importlib.util
import os

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.pharmacy import PharmacyProfile
from app.utils.pharmacy_rules import clean_licence_no, clean_username


def _profile(hospital, **kw):
    data = dict(hospital_id=hospital.id, username="demo-one", licence_no="LIC-1", licence_holder="H",
                owner_name="O", mobile="9000000001", email="o@example.com",
                pharmacist_name="P", pharmacist_reg_no="R1")
    data.update(kw)
    return PharmacyProfile(**data)


@pytest.mark.parametrize("bad", ["abc", "a" * 31, "has space", "under_score", "../etc", "admin", "pharmacy-list", ""])
def test_bad_usernames_are_refused(bad):
    with pytest.raises(ValueError):
        clean_username(bad)


def test_username_and_licence_are_normalised():
    assert clean_username(" Sharma-Medicos ") == "sharma-medicos"
    assert clean_licence_no(" up 20b/123 ") == "UP20B/123"


@pytest.mark.parametrize("second", [
    {"username": "demo-one", "licence_no": "LIC-2"},
    {"username": "demo-two", "licence_no": "LIC-1"},
    {"username": "demo-two", "licence_no": "LIC-2", "status": "free"},
])
def test_database_refuses_duplicates_and_bad_status(db, make_hospital, second):
    first, other = make_hospital(facility_type="pharmacy"), make_hospital(facility_type="pharmacy")
    db.add(_profile(first))
    db.commit()
    db.add(_profile(other, **second))
    with pytest.raises(IntegrityError):
        db.commit()


def test_pharmacies_stay_out_of_hospital_lists(client, make_hospital, make_user, auth_headers):
    home = make_hospital("Home Clinic", city="Agra", state="Delhi")
    make_hospital("Other Clinic", city="Agra", state="Delhi")
    make_hospital("Some Pharmacy", facility_type="pharmacy", city="Bijnor", state="Uttar Pradesh")
    headers = auth_headers(make_user(home, "doctor"))
    for url, h in [("/portal/hospitals", None), ("/portal/hospitals/states", None),
                   ("/portal/hospitals/cities", None), ("/referrals/target-hospitals", headers),
                   ("/referrals/target-states", headers), ("/referrals/target-cities", headers)]:
        res = client.get(url, headers=h)
        assert res.status_code == 200, url
        assert "Pharmacy" not in res.text and "Bijnor" not in res.text and "Uttar" not in res.text, url


def test_seed_is_repeatable(db):
    path = os.path.join(os.path.dirname(__file__), "..", "scripts", "seed_pharmacy.py")
    spec = importlib.util.spec_from_file_location("seed_pharmacy", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert len(mod.seed(db)) == 3
    assert mod.seed(db) == []