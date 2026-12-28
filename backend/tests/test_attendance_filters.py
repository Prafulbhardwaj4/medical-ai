"""Attendance filters offer only the roles of the hospital's plan."""
from pathlib import Path

import pytest

from tests.plan_helpers import plan_kwargs

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


@pytest.mark.parametrize("facility,code,roles", [
    ("clinic", "basic", {"doctor", "receptionist", "nurse"}),
    ("clinic", "plus", {"doctor", "receptionist", "nurse", "lab", "pharmacy"}),
    ("hospital", "basic", {"doctor", "receptionist", "nurse", "lab", "pharmacy", "assistant"}),
])
def test_plan_roles_that_drive_the_filters(client, db, make_hospital, make_user, auth_headers,
                                           facility, code, roles):
    hospital = make_hospital("H", **plan_kwargs(db, facility, code))
    res = client.get("/plan/me", headers=auth_headers(make_user(hospital, "admin")))
    assert set(res.json()["creatable_roles"]) == roles


def test_attendance_page_filters_follow_the_plan():
    page = (FRONTEND / "pages" / "attendance.html").read_text(encoding="utf-8")
    assert "applyPlanRoles(plan.creatable_roles)" in page
    assert "['sf-mobile-select', 'hist-role']" in page
    assert 'id="sf-assistant"' in page
    assert 'id="sf-radiology"' not in page