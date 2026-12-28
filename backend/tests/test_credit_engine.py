"""Credit engine: per-second deduction, monthly allowance, calendar-month reset, rollover, 7-credit overage,
top-ups, expiry at plan-year end, extra-doctor pool growth, 0.5 display rounding, trial end."""
from datetime import datetime, timedelta

import pytest

from app.models.credits import CreditLedger, CreditTopup
from app.models.plan import Plan
from app.utils import credit_engine as ce
from app.utils.plan_seed import seed_plans

U = ce.U


def _hospital(db, make_hospital, ftype, code, doctors, start, months=12, trial=False):
    seed_plans(db)
    plan = db.query(Plan).filter(Plan.facility_type == ftype, Plan.code == code).first()
    h = make_hospital(facility_type=ftype, plan_id=plan.id, doctors_allowed=doctors,
                      plan_start_date=start, plan_end_date=start + timedelta(days=365), is_active=True)
    if trial:
        h.is_trial, h.trial_started_at, h.trial_ends_at = True, start, start + timedelta(days=7)
        h.plan_start_date = h.plan_end_date = None
    db.commit()
    ce.grant_plan_credits(db, h, now=start)
    return h


def test_dictation_pool_and_first_month_allowance(db, make_hospital):
    start = datetime(2026, 12, 20, 10, 0)           # plan starts mid-month
    h = _hospital(db, make_hospital, "clinic", "dictation", 1, start)
    w = ce.get_wallet(db, h)
    assert w.pool_remaining_units == 72000 * U
    s = ce.wallet_summary(db, h, now=start)
    assert s["credits_left"] == 72000
    w = ce.get_wallet(db, h)
    assert w.allowance_units == 6000 * U            # full 6,000 straight away


def test_dictation_five_credits_per_minute_per_second(db, make_hospital):
    start = datetime(2026, 12, 1, 9, 0)
    h = _hospital(db, make_hospital, "clinic", "dictation", 1, start)
    r = ce.bill_seconds(db, h, 12, now=start)
    w = ce.get_wallet(db, h)
    assert r["units"] == 60                         # 12 s = 1 credit
    assert w.pool_remaining_units == 72000 * U - 60 and w.allowance_units == 6000 * U - 60
    ce.bill_seconds(db, h, 60, now=start)           # 1 minute = 5 credits
    assert ce.get_wallet(db, h).allowance_units == 6000 * U - 60 - 300


def test_overage_seven_credits_then_month_reset_and_rollover(db, make_hospital):
    start = datetime(2026, 12, 1, 9, 0)
    h = _hospital(db, make_hospital, "clinic", "dictation", 1, start)
    ce.bill_seconds(db, h, 1, now=start)
    w = ce.get_wallet(db, h)
    w.allowance_units = 5                           # allowance nearly gone
    db.commit()
    r = ce.bill_seconds(db, h, 3, now=start)        # 1 s from allowance (5 units), 2 s at 7 units
    assert r["units"] == 5 + 14
    w = ce.get_wallet(db, h)
    assert w.allowance_units == 0
    buckets = [row.bucket for row in db.query(CreditLedger).filter_by(kind="deduction").order_by(CreditLedger.id)]
    assert "overage" in buckets
    # next calendar month: allowance back to 6,000 (not on the 30th/31st)
    nxt = datetime(2027, 1, 1, 0, 5)
    ce.bill_seconds(db, h, 1, now=nxt)
    assert ce.get_wallet(db, h).allowance_units == 6000 * U - 5
    # unused allowance rolls over: 75 of 100 used -> 125 next month (scaled)
    w = ce.get_wallet(db, h)
    w.allowance_units = 25 * U
    w.allowance_month = "2027-01"
    db.commit()
    ce.bill_seconds(db, h, 1, now=datetime(2027, 2, 2, 8, 0))
    assert ce.get_wallet(db, h).allowance_units == 25 * U + 6000 * U - 5


def test_topup_used_after_pool_and_expires_at_plan_year_end(db, make_hospital, make_user):
    start = datetime(2026, 12, 1, 9, 0)
    h = _hospital(db, make_hospital, "clinic", "dictation", 1, start)
    admin = make_user(h, "admin")
    w = ce.get_wallet(db, h)
    w.pool_remaining_units, w.allowance_units = 0, 0
    db.commit()
    assert ce.bill_seconds(db, h, 10, now=start)["exhausted"] is True
    t = ce.add_topup(db, h, admin, size_key="small", now=start)
    assert t.units_remaining == 2000 * U
    r = ce.bill_seconds(db, h, 12, now=start)       # top-ups use the normal 5 credits/min
    assert r["units"] == 60 and not r["exhausted"]
    end = start + timedelta(days=365)
    ce.bill_seconds(db, h, 1, now=end + timedelta(seconds=1))
    db.refresh(t)
    assert t.units_remaining == 0
    assert db.query(CreditLedger).filter_by(kind="expiry").count() >= 1


def test_consultation_exact_seconds_and_half_credit_display(db, make_hospital):
    start = datetime(2026, 12, 1, 9, 0)
    h = _hospital(db, make_hospital, "clinic", "consultation", 1, start)
    assert ce.get_wallet(db, h).pool_remaining_units == 30000 * U
    ce.bill_seconds(db, h, 270, now=start)          # 4.5 minutes
    s = ce.wallet_summary(db, h, now=start)
    assert s["credits_left"] == 29995.5
    ce.bill_seconds(db, h, 1, now=start)            # 1 more second
    assert ce.wallet_summary(db, h, now=start)["credits_left"] == 29995.0   # rounded DOWN to the 0.5 step
    assert ce.get_wallet(db, h).pool_remaining_units == 30000 * U - 271


def test_extra_doctor_grows_pool_and_allowance(db, make_hospital):
    start = datetime(2026, 12, 1, 9, 0)
    h = _hospital(db, make_hospital, "clinic", "dictation", 1, start)
    ce.wallet_summary(db, h, now=start)
    h.doctors_allowed = 2
    db.commit()
    assert ce.on_doctor_count_changed(db, h, 1, 2, now=start)
    w = ce.get_wallet(db, h)
    assert w.pool_remaining_units == 144000 * U and w.allowance_units == 12000 * U
    # Consultation: adds the plan difference (35,000 - 30,000)
    h2 = _hospital(db, make_hospital, "clinic", "consultation", 1, start)
    h2.doctors_allowed = 2
    db.commit()
    ce.on_doctor_count_changed(db, h2, 1, 2, now=start)
    assert ce.get_wallet(db, h2).pool_remaining_units == 35000 * U


def test_trial_1000_credits_ends_hospital(db, make_hospital):
    start = datetime(2026, 12, 1, 9, 0)
    h = _hospital(db, make_hospital, "clinic", "dictation", 1, start, trial=True)
    assert ce.get_wallet(db, h).pool_remaining_units == 1000 * U
    r = ce.bill_seconds(db, h, 12 * 1000, now=start + timedelta(hours=1))   # 1,000 credits = 12,000 s
    assert r["exhausted"] is True
    db.refresh(h)
    assert h.is_active is False and h.deactivation_reason == "trial_ended"


def test_meter_pause_and_cap():
    t = [0.0]
    assert ce.DICTATION_CAP_SECONDS == 120
    m = ce.RecordingMeter(cap_seconds=ce.DICTATION_CAP_SECONDS, clock=lambda: t[0])
    t[0] = 10.0
    m.pause()
    t[0] = 500.0                                    # paused: not counted
    m.resume()
    t[0] = 505.5
    assert m.due() == 15 and m.due(final=True) == 16
    t[0] = 9999.0
    assert m.due(final=True) == 120 and m.cap_reached()


def test_topup_request_flow(db, make_hospital, make_user):
    start = datetime(2026, 12, 1, 9, 0)
    h = _hospital(db, make_hospital, "clinic", "dictation", 1, start)
    admin = make_user(h, "admin")
    req = ce.request_topup(db, h, admin, "medium")
    assert ce.wallet_summary(db, h, now=start)["pending_topup"]["credits"] == 5000
    with pytest.raises(ValueError):
        ce.request_topup(db, h, admin, "small")     # one waiting request at a time
    ce.add_topup(db, h, admin, request_id=req.id, now=start)
    assert ce.wallet_summary(db, h, now=start)["pending_topup"] is None
    assert db.query(CreditTopup).count() == 1


def test_credits_endpoints_wallet_and_topup_request(db, make_hospital, make_user):
    """The admin's wallet and top-up request routes, on a small app so this test needs only the credits router."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.routers import credits
    from app.utils.auth import get_current_doctor

    start = datetime.utcnow() - timedelta(days=1)
    h = _hospital(db, make_hospital, "clinic", "consultation", 1, start)
    admin = make_user(h, "admin")
    app = FastAPI()
    app.include_router(credits.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_doctor] = lambda: admin
    c = TestClient(app)
    w = c.get("/credits/wallet").json()
    assert w["credits_left"] == 30000 and len(w["packs"]) == 3
    r = c.post("/credits/topup-request", json={"size": "large"})
    assert r.status_code == 200 and r.json()["price"] == 16000
    assert c.post("/credits/topup-request", json={"size": "small"}).status_code == 400
    assert c.get("/credits/wallet").json()["pending_topup"]["credits"] == 10000