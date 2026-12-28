from pathlib import Path

FRONT = Path(__file__).resolve().parents[2] / "frontend"


def read(path):
    return (FRONT / path).read_text(encoding="utf-8")


def test_tour_waits_for_terms():
    js = read("js/tutorial.js")
    assert "while (!window.Legal)" in js and ".lg-acceptwrap" in js


def test_nurse_uses_shared_vitals_modal():
    page = read("pages/nurse.html")
    assert "doctor-vitals.js" in page and "openDoctorVitals(" in page
    assert "addVitalsExtra" in read("js/doctor-vitals.js")