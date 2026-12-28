from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_tabs_and_ratings():
    page = (ROOT / "frontend/pages/my-records.html").read_text(encoding="utf-8")
    assert 'class="rec-tabs"' in page and "function setKind(" in page
    api = (ROOT / "backend/app/routers/superadmin_hospitals.py").read_text(encoding="utf-8")
    assert 'r["rating_count"]' in api