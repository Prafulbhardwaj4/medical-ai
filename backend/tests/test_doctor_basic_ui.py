from pathlib import Path

FRONT = Path(__file__).resolve().parents[2] / "frontend"


def read(path):
    return (FRONT / path).read_text(encoding="utf-8")


def test_record_screen_gate():
    page = read("pages/consultation.html")
    assert "// already handled by applyNoScribeGating" not in page
    assert "if (!isManualEntryMode) await switchToManualEntryMode();" in page


def test_plan_hides_buttons():
    js = read("js/plan-ui.js")
    for selector in ("#btn-send-admit", "openSendToAdmissionModal", "openReportsModal", 'data-type="test_report"'):
        assert selector in js