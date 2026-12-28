"""Gap between appointments = slot minutes / patients allowed, never under 4 minutes."""
from datetime import timedelta
from pathlib import Path

import pytest

from app.models.doctor_slot import DoctorSlot
from app.routers.portal_appointments import _estimated_slot_datetime
from app.utils.timezone import now_ist_naive


def _save(client, headers, capacity, minutes):
    return client.post("/doctor-slots/template", headers=headers, json={
        "weekdays": [0, 1, 2, 3, 4, 5, 6], "morning_times": ["10:00"], "afternoon_times": [], "evening_times": [],
        "custom_windows": {"10:00": minutes}, "capacity_mode": "same", "capacity_same": capacity,
        "capacity_morning": 1, "capacity_afternoon": 1, "capacity_evening": 1,
    })


def _tomorrow(db, doctor):
    db.expire_all()
    day = now_ist_naive().date() + timedelta(days=1)
    return db.query(DoctorSlot).filter(DoctorSlot.doctor_id == doctor.id, DoctorSlot.slot_date == day).one()


def _gap(slot):
    return (_estimated_slot_datetime(slot, 2) - _estimated_slot_datetime(slot, 1)).total_seconds() / 60


@pytest.mark.parametrize("capacity,gap", [(10, 12), (20, 6), (30, 4)])
def test_gap_follows_slot_length_and_capacity(client, db, make_hospital, make_user, auth_headers, capacity, gap):
    doctor = make_user(make_hospital(), "doctor")
    assert _save(client, auth_headers(doctor), capacity, 120).status_code == 200
    assert _gap(_tomorrow(db, doctor)) == gap


def test_under_four_minutes_is_refused(client, make_hospital, make_user, auth_headers):
    doctor = make_user(make_hospital(), "doctor")
    assert _save(client, auth_headers(doctor), 31, 120).status_code == 400


def test_a_booked_slot_takes_the_new_length(client, db, make_hospital, make_user, auth_headers):
    doctor = make_user(make_hospital(), "doctor")
    assert _save(client, auth_headers(doctor), 10, 60).status_code == 200
    slot = _tomorrow(db, doctor)
    slot.booked_count = 1
    db.commit()
    assert _save(client, auth_headers(doctor), 30, 120).status_code == 200
    slot = _tomorrow(db, doctor)
    assert (slot.window_minutes, slot.capacity) == (120, 30)


def test_doctor_page_uses_the_same_rules():
    page = (Path(__file__).resolve().parents[2] / "frontend/pages/doctor-slots.html").read_text(encoding="utf-8")
    assert "MIN_MINUTES_PER_PATIENT = 4;" in page
    assert "selectedTimes[period].forEach(ct =>" in page