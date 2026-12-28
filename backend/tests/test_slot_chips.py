from pathlib import Path

PAGES = Path(__file__).resolve().parents[2] / "frontend" / "pages"


def test_clashing_chips_are_hidden():
    reception = (PAGES / "receptionist.html").read_text(encoding="utf-8")
    doctor = (PAGES / "doctor-slots.html").read_text(encoding="utf-8")
    assert "!amOverlap(t, amCustomWindows[t] || 60)" in reception
    assert "function dropOverlaps()" in doctor and ": 120;" not in doctor