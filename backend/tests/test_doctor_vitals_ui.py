from pathlib import Path

FRONT = Path(__file__).resolve().parents[2] / "frontend"


def read(path):
    return (FRONT / path).read_text(encoding="utf-8")


def test_vitals_ui():
    assert "Not recorded</span>" not in read("pages/dashboard.html")
    page = read("pages/consultation.html")
    assert "recheck-vital-note" not in page
    assert "data-vital-key" not in page
    for name in ("pages/consultation.html", "pages/patient.html"):
        assert "doctor-vitals.js" in read(name)