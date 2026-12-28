"""Patient portal: Records uses the patient session, each tab has its own tour, Settings is per audience."""
from pathlib import Path

from app.utils.portal_auth import create_portal_access_token

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def _read(path):
    return (FRONTEND / path).read_text(encoding="utf-8")


def test_records_is_a_patient_portal_page():
    assert "my-(health|appointments|records)" in _read("js/api.js")
    assert "my-(health|appointments|records)" in _read("js/legal.js")


def test_finishing_the_home_tour_does_not_finish_the_appointments_tour(client, make_portal_account):
    account = make_portal_account()
    headers = {"Authorization": f"Bearer {create_portal_access_token(account.id)}"}
    assert client.post("/tutorials/status/patient/complete?page=my-health", headers=headers).status_code == 200

    def done(page):
        return client.get(f"/tutorials/status/patient?page={page}", headers=headers).json()["completed"]

    assert done("my-health") is True
    assert done("my-appointments-booking") is False


def test_desktop_records_step_points_at_the_records_tab():
    from scripts.seed_tutorial_steps import STEPS
    step = next(s for s in STEPS if s["page"] == "my-health" and s["step_order"] == 3 and s["device"] == "desktop")
    assert step["target_selector"] == "[data-tutorial-id='my-health-records-nav']"


def test_change_password_has_two_eye_buttons():
    js = _read("js/api.js")
    assert '_eyeButton("cp-old")' in js and '_eyeButton("cp-new")' in js
    assert '_eyeButton("cp-new2")' not in js


def test_settings_shows_one_audience_only():
    page = _read("pages/settings.html")
    assert "Legal.mountPage(" in page and "key, aud)" in page
    assert '"/pages/settings.html" + (PORTAL ? "?for=patient" : "")' in _read("js/legal.js")