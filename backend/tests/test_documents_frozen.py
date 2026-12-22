"""Documents are frozen text: PDFs are built in memory, old documents never change when a doctor, hospital or price is edited."""
import json
import os

from app.models.consultation import Consultation
from app.models.document_snapshot import DocumentSnapshot
from app.models.patient import Patient
from app.services import documents
from app.services.pdf_service import generate_invoice_pdf, generate_prescription_pdf


def _patient(db, hospital):
    p = Patient(name="Asha Verma", phone="9000000001", age=30, gender="female", hospital_id=hospital.id,
                patient_uid=f"P{hospital.id}001", url_token=f"tok{hospital.id}abc123")
    db.add(p)
    db.commit()
    return p


def test_invoice_is_frozen_in_memory_and_duplicate_flag_is_live(db, make_hospital, make_user, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                      # any file written to disk would show up here
    h = make_hospital(name="Old Name Clinic", state="Haryana")
    doc = make_user(h, "doctor")
    p = _patient(db, h)
    items = [{"type": "consultation", "name": "Consultation", "qty": 1, "unit_price": 500, "line_total": 500}]
    first = generate_invoice_pdf(7, h, items, 500, p, doc, receipt_number="R-1", subtotal=500, gst_total=0, is_duplicate=False)
    assert first[:4] == b"%PDF"
    snap = db.query(DocumentSnapshot).filter_by(ref_key="inv:7").one()
    frozen = json.loads(snap.data)
    assert frozen["args"]["hospital"]["name"] == "Old Name Clinic"
    # the hospital is renamed and the price list changes: the old bill must not change
    h.name = "New Name Hospital"
    db.commit()
    items[0]["unit_price"] = items[0]["line_total"] = 900
    again = generate_invoice_pdf(7, h, items, 900, p, doc, receipt_number="R-1", subtotal=900, gst_total=0, is_duplicate=True)
    assert again[:4] == b"%PDF"
    snap = db.query(DocumentSnapshot).filter_by(ref_key="inv:7").one()
    assert snap.version == 1 and json.loads(snap.data)["args"]["hospital"]["name"] == "Old Name Clinic"
    assert os.listdir(tmp_path) == []                # nothing saved to disk


def test_prescription_frozen_then_refreshed_after_a_real_edit(db, make_hospital, make_user):
    h = make_hospital(name="City Clinic")
    doc = make_user(h, "doctor")
    p = _patient(db, h)
    c = Consultation(patient_id=p.id, doctor_id=doc.id, medicines=json.dumps([{"name": "Paracetamol", "dosage": "500mg"}]),
                     diagnosis="Fever", token_number="TKN-1", verify_hash="abc123")
    db.add(c)
    db.commit()
    pdf1 = generate_prescription_pdf(doc, p, c, "TKN-1", "abc123")
    assert pdf1[:4] == b"%PDF"
    doc.name = "Dr Renamed"
    db.commit()
    generate_prescription_pdf(doc, p, c, "TKN-1", "abc123")
    snap = db.query(DocumentSnapshot).filter_by(ref_key=f"rx:{c.id}").one()
    assert json.loads(snap.data)["args"]["doctor"]["name"] != "Dr Renamed"
    # the doctor edits the prescription: the call site marks it stale, the next build re-freezes it (version 2)
    documents.mark_stale(f"rx:{c.id}")
    generate_prescription_pdf(doc, p, c, "TKN-1", "abc123")
    db.expire_all()
    snap = db.query(DocumentSnapshot).filter_by(ref_key=f"rx:{c.id}").one()
    assert snap.version == 2 and json.loads(snap.data)["args"]["doctor"]["name"] == "Dr Renamed"


def test_no_pdf_is_saved_anywhere_in_the_code():
    """Guard: the PDF builders and export routes never touch disk."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "app"
    assert "makedirs" not in (root / "services" / "pdf_service.py").read_text(encoding="utf-8")
    for name in ("consultations", "patients", "billing", "admissions", "lab", "portal_dashboard", "radiology"):
        assert "FileResponse(" not in (root / "routers" / f"{name}.py").read_text(encoding="utf-8"), name