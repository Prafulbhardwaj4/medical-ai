from pathlib import Path

PAGE = Path(__file__).resolve().parents[2] / "frontend" / "pages" / "consultation.html"


def test_refresh_keeps_consultation():
    html = PAGE.read_text(encoding="utf-8")
    for part in ("function saveSnapshot()", "restoreSnapshot();", "clearSnapshot();", "'pagehide', saveSnapshot"):
        assert part in html
    assert "localStorage.setItem(snapshotKey" not in html