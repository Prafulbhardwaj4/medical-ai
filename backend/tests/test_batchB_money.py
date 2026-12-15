"""Batch B: refunds can never exceed what was paid, repeats are refused, blocked attempts are audited,
credit/debit notes are capped, and a negative invoice is never issued."""
from datetime import date

import pytest

from app.database import engine
from app.models.audit_log import AuditLog
from app.models.checkin import Checkin
from app.models.opd_charge import OpdCharge
from app.models.refund import Refund


@pytest.fixture()
def visit(db, two_hospitals, make_patient):
    """A visit in hospital 1 where the consultation fee of 300 is paid."""
    h1 = two_hospitals["h1"]
    u = two_hospitals["users"]["h1"]
    patient = make_patient(h1)
    checkin = Checkin(
        hospital_id=h1.id, patient_id=patient.id, token_number="B-0001", issue_category="fever",
        doctor_id=u["doctor"].id, visit_date=date.today(), consultation_fee=300.0, is_paid=True,
    )
    db.add(checkin)
    db.commit()
    db.refresh(checkin)
    return {"patient": patient, "checkin": checkin, "users": u, "h": two_hospitals}


def _refund(client, auth_headers, v, amount, **extra):
    body = {"patient_id": v["patient"].id, "source_type": "opd_charge", "amount": amount, "channel": "cash",
            "checkin_id": v["checkin"].id}
    body.update(extra)
    return client.post("/refunds", json=body, headers=auth_headers(v["users"]["receptionist"]))


def test_refund_cannot_exceed_amount_paid(client, auth_headers, visit):
    assert _refund(client, auth_headers, visit, 100).status_code == 200
    r = _refund(client, auth_headers, visit, 99999)
    assert r.status_code == 400 and "left to refund" in r.json()["detail"]
    assert _refund(client, auth_headers, visit, 150).status_code == 200   # 100 + 150 <= 300
    assert _refund(client, auth_headers, visit, 100).status_code == 400   # only 50 left
    assert _refund(client, auth_headers, visit, 50).status_code == 200    # exactly the rest


def test_identical_repeat_is_refused(client, auth_headers, visit):
    assert _refund(client, auth_headers, visit, 100).status_code == 200
    r = _refund(client, auth_headers, visit, 100)
    assert r.status_code == 409 and "identical" in r.json()["detail"]


def test_tiny_and_non_finite_amounts_refused(client, auth_headers, visit):
    assert _refund(client, auth_headers, visit, 0.001).status_code == 400
    assert _refund(client, auth_headers, visit, 0).status_code == 400
    assert _refund(client, auth_headers, visit, -5).status_code == 400


def test_the_minus_99899_invoice_cannot_happen(client, auth_headers, visit, db):
    rec = auth_headers(visit["users"]["receptionist"])
    _refund(client, auth_headers, visit, 100)
    _refund(client, auth_headers, visit, 99999)   # refused
    _refund(client, auth_headers, visit, 100)     # refused (repeat)
    inv = client.post(f"/billing/checkins/{visit['checkin'].id}/finalize-invoice", json={}, headers=rec)
    assert inv.status_code == 200
    assert inv.json()["grand_total"] == 200.0
    assert db.query(Refund).filter(Refund.patient_id == visit["patient"].id).count() == 1


def test_finalize_refuses_a_negative_bill_from_old_bad_data(client, auth_headers, visit, db):
    c = visit["checkin"]
    db.add(OpdCharge(checkin_id=c.id, patient_id=c.patient_id, hospital_id=c.hospital_id,
                     description="Refund adjustment", amount=-99999.0, quantity=1, status="paid"))
    db.commit()
    r = client.post(f"/billing/checkins/{c.id}/finalize-invoice", json={},
                    headers=auth_headers(visit["users"]["receptionist"]))
    assert r.status_code == 400 and "negative" in r.json()["detail"]


def test_blocked_attempts_are_audited_with_the_actor(client, auth_headers, visit, db):
    _refund(client, auth_headers, visit, 99999)
    row = db.query(AuditLog).filter(AuditLog.action == "refund_blocked_over_cap").one()
    assert row.actor_id == visit["users"]["receptionist"].id
    assert "99999.00" in row.details
    _refund(client, auth_headers, visit, 100)
    _refund(client, auth_headers, visit, 100)
    assert db.query(AuditLog).filter(AuditLog.action == "refund_blocked_duplicate").count() == 1
    assert db.query(AuditLog).filter(AuditLog.action == "refund_created").count() == 1


def test_refund_linked_to_a_paid_charge_is_capped_by_that_charge(client, auth_headers, visit, db):
    c = visit["checkin"]
    oc = OpdCharge(checkin_id=c.id, patient_id=c.patient_id, hospital_id=c.hospital_id,
                   description="Dressing", amount=200.0, quantity=1, status="paid")
    db.add(oc)
    db.commit()
    assert _refund(client, auth_headers, visit, 150, source_id=oc.id, checkin_id=None).status_code == 200
    assert _refund(client, auth_headers, visit, 60, source_id=oc.id, checkin_id=None).status_code == 400
    assert _refund(client, auth_headers, visit, 50, source_id=oc.id, checkin_id=None).status_code == 200
    # a charge that does not exist in this hospital
    assert _refund(client, auth_headers, visit, 10, source_id=999999, checkin_id=None).status_code == 404


def test_unlinked_refund_has_a_ceiling(client, auth_headers, visit, monkeypatch):
    body = {"patient_id": visit["patient"].id, "source_type": "other", "amount": 5001, "channel": "cash"}
    rec = auth_headers(visit["users"]["receptionist"])
    r = client.post("/refunds", json=body, headers=rec)
    assert r.status_code == 400 and "limited to" in r.json()["detail"]
    body["amount"] = 400
    assert client.post("/refunds", json=body, headers=rec).status_code == 200
    monkeypatch.setenv("UNLINKED_REFUND_MAX", "100")
    body["amount"] = 101
    assert client.post("/refunds", json=body, headers=rec).status_code == 400


def test_other_hospital_visit_still_404(client, auth_headers, visit):
    r = client.post("/refunds", json={"patient_id": visit["patient"].id, "source_type": "opd_charge", "amount": 10,
                                      "channel": "cash", "checkin_id": visit["checkin"].id},
                    headers=auth_headers(visit["h"]["users"]["h2"]["receptionist"]))
    assert r.status_code == 404


def _invoice(client, auth_headers, visit):
    r = client.post(f"/billing/checkins/{visit['checkin'].id}/finalize-invoice", json={},
                    headers=auth_headers(visit["users"]["receptionist"]))
    assert r.status_code == 200
    return r.json()["id"]


def test_credit_note_cap_duplicate_and_debit(client, auth_headers, visit, db):
    inv = _invoice(client, auth_headers, visit)
    rec = auth_headers(visit["users"]["receptionist"])
    url = f"/billing/invoices/{inv}/credit-debit-note"
    note = lambda t, a: client.post(url, json={"note_type": t, "amount": a, "reason": "test"}, headers=rec)
    assert note("credit", 100).status_code == 200
    assert note("credit", 100).status_code == 409                      # identical repeat
    r = note("credit", 250)
    assert r.status_code == 400 and "left to credit" in r.json()["detail"]   # only 200 left
    assert note("credit", 200).status_code == 200
    assert note("credit", 1).status_code == 400                        # fully credited
    assert note("debit", 50).status_code == 200                        # debit raises the ceiling
    assert note("credit", 50).status_code == 200
    actions = {a.action for a in db.query(AuditLog).all()}
    assert {"credit_note_blocked_over_cap", "credit_note_blocked_duplicate"} <= actions


def test_credit_note_other_hospital_404(client, auth_headers, visit):
    inv = _invoice(client, auth_headers, visit)
    r = client.post(f"/billing/invoices/{inv}/credit-debit-note",
                    json={"note_type": "credit", "amount": 10, "reason": "x"},
                    headers=auth_headers(visit["h"]["users"]["h2"]["receptionist"]))
    assert r.status_code == 404


def test_pharmacy_can_still_finalize_for_its_counter_billing(client, auth_headers, visit):
    r = client.post(f"/billing/checkins/{visit['checkin'].id}/finalize-invoice", json={},
                    headers=auth_headers(visit["users"]["pharmacy"]))
    assert r.status_code == 200


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="row locks need Postgres (SQLite ignores FOR UPDATE)")
def test_parallel_refunds_cannot_both_pass(client, auth_headers, visit):
    import threading
    from fastapi.testclient import TestClient
    from app.main import app
    headers = auth_headers(visit["users"]["receptionist"])
    codes = []

    def go(amount):
        r = TestClient(app).post("/refunds", json={
            "patient_id": visit["patient"].id, "source_type": "opd_charge", "amount": amount,
            "channel": "cash", "checkin_id": visit["checkin"].id}, headers=headers)
        codes.append(r.status_code)

    threads = [threading.Thread(target=go, args=(a,)) for a in (200, 201, 202, 203)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert codes.count(200) == 1, codes