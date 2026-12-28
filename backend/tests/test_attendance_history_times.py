"""Attendance history shows both the present time and the off-duty time."""
from datetime import timedelta
from pathlib import Path

from app.models.attendance import AttendanceRecord
from app.utils.timezone import ist_today, now_ist_naive

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_history_has_both_times(client, db, make_hospital, make_user, auth_headers):
    hospital = make_hospital("H")
    admin = make_user(hospital, "admin")
    start = (now_ist_naive() - timedelta(days=2)).replace(hour=9, minute=0, second=0, microsecond=0)
    gave_time = make_user(hospital, "nurse", name="Gave Time")
    no_time = make_user(hospital, "receptionist", name="No Time")
    # Both were left "present" two days ago and nobody opened the attendance list since.
    for user, expected in ((gave_time, start.replace(hour=18)), (no_time, None)):
        db.add(AttendanceRecord(doctor_id=user.id, hospital_id=hospital.id, date=ist_today() - timedelta(days=2),
                                status="present", marked_by=user.id, shift_started_at=start, created_at=start,
                                expected_off_duty_at=expected))
    db.commit()

    res = client.get("/doctors/attendance/history", headers=auth_headers(admin))

    assert res.status_code == 200, res.text
    rows = {r["doctor_id"]: r for r in res.json()}
    assert rows[gave_time.id]["status"] == "off_duty"
    assert rows[gave_time.id]["shift_started_at"] == start.isoformat()
    assert rows[gave_time.id]["shift_ended_at"] == start.replace(hour=18).isoformat()
    assert rows[no_time.id]["status"] == "off_duty"
    assert rows[no_time.id]["shift_ended_at"] is None       # unknown, so nothing is made up


def test_history_table_fits_a_phone():
    page = (FRONTEND / "pages" / "attendance.html").read_text(encoding="utf-8")
    assert 'class="data-table responsive-cards"' in page
    assert 'data-label="Off Duty At"' in page