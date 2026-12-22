"""Deactivated hospitals, trials and plan end, through the real API."""
from datetime import timedelta

from app.models.credits import HospitalWallet
from app.utils.hospital_status import run_status_sweep
from app.utils.timezone import now_ist_naive
from conftest import DEFAULT_PASSWORD
from plan_helpers import plan_kwargs, scribe_hospital


def _login(client, captcha, email, password):
    return client.post("/auth/login", json={"email": email, "password": password, **captcha})


def test_deactivated_hospital_staff_see_the_plain_wrong_password_message(client, db, make_hospital, make_user, captcha):
    h = make_hospital("H", **plan_kwargs(db, "clinic", "plus"))
    u = make_user(h, "receptionist")
    ok = _login(client, captcha, u.email, DEFAULT_PASSWORD)
    assert ok.status_code == 200
    wrong = _login(client, captcha, u.email, "Wrong!Pass#9")
    h.is_active = False
    db.commit()
    blocked = _login(client, captcha, u.email, DEFAULT_PASSWORD)
    assert blocked.status_code == wrong.status_code == 401
    assert blocked.json() == wrong.json()                      # identical body: no mention of trial or deactivation
    text = blocked.text.lower()
    assert "trial" not in text and "deactivat" not in text and "plan" not in text


def test_existing_session_stops_at_the_next_request(client, db, make_hospital, make_user, auth_headers):
    h = make_hospital("H", **plan_kwargs(db, "clinic", "plus"))
    u = make_user(h, "receptionist")
    headers = auth_headers(u)
    assert client.get("/plan/me", headers=headers).status_code == 200
    h.is_active = False
    db.commit()
    assert client.get("/plan/me", headers=headers).status_code == 401


def test_ended_trial_deactivates_on_use_and_by_the_sweep(client, db, make_hospital, make_user, auth_headers):
    now = now_ist_naive()
    h = make_hospital("T", is_trial=True, trial_started_at=now - timedelta(days=8), trial_ends_at=now - timedelta(days=1),
                      **plan_kwargs(db, "clinic", "dictation"))
    u = make_user(h, "receptionist")
    assert client.get("/plan/me", headers=auth_headers(u)).status_code == 401      # check on use
    db.refresh(h)
    assert h.is_active is False and h.deactivation_reason == "trial_ended"
    live = make_hospital("T2", is_trial=True, trial_ends_at=now - timedelta(hours=1), **plan_kwargs(db, "clinic", "dictation"))
    assert run_status_sweep(db)["deactivated"] >= 1                                   # nightly sweep
    db.refresh(live)
    assert live.is_active is False


def test_trial_ends_when_the_1000_credit_pool_is_used_up(db, make_hospital):
    now = now_ist_naive()
    h = make_hospital("T", is_trial=True, trial_ends_at=now + timedelta(days=5), **plan_kwargs(db, "clinic", "dictation"))
    db.add(HospitalWallet(hospital_id=h.id, scribe_mode="dictation", pool_total_units=60000, pool_remaining_units=0))
    db.commit()
    run_status_sweep(db)
    db.refresh(h)
    assert h.is_active is False and h.deactivation_reason == "trial_ended"


def test_patient_portal_hospital_list_drops_a_deactivated_hospital(client, db, make_hospital):
    a = make_hospital("Alpha", is_active=True)
    b = make_hospital("Beta", is_active=True)
    names = lambda: {x["name"] for x in client.get("/portal/hospitals").json()}
    assert {"Alpha", "Beta"} <= names()
    b.is_active = False
    db.commit()
    assert "Beta" not in names() and "Alpha" in names()


def test_paid_plan_end_banner_and_grace(client, db, make_hospital, make_user, auth_headers):
    now = now_ist_naive()
    h = scribe_hospital(db, make_hospital, "clinic", "dictation")
    u = make_user(h, "admin")
    far = client.get("/plan/me", headers=auth_headers(u)).json()
    assert far["show_plan_end_banner"] is False and far["phase"] == "active"
    h.plan_end_date = now + timedelta(days=10)
    db.commit()
    near = client.get("/plan/me", headers=auth_headers(u)).json()
    assert near["show_plan_end_banner"] is True
    h.plan_end_date = now - timedelta(days=2)              # grace: everything but the scribe still works
    db.commit()
    grace = client.get("/plan/me", headers=auth_headers(u))
    assert grace.status_code == 200 and grace.json()["phase"] == "grace"
    h.plan_end_date = now - timedelta(days=10)             # past the grace days: deactivated, never erased
    db.commit()
    assert client.get("/plan/me", headers=auth_headers(u)).status_code == 401
    db.refresh(h)
    assert h.is_active is False and h.deactivation_reason == "plan_ended"