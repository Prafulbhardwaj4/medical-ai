"""Manage Staff: only plan roles, no Doctor once the limit is reached, system Doctor ID like XXXX-7F3A."""
import re
from pathlib import Path

from tests.plan_helpers import plan_kwargs

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def _doctor(hospital, n):
    return {"hospital_id": hospital.id, "name": "Asha Rao", "email": f"asha{n}@clinic.example",
            "phone": f"+9198765432{n:02d}", "registration_number": f"DMC-{n}", "role": "doctor"}


def test_clinic_basic_roles_limit_and_doctor_id(client, db, make_hospital, make_user, auth_headers):
    hospital = make_hospital("City Clinic", hospital_code="SK0007", **plan_kwargs(db, "clinic", "basic", 2))
    headers = auth_headers(make_user(hospital, "admin"))

    plan = client.get("/plan/me", headers=headers).json()
    assert plan["creatable_roles"] == ["doctor", "nurse", "receptionist"]
    assert (plan["usage"]["doctors"], plan["limits"]["doctors"]) == (1, 2)

    assert client.post("/admin/doctors", json=_doctor(hospital, 1), headers=headers).status_code == 201
    assert client.get("/plan/me", headers=headers).json()["usage"]["doctors"] == 2
    third = client.post("/admin/doctors", json=_doctor(hospital, 2), headers=headers)
    assert third.status_code == 403 and "2 doctors" in third.json()["detail"]

    staff = client.get("/admin/doctors", headers=headers).json()
    added = next(s for s in staff if s["role"] == "doctor")
    assert re.fullmatch(r"SK00-[0-9A-F]{4}", added["doctor_uid"])
    assert added["registration_number"] == "DMC-1"   # the medical council number stays as typed


def test_manage_staff_page_builds_options_from_the_plan():
    page = (FRONTEND / "pages" / "doctors.html").read_text(encoding="utf-8")
    assert "function doctorLimitReached()" in page
    assert "function applyPlanFilters()" in page
    assert "o.disabled = !ok" not in page
    assert 'df-radiology' not in page   # the Radiology filter button is gone