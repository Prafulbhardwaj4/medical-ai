"""Deactivate then reactivate must put a pharmacy back the way it was."""
from datetime import timedelta

from app.models.pharmacy import PharmacyProfile
from app.services import pharmacy_lifecycle
from app.utils.timezone import now_ist_naive

from tests.test_pharmacy_manage import admin  # noqa: F401  (fixture)
from tests.test_pharmacy_public import make_pharmacy  # noqa: F401  (fixture)

BASE = "/admin/sa/pharmacies"


def _act(client, headers, hospital, action):
    res = client.post(f"{BASE}/{hospital.id}/action", json={"action": action}, headers=headers)
    assert res.status_code == 200, res.text


def _profile(db, hospital):
    db.expire_all()
    return db.query(PharmacyProfile).filter(PharmacyProfile.hospital_id == hospital.id).one()


def test_activated_account_comes_back_active(client, db, admin, make_pharmacy):  # noqa: F811
    now = now_ist_naive()
    h = make_pharmacy(status="active", trial_start=now - timedelta(days=150), trial_end=now - timedelta(days=60))
    for action in ("deactivate", "deactivate", "reactivate"):
        _act(client, admin, h, action)
    p = _profile(db, h)
    assert p.status == "active"
    assert pharmacy_lifecycle.state(db, p)["blocked"] is None


def test_ended_trial_stays_ended(client, db, admin, make_pharmacy):  # noqa: F811
    now = now_ist_naive()
    h = make_pharmacy(status="trial", trial_start=now - timedelta(days=100), trial_end=now - timedelta(days=10))
    for action in ("deactivate", "reactivate"):
        _act(client, admin, h, action)
    p = _profile(db, h)
    assert p.status == "trial"
    assert pharmacy_lifecycle.state(db, p)["blocked"] == "unpaid"