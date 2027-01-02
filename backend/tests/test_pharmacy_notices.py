from datetime import timedelta

import pytest

from app.config import settings
from app.models.notification import Notification
from app.models.pharmacy import PharmacyProfile
from app.models.superadmin_event import SuperAdminEvent
from app.services import pharmacy_daily, pharmacy_lifecycle, pharmacy_public, pharmacy_tiers
from app.utils.timezone import ist_today, now_ist_naive

GRACE = timedelta(days=settings.PHARMACY_GRACE_DAYS)
SECOND = timedelta(seconds=1)


@pytest.fixture()
def shop(db, make_hospital):
    def _make(tier="free_trial"):
        h = make_hospital("Shop", facility_type="pharmacy")
        p = PharmacyProfile(hospital_id=h.id, username="shop-one", licence_no="L1", licence_holder="H",
                            owner_name="O", mobile="9000000001", email="", pharmacist_name="P",
                            pharmacist_reg_no="R")
        pharmacy_tiers.assign(db, p, tier, now_ist_naive(), action="created")
        db.add(p)
        db.commit()
        p.documents_due_at = None  # documents are tested elsewhere
        db.commit()
        return p
    return _make


def _code(p, now):
    notice = pharmacy_lifecycle.notice(p, now)
    return notice and notice["code"]


def test_trial_day_80_90_and_grace(db, shop):
    p = shop()
    start, end = p.trial_start, p.trial_end
    assert _code(p, start + timedelta(days=78)) is None
    assert _code(p, start + timedelta(days=79)) == "trial_ending"
    p.trial_banner_off = True
    assert _code(p, start + timedelta(days=79)) is None
    assert pharmacy_lifecycle.state(db, p, end)["blocked"] == "unpaid"
    assert _code(p, end) == "trial_ended"  # the switch does not hide an ended trial
    assert pharmacy_public._grace_state(p, end) is True
    assert _code(p, end + GRACE) == "trial_closed"
    assert pharmacy_public._grace_state(p, end + GRACE) is None


def test_foundation_renewal_notice_expiry_and_grace(db, shop):
    p = shop("foundation")
    now = now_ist_naive()
    end = p.paid_until = now + timedelta(days=20)
    db.commit()
    week = end - timedelta(days=7)
    assert _code(p, week - SECOND) is None and pharmacy_daily.run(db, week - SECOND) == 0
    assert _code(p, week) == "renewal_due"
    assert pharmacy_lifecycle.state(db, p, week)["blocked"] is None
    assert pharmacy_daily.run(db, week) == 1
    assert pharmacy_daily.run(db, week) == 0  # once a day
    assert db.query(SuperAdminEvent).filter_by(event_type="pharmacy_renewal").count() == 1
    assert db.query(Notification).filter_by(type="pharmacy_renewal").count() == 1
    assert _code(p, end) == "renewal_overdue"
    assert pharmacy_lifecycle.state(db, p, end)["blocked"] == "unpaid"
    assert pharmacy_public._grace_state(p, end) is True
    assert pharmacy_daily.run(db, end) == 1
    assert _code(p, end + GRACE) == "renewal_closed"
    assert pharmacy_daily.run(db, end + GRACE) == 0


@pytest.mark.parametrize("lapsed_days", [1, 200])
def test_payment_reactivates(client, db, shop, make_user, auth_headers, lapsed_days):
    p = shop("foundation")
    p.paid_until = now_ist_naive() - timedelta(days=lapsed_days)
    db.commit()
    admin = auth_headers(make_user(None, "super_admin"))
    r = client.post(f"/admin/sa/pharmacies/{p.hospital_id}/payment", headers=admin,
                    json={"amount": "1000", "paid_on": ist_today().isoformat()})
    assert r.status_code == 200 and r.json()["notice"] is None
    db.expire_all()
    assert pharmacy_lifecycle.state(db, p)["blocked"] is None
    entry = pharmacy_public.visible(db, p.username)[0]
    assert entry.grace is False


def test_old_activated_account_gets_no_notice(db, shop):
    p = shop()
    p.status, p.trial_start = "active", now_ist_naive() - timedelta(days=200)
    p.trial_end = p.trial_start + timedelta(days=90)
    db.commit()
    assert _code(p, now_ist_naive()) is None
    assert pharmacy_daily.run(db) == 0