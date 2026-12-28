"""Clinic Basic (no lab) shows Diagnoses only: no test analytics from the API or the admin UI."""
import json
from pathlib import Path

import pytest

from app.models.consultation import Consultation
from tests.plan_helpers import plan_kwargs

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


@pytest.mark.parametrize("code,expected_tests", [
    ("basic", []),
    ("plus", [{"name": "Cbc", "count": 1}]),
])
def test_admin_dashboard_tests_follow_plan(client, db, make_hospital, make_user, make_patient,
                                           auth_headers, code, expected_tests):
    hospital = make_hospital(f"Clinic {code}", **plan_kwargs(db, "clinic", code))
    admin = make_user(hospital, "admin")
    patient = make_patient(hospital)
    db.add(Consultation(token_number=f"T-{code}", patient_id=patient.id, doctor_id=admin.id,
                        diagnosis="Fever", tests=json.dumps(["CBC"])))
    db.commit()

    res = client.get("/consultations/admin-dashboard", headers=auth_headers(admin))

    assert res.status_code == 200, res.text
    assert res.json()["top_tests"] == expected_tests
    assert res.json()["top_diagnoses"] == [{"name": "Fever", "count": 1}]


def test_admin_ui_marks_test_parts_as_lab_only():
    page = (FRONTEND / "pages" / "analytics.html").read_text(encoding="utf-8")
    nav = (FRONTEND / "js" / "nav-admin.js").read_text(encoding="utf-8")
    assert '<span data-feature="lab">Tests & </span>Diagnoses' in page
    assert '<div class="card" data-feature="lab">' in page
    assert 'labelWithout: { feature: "lab", label: "Diagnoses" }' in nav