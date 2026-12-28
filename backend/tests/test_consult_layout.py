from pathlib import Path

PAGE = Path(__file__).resolve().parents[2] / "frontend" / "pages" / "consultation.html"


def test_layout_and_templates():
    html = PAGE.read_text(encoding="utf-8")
    assert html.count('id="allergy-list"') == 1
    assert html.index('id="allergy-list"') < html.index('id="panel-2"')
    assert 'id="modal-past-visits"' in html and "function addFieldTemplates()" in html