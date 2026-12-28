from pathlib import Path

from tests.plan_helpers import plan_kwargs

PAGE = Path(__file__).resolve().parents[2] / "frontend" / "pages" / "receptionist.html"


def test_overlapping_slots_refused(client, make_hospital, make_user, auth_headers):
    doctor = make_user(make_hospital(), "doctor")
    res = client.post("/doctor-slots/template", headers=auth_headers(doctor), json={
        "weekdays": [0], "morning_times": ["10:00", "10:30"]})
    assert res.status_code == 400


def test_basic_clinic_cannot_refund_pharmacy(client, db, make_hospital, make_user, auth_headers):
    user = make_user(make_hospital(**plan_kwargs(db, "clinic", "basic")), "receptionist")
    res = client.post("/refunds", headers=auth_headers(user), json={
        "patient_id": 1, "source_type": "pharmacy", "amount": 10, "channel": "cash"})
    assert res.status_code == 403


def test_receptionist_page_regressions():
    html = PAGE.read_text(encoding="utf-8")
    assert '<div id="staff-attendance"></div>\n      </div>' in html
    assert "let emergencyWardAvailable" not in html



def test_minimum_four_minutes_per_patient(client, make_hospital, make_user, auth_headers):
    doctor = make_user(make_hospital(), "doctor")

    def save(patients):
        return client.post("/doctor-slots/template", headers=auth_headers(doctor), json={
            "weekdays": [0], "morning_times": ["10:00"], "custom_windows": {"10:00": 120},
            "capacity_same": patients})

    assert save(30).status_code == 200
    assert save(31).status_code == 400