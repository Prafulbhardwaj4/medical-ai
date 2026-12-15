"""POST /plan-inquiries: marketing plan keys (new and old) are accepted, unknown keys are rejected."""
import pytest

from app.models.plan_inquiry import PlanInquiry

NEW_KEYS = [
    "clinic_basic", "clinic_plus", "clinic_dictation", "clinic_consultation",
    "nursing_home_basic", "nursing_home_dictation", "nursing_home_full_recording",
    "hospital_basic", "hospital_dictation", "hospital_full_recording",
    "enterprise",
]
OLD_KEYS = ["foundation", "growth", "scale"]  # "enterprise" is already in NEW_KEYS


def _payload(tier, **over):
    body = {
        "requested_tier": tier, "billing_period": "yearly",
        "hospital_name": "Test Hospital", "contact_name": "Test Person",
        "contact_phone": "+919876543210", "contact_email": "person@example.com",
        "state": "Haryana", "city": "Ambala", "preferred_language": "Hindi",
        "message": "[Demo request]",
    }
    body.update(over)
    return body


@pytest.mark.parametrize("key", NEW_KEYS + OLD_KEYS)
def test_known_plan_keys_are_accepted(client, db, key):
    r = client.post("/plan-inquiries", json=_payload(key))
    assert r.status_code == 200, r.text
    row = db.query(PlanInquiry).one()
    assert row.requested_tier == key
    assert row.billing_period == "yearly"


@pytest.mark.parametrize("key", ["clinic", "clinic_premium", "Clinic_Basic", "pilot_1", ""])
def test_unknown_plan_key_is_rejected(client, db, key):
    r = client.post("/plan-inquiries", json=_payload(key))
    assert r.status_code == 400
    assert r.json()["detail"] == "Invalid plan"
    assert db.query(PlanInquiry).count() == 0


def test_billing_period_is_still_validated(client, db):
    r = client.post("/plan-inquiries", json=_payload("clinic_basic", billing_period="weekly"))
    assert r.status_code == 400
    assert db.query(PlanInquiry).count() == 0