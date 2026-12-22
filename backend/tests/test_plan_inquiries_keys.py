"""POST /plan-inquiries: the home-page inquiry buttons. Known facility types and plan codes are accepted, anything else is rejected."""
import pytest

from app.models.plan_inquiry import PlanInquiry
from plan_helpers import plan_kwargs

GOOD = [
    ("clinic", "basic"), ("clinic", "plus"), ("clinic", "dictation"), ("clinic", "consultation"),
    ("nursing_home", "basic"), ("nursing_home", "dictation"), ("nursing_home", "consultation"),
    ("hospital", "basic"), ("hospital", "dictation"), ("hospital", "consultation"),
    ("clinic", None), ("nursing_home", None), ("hospital", None),
    ("enterprise", None),
]


def _payload(facility_type, plan_code=None, **over):
    body = {
        "facility_type": facility_type, "plan_code": plan_code,
        "hospital_name": "Test Hospital", "contact_name": "Test Person",
        "contact_phone": "+919876543210", "contact_email": "person@example.com",
        "state": "Haryana", "city": "Ambala", "preferred_language": "Hindi",
        "message": "[Demo request]",
    }
    body.update(over)
    return body


@pytest.fixture(autouse=True)
def _plans(db):
    plan_kwargs(db)  # seeds the plan data


@pytest.mark.parametrize("facility_type,code", GOOD)
def test_known_plans_are_accepted(client, db, facility_type, code):
    r = client.post("/plan-inquiries", json=_payload(facility_type, code))
    assert r.status_code == 200, r.text
    row = db.query(PlanInquiry).one()
    assert row.requested_facility_type == facility_type
    assert row.requested_plan_code == (None if facility_type == "enterprise" else code)


@pytest.mark.parametrize("facility_type,code", [
    ("clinic", "premium"), ("clinic", "Basic"), ("clinic", "pilot_1"), ("nursing_home", "plus"),
    ("tier", None), ("foundation", None), ("", None), ("Clinic", None),
])
def test_unknown_plan_is_rejected(client, db, facility_type, code):
    r = client.post("/plan-inquiries", json=_payload(facility_type, code))
    assert r.status_code == 400
    assert r.json()["detail"] == "Invalid plan"
    assert db.query(PlanInquiry).count() == 0


@pytest.mark.parametrize("over,detail", [
    ({"contact_phone": "123"}, "Please enter a valid phone number"),
    ({"contact_email": "not-an-email"}, "Please enter a valid email address"),
    ({"hospital_name": "   "}, "Hospital, contact name and phone are required"),
    ({"message": "x" * 1001}, "One of the fields is too long"),
])
def test_bad_contact_details_are_rejected(client, db, over, detail):
    r = client.post("/plan-inquiries", json=_payload("clinic", "basic", **over))
    assert r.status_code == 400 and r.json()["detail"] == detail
    assert db.query(PlanInquiry).count() == 0