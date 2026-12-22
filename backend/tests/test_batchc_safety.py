"""Batch C: radiology flag, short transcript, 402 messages, single Alembic head, clinic_name, coverage-status, logging."""
import logging
import os
from datetime import timedelta

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

import app.routers.consultations as cons
from app.config import settings
from app.models.consultation import Consultation
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.utils.ai_scribe_gate import get_ai_scribe_status
from plan_helpers import plan_kwargs, scribe_hospital

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


# ---------- radiology flag ----------
def test_radiology_routes_404_when_flag_off(client, db, make_hospital, make_user, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "RADIOLOGY_ENABLED", False)
    h = make_hospital("Scale H", **plan_kwargs(db))
    rad = make_user(h, "radiology")
    admin = make_user(h, "admin")
    assert client.get("/radiology/queue", headers=auth_headers(rad)).status_code == 404
    assert client.get("/admin/radiology-templates", headers=auth_headers(admin)).status_code == 404


def test_radiology_routes_still_401_for_anonymous_when_flag_off(client, monkeypatch):
    monkeypatch.setattr(settings, "RADIOLOGY_ENABLED", False)
    assert client.get("/radiology/queue").status_code == 401


def test_radiology_stays_refused_in_every_plan_even_when_flag_on(client, db, make_hospital, make_user, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "RADIOLOGY_ENABLED", True)
    h = make_hospital("Scale H", **plan_kwargs(db))
    rad = make_user(h, "radiology")
    for ftype, code in (("clinic", "plus"), ("nursing_home", "basic"), ("hospital", "consultation")):
        hh = make_hospital(f"{ftype}-{code}", **plan_kwargs(db, ftype, code))
        rr = make_user(hh, "radiology")
        r = client.get("/radiology/queue", headers=auth_headers(rr))
        assert r.status_code == 403 and "not included" in r.json()["detail"]


def test_ipd_imaging_order_and_catalogs_off(client, db, make_hospital, make_user, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "RADIOLOGY_ENABLED", False)
    h = make_hospital("Scale H", **plan_kwargs(db))
    doctor = make_user(h, "doctor")
    body = {"study_name": "USG abdomen", "study_type": "ultrasound", "price": 500, "is_reproductive_age_woman": True}
    r = client.post("/admissions/does-not-matter/radiology-orders", json=body, headers=auth_headers(doctor))
    assert r.status_code == 404 and "not enabled" in r.json()["detail"]
    assert client.get("/admissions/radiology-catalog", headers=auth_headers(doctor)).json() == []
    assert client.get("/patients/hospital-radiology-templates", headers=auth_headers(doctor)).json() == []


def test_doctor_payload_exposes_radiology_flag(client, db, make_hospital, make_user, auth_headers, monkeypatch):
    h = make_hospital("H", **plan_kwargs(db))
    doctor = make_user(h, "doctor")
    monkeypatch.setattr(settings, "RADIOLOGY_ENABLED", False)
    assert client.get("/auth/me", headers=auth_headers(doctor)).json()["radiology_enabled"] is False
    monkeypatch.setattr(settings, "RADIOLOGY_ENABLED", True)
    assert client.get("/auth/me", headers=auth_headers(doctor)).json()["radiology_enabled"] is True


def test_flag_defaults_to_off():
    assert type(settings).model_fields["RADIOLOGY_ENABLED"].default is False


# ---------- short transcript ----------
@pytest.mark.parametrize("text", ["", "   ", "ok", "fever two days"])
def test_structure_rejects_short_transcript_before_llm(client, db, make_hospital, make_user, make_patient, auth_headers, monkeypatch, text):
    h = scribe_hospital(db, make_hospital, "clinic", "dictation")
    doctor = make_user(h, "doctor")
    patient = make_patient(h)
    c = Consultation(patient_id=patient.id, doctor_id=doctor.id, raw_transcript=text or None)
    db.add(c); db.commit()

    async def _must_not_run(*a, **k):
        raise AssertionError("the LLM must not be called for a short transcript")
    monkeypatch.setattr(cons, "structure_transcript", _must_not_run)

    r = client.post(f"/consultations/structure/{c.id}", json={"transcript": text}, headers=auth_headers(doctor))
    assert r.status_code == 400
    assert "too short" in r.json()["detail"]


# ---------- scribe-blocked messages ----------
def test_scribe_blocked_reasons_always_have_a_message(db, make_hospital):
    basic = make_hospital("B", **plan_kwargs(db, "clinic", "basic"))      # plan has no scribe
    nothing = make_hospital("N")                                              # no plan at all
    for h in (basic, nothing):
        s = get_ai_scribe_status(db, h)
        assert s["allowed"] is False
        assert isinstance(s["message"], str) and len(s["message"]) > 10, s["reason"]
    ended = scribe_hospital(db, make_hospital, "clinic", "dictation", name="E")
    ended.plan_end_date = ended.plan_start_date - timedelta(days=1)
    db.commit()
    s = get_ai_scribe_status(db, ended)
    assert s["reason"] == "period_not_active" and s["message"]


def test_scribe_credits_finished_has_a_message(db, make_hospital):
    from app.models.credits import HospitalWallet
    h = scribe_hospital(db, make_hospital, "clinic", "dictation")
    db.query(HospitalWallet).filter_by(hospital_id=h.id).update({"pool_remaining_units": 0})
    db.commit()
    s = get_ai_scribe_status(db, h)
    assert s["reason"] == "credits_finished" and s["message"]


# ---------- alembic ----------
def test_alembic_has_a_single_head():
    cfg = Config(os.path.join(BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND, "migrations"))
    assert len(ScriptDirectory.from_config(cfg).get_heads()) == 1


# ---------- clinic_name ----------
def test_clinic_name_matches_the_migration():
    col = Doctor.__table__.c.clinic_name
    assert col.nullable is False


def test_doctor_without_clinic_name_is_stored_as_empty_string(db, make_hospital, make_user):
    d = make_user(make_hospital("H"), "doctor")
    db.refresh(d)
    assert d.clinic_name == ""


# ---------- doctor-coverage-status ----------
def test_coverage_status_is_blocked_across_hospitals(client, two_hospitals, auth_headers):
    reception_h1 = two_hospitals["users"]["h1"]["receptionist"]
    own_doctor = two_hospitals["users"]["h1"]["doctor"]
    other_doctor = two_hospitals["users"]["h2"]["doctor"]
    ok = client.get(f"/patients/doctor-coverage-status/{own_doctor.id}", headers=auth_headers(reception_h1))
    assert ok.status_code == 200 and ok.json() == {"covered": False}
    blocked = client.get(f"/patients/doctor-coverage-status/{other_doctor.id}", headers=auth_headers(reception_h1))
    assert blocked.status_code == 404
    missing = client.get("/patients/doctor-coverage-status/999999", headers=auth_headers(reception_h1))
    assert missing.status_code == 404


# ---------- logging instead of swallowing ----------
def test_failed_pdf_refresh_after_edit_is_logged(client, db, make_hospital, make_user, make_patient, auth_headers, monkeypatch, caplog):
    from app.models.checkin import Checkin
    from app.utils.auth import ist_today

    h = scribe_hospital(db, make_hospital, "clinic", "dictation")
    doctor = make_user(h, "doctor")
    patient = make_patient(h)
    db.add(Checkin(patient_id=patient.id, doctor_id=doctor.id, hospital_id=h.id, visit_date=ist_today(), token_number=1, issue_category="General", created_by=doctor.id))
    c = Consultation(patient_id=patient.id, doctor_id=doctor.id, token_number="TOK-1", verify_hash="h",
                     diagnosis="old diagnosis", medicines="[]", tests="[]", vitals="{}")
    db.add(c); db.commit()

    def _boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(cons, "generate_prescription_pdf", _boom)

    with caplog.at_level(logging.ERROR):
        r = client.patch(f"/consultations/update/{c.id}", json={"diagnosis": "new diagnosis"}, headers=auth_headers(doctor))
    assert r.status_code == 200  # the save still succeeds
    assert any("Prescription PDF was not refreshed" in rec.getMessage() and str(c.id) in rec.getMessage() for rec in caplog.records)