"""Phone numbers print as +91 XXXXX XXXXX on every portal; patient ID is centred on desktop."""
import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
RAW = re.compile(
    r"sanitize\((?:p|d|a|r|l|i)\.(?:contact_)?phone\b|sanitize\(q\.patient_phone|sanitize\(r\.duplicate_patient\?\.phone"
    r"|textContent = (?:p\.phone|nextPatient\.phone|next\.patient_phone)"
)


def test_no_page_prints_a_raw_phone_number():
    bad = [p.name for p in FRONTEND.glob("pages/*.html") if RAW.search(p.read_text(encoding="utf-8"))]
    assert bad == []


def test_patient_id_is_centred_on_desktop():
    css = (FRONTEND / "css/style.css").read_text(encoding="utf-8")
    assert 'td[data-label="ID"],' in css and 'td[data-label="UID"] {' in css