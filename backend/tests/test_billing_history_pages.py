"""Billing History is paged (20 per page), searches every invoice and stays inside the hospital."""
from datetime import timedelta
from pathlib import Path

from app.models.invoice import Invoice
from app.utils.timezone import now_ist_naive

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def _add(db, hospital, patient, n, newest):
    for i in range(n):
        db.add(Invoice(patient_id=patient.id, hospital_id=hospital.id, items_json="[]",
                       grand_total=100 + i, generated_at=newest - timedelta(minutes=i)))
    db.commit()


def test_billing_history_pages_search_and_scoping(client, db, make_hospital, make_user, make_patient,
                                                  auth_headers):
    h1, h2 = make_hospital("One"), make_hospital("Two")
    admin = make_user(h1, "admin")
    now = now_ist_naive()
    _add(db, h1, make_patient(h1, name="Asha"), 25, now)
    _add(db, h1, make_patient(h1, name="Old Ravi"), 1, now - timedelta(days=30))
    _add(db, h2, make_patient(h2, name="Asha Other"), 3, now)

    def get(query=""):
        res = client.get(f"/billing/invoices{query}", headers=auth_headers(admin))
        assert res.status_code == 200, res.text
        return res.json()

    first, second = get(), get("?page=2")
    assert (first["page"], first["pages"], first["total"], len(first["invoices"])) == (1, 2, 26, 20)
    assert len(second["invoices"]) == 6
    assert not {i["id"] for i in first["invoices"]} & {i["id"] for i in second["invoices"]}
    assert [i["patient_name"] for i in get("?search=ravi")["invoices"]] == ["Old Ravi"]
    assert get("?search=asha")["total"] == 25          # the other hospital's "Asha" is not counted
    assert get("?search=%25")["total"] == 0            # % is plain text, not a wildcard


def test_billing_history_ui_has_pager():
    page = (FRONTEND / "pages" / "analytics.html").read_text(encoding="utf-8")
    assert 'id="billing-history-pagination"' in page
    assert "renderBillingPagination(data)" in page