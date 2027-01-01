"""Patient portal: one list of a patient's documents (prescriptions, test reports, invoices), newest first.
Every row says how to Export it; the export routes already exist in portal_dashboard.py and build the PDF in memory."""
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.utils.note_fields import for_patient
from app.models.checkin import Checkin
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.invoice import Invoice
from app.models.patient import Patient
from app.models.pharmacy import PharmacyVisit
from app.models.portal import PatientAccount
from app.models.test_order import TestOrder
from app.routers.portal_dashboard import _confirmed_visits_query, _owned_patient_ids
from app.utils.portal_auth import get_current_patient_account
from app.utils.text_safety import SafeTextModel

router = APIRouter(prefix="/portal/records", tags=["portal-records"])
KINDS = ("prescription", "report", "invoice")
EXPORT = "/portal/dashboard"


def _json(text, default):
    try:
        v = json.loads(text) if text else default
        return v if v is not None else default
    except Exception:
        return default


def _feedback_info(db, checkin) -> dict:
    from app.models.feedback import VisitFeedback
    from app.routers.portal_dashboard import _feedback_allowed
    done = db.query(VisitFeedback).filter(VisitFeedback.checkin_id == checkin.id).first()
    return {"checkin_id": checkin.id, "rating": done.rating if done else None,
            "allowed": bool(not done and _feedback_allowed(db, checkin))}


def _result_rows(order) -> list:
    data, snap = _json(order.result_data, {}), _json(order.result_snapshot, {})
    meta = {r.get("name"): r for r in (snap.get("rows") or []) if isinstance(r, dict)} if isinstance(snap, dict) else {}
    if not isinstance(data, dict):
        return []
    if "value" in data:
        m = meta.get(order.test_name) or (next(iter(meta.values())) if meta else {})
        return [{"name": order.test_name, "value": data.get("value", ""), "unit": m.get("unit", ""), "range": m.get("range", "")}]
    return [{"name": k, "value": v, "unit": (meta.get(k) or {}).get("unit", ""), "range": (meta.get(k) or {}).get("range", "")}
            for k, v in data.items() if k != "notes" and v not in (None, "")]


@router.get("")
def list_records(
    patient_id: Optional[int] = None,
    kind: Optional[str] = None,
    limit: int = 300,
    account: PatientAccount = Depends(get_current_patient_account),
    db: Session = Depends(get_db),
):
    owned = _owned_patient_ids(account)
    if patient_id is not None:
        if patient_id not in owned:
            raise HTTPException(status_code=404, detail="Profile not found")
        ids = {patient_id}
    else:
        ids = owned
    if kind and kind not in KINDS:
        raise HTTPException(status_code=400, detail="Unknown record type")
    limit = max(1, min(limit, 500))
    patients = {p.id: p for p in db.query(Patient).filter(Patient.id.in_(owned)).all()} if owned else {}
    profiles = [{"id": p.id, "name": p.name} for p in patients.values()]
    if not ids:
        return {"profiles": profiles, "records": []}
    hospitals = {h.id: h.name for h in db.query(Hospital).filter(
        Hospital.id.in_({p.hospital_id for p in patients.values()})).all()}
    records = []

    def base(pid, day):
        p = patients.get(pid)
        return {"patient_id": pid, "patient_name": p.name if p else "", "hospital_name": hospitals.get(p.hospital_id, "") if p else "",
                "date": day.isoformat() if day else None}

    if kind in (None, "prescription"):
        rows = _confirmed_visits_query(db, ids).order_by(Checkin.visit_date.desc(), Checkin.id.desc()).limit(limit).all()
        docs = {d.id: d for d in db.query(Doctor).filter(Doctor.id.in_({k.doctor_id for _, k in rows if k.doctor_id})).all()} if rows else {}
        for c, k in rows:
            meds = _json(k.medicines, [])
            if not meds:
                continue
            d = docs.get(k.doctor_id)
            records.append({**base(c.patient_id, c.visit_date), "kind": "prescription", "key": f"rx{k.id}",
                            "title": "Prescription", "subtitle": f"Token {c.token_number}" + (f" · {d.title} {d.name}" if d else ""),
                            "details": {"diagnosis": k.diagnosis, "chief_complaint": k.chief_complaint, "medicines": for_patient(meds),
                                        "red_flags": k.red_flags, "referral": k.referral,
                                        "advice": k.advice, "followup": k.followup,
                                        "vitals": _json(c.vitals_data, {}) or _json(k.vitals, {}), "tests": _json(k.tests, [])},
                            "feedback": _feedback_info(db, c),
                            "export": f"{EXPORT}/prescriptions/{k.id}/pdf"})

    if kind in (None, "report"):
        orders = db.query(TestOrder).filter(TestOrder.patient_id.in_(ids), TestOrder.status == "verified_released") \
            .order_by(TestOrder.verified_at.desc()).limit(limit * 3).all()
        groups = {}
        for o in orders:
            if o.consultation_id:
                key, export = f"c{o.consultation_id}", f"{EXPORT}/consultations/{o.consultation_id}/tests/report"
            elif o.admission_id:
                batch = o.order_batch_id or f"__single_{o.id}"
                key, export = f"a{o.admission_id}:{batch}", f"{EXPORT}/admissions/{o.admission_id}/reports/{batch}/pdf"
            else:
                key, export = f"o{o.id}", None
            g = groups.setdefault(key, {"orders": [], "export": export})
            g["orders"].append(o)
        for key, g in groups.items():
            first = g["orders"][0]
            day = max((o.verified_at for o in g["orders"] if o.verified_at), default=None)
            n = len(g["orders"])
            records.append({**base(first.patient_id, day.date() if day else None), "kind": "report", "key": f"lab{key}",
                            "title": "Test report", "subtitle": f"{n} test{'s' if n != 1 else ''}",
                            "details": {"tests": [{"test_name": o.test_name, "results": _result_rows(o),
                                                   "notes": (_json(o.result_data, {}) or {}).get("notes", "") if isinstance(_json(o.result_data, {}), dict) else ""}
                                                  for o in g["orders"]]},
                            "export": g["export"]})

    if kind in (None, "invoice"):
        for inv in db.query(Invoice).filter(Invoice.patient_id.in_(ids)).order_by(Invoice.generated_at.desc()).limit(limit).all():
            items = _json(inv.items_json, [])
            visit = db.query(Checkin).filter(Checkin.id == inv.checkin_id).first() if inv.checkin_id else None
            billed = inv.generated_at.date() if inv.generated_at else None
            note = f" · Billed on {billed:%d %b %Y}" if visit and billed and billed != visit.visit_date else ""
            pharmacy = bool(items) and all(i.get("type") == "medicine" for i in items)
            sale = db.query(PharmacyVisit).filter(PharmacyVisit.invoice_id == inv.id).first()
            extra = {"source": "pharmacy", "feedback": {"invoice_id": inv.id, "rating": sale.rating,
                                                        "allowed": sale.rating is None}} if sale else {}
            records.append({**base(inv.patient_id, visit.visit_date if visit else billed), "kind": "invoice",
                            "key": f"inv{inv.id}", "title": "Pharmacy" if sale else ("Pharmacy Invoice" if pharmacy else "Invoice"),
                            "subtitle": f"Receipt {inv.receipt_number or inv.id}{note}",
                            "details": {"items": items, "grand_total": inv.grand_total},
                            "export": f"{EXPORT}/invoices/{inv.id}/pdf", **extra})

    records.sort(key=lambda r: (r["date"] or "", r["key"]), reverse=True)
    return {"profiles": profiles, "records": records[:limit]}

class LocationIn(SafeTextModel):
    state: str = Field(min_length=2, max_length=60)
    city: str = Field(min_length=2, max_length=60)


@router.get("/location")
def get_location(account: PatientAccount = Depends(get_current_patient_account)):
    return {"state": account.default_state, "city": account.default_city}


@router.patch("/location")
def set_location(body: LocationIn, account: PatientAccount = Depends(get_current_patient_account),
                 db: Session = Depends(get_db)):
    account.default_state, account.default_city = body.state.strip(), body.city.strip()
    db.commit()
    return {"state": account.default_state, "city": account.default_city}


class RatingIn(SafeTextModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=500)


@router.post("/pharmacy/{invoice_id}/feedback", status_code=201)
def rate_pharmacy_bill(invoice_id: int, body: RatingIn,
                       account: PatientAccount = Depends(get_current_patient_account),
                       db: Session = Depends(get_db)):
    sale = db.query(PharmacyVisit).filter(PharmacyVisit.invoice_id == invoice_id).first()
    if not sale or sale.patient_id not in _owned_patient_ids(account):
        raise HTTPException(status_code=404, detail="Bill not found")
    if sale.rating is not None:
        raise HTTPException(status_code=400, detail="already_rated")
    sale.rating, sale.rating_comment = body.rating, body.comment.strip() or None
    db.commit()
    return {"rating": sale.rating}