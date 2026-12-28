"""The doctor's room: live until the consultation is done, then fixed on that visit and on its prescription."""
import io
import json

import pdfplumber

from app.models.attendance import AttendanceRecord
from app.models.checkin import Checkin
from app.models.consultation import Consultation
from app.models.room import Room
from app.routers.patients import get_checkin_room
from app.services import documents
from app.services.pdf_service import generate_prescription_pdf
from app.utils.timezone import ist_today, now_ist_naive
from plan_helpers import plan_kwargs


def _text(pdf_bytes):
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages)


def _setup(db, make_hospital, make_user, make_patient):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "basic"))   # no IPD: rooms are still there
    doc = make_user(h, "doctor")
    a = Room(hospital_id=h.id, room_number="101", name="Cabin A", room_type="Doctor")
    b = Room(hospital_id=h.id, room_number="202", name="Cabin B", room_type="Doctor")
    db.add_all([a, b])
    db.commit()
    att = AttendanceRecord(doctor_id=doc.id, hospital_id=h.id, date=ist_today(), status="present", marked_by=doc.id, room_id=a.id)
    db.add(att)
    p = make_patient(h)
    ci = Checkin(hospital_id=h.id, patient_id=p.id, doctor_id=doc.id, token_number="T-1", issue_category="fever",
                 visit_date=ist_today(), doctor_room="Cabin A (101)")
    db.add(ci)
    db.commit()
    return h, doc, p, ci, att, a, b


def test_room_follows_the_doctor_until_the_consultation_is_done(db, make_hospital, make_user, make_patient):
    h, doc, p, ci, att, a, b = _setup(db, make_hospital, make_user, make_patient)
    assert get_checkin_room(db, ci, h.id) == "Cabin A (101)"
    att.room_id = b.id                                   # the doctor moves before seeing the patient
    db.commit()
    assert get_checkin_room(db, ci, h.id) == "Cabin B (202)"
    ci.consult_finished_at = now_ist_naive()             # consultation done: the room is fixed (as it was set on finish)
    ci.doctor_room = "Cabin B (202)"
    db.commit()
    att.room_id = a.id                                   # moves again later
    db.commit()
    assert get_checkin_room(db, ci, h.id) == "Cabin B (202)"


def test_prescription_keeps_the_room_it_was_issued_in(db, make_hospital, make_user, make_patient):
    h, doc, p, ci, att, a, b = _setup(db, make_hospital, make_user, make_patient)
    c = Consultation(patient_id=p.id, doctor_id=doc.id, medicines=json.dumps([{"name": "Paracetamol", "dosage": "500mg"}]),
                     diagnosis="Fever", token_number="TKN-9", verify_hash="h9")
    db.add(c)
    ci.consult_finished_at = now_ist_naive()
    ci.doctor_room = "Cabin A (101)"
    db.commit()
    first = generate_prescription_pdf(doc, p, c, "TKN-9", "h9")
    assert "Room: Cabin A (101)" in _text(first)
    att.room_id = b.id                                   # next week the doctor sits somewhere else
    db.commit()
    again = generate_prescription_pdf(doc, p, c, "TKN-9", "h9")
    assert "Room: Cabin A (101)" in _text(again) and "Cabin B" not in _text(again)
    documents.mark_stale(f"rx:{c.id}")                   # even a re-freeze after an edit keeps the visit's room
    edited = generate_prescription_pdf(doc, p, c, "TKN-9", "h9")
    assert "Room: Cabin A (101)" in _text(edited)


def test_rooms_api_works_in_a_clinic_plan(client, db, make_hospital, make_user, auth_headers):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "basic"))
    admin = make_user(h, "admin")
    r = client.post("/admin/rooms?name=Cabin%20A&room_number=101&room_type=Doctor", headers=auth_headers(admin))
    assert r.status_code in (200, 201), r.text
    assert client.get("/admin/rooms", headers=auth_headers(admin)).status_code == 200