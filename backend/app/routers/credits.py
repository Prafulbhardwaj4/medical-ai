"""Scribe credits: the hospital admin's wallet and top-up requests, and the super admin's top-up tools."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.credits import CreditLedger, TopupRequest
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.utils import credit_engine as ce
from app.utils.roles import require_roles, require_super_admin
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/credits", tags=["credits"])


class TopupRequestIn(BaseModel):
    size: str  # small | medium | large


class AddTopupIn(BaseModel):
    size: str | None = None        # when there is no request
    request_id: int | None = None  # when answering a request


def _own_hospital(db, doctor) -> Hospital:
    h = db.query(Hospital).filter(Hospital.id == doctor.hospital_id).first()
    if h is None:
        raise HTTPException(status_code=404, detail="Hospital not found")
    return h


def _packs(db, mode):
    return [{"size": p.size_key, "credits": p.credits, "price": p.price} for p in ce.topup_packs(db, mode)]


@router.get("/wallet")
def my_wallet(db: Session = Depends(get_db), current: Doctor = Depends(require_roles("admin"))):
    h = _own_hospital(db, current)
    s = ce.wallet_summary(db, h)
    if s.get("included"):
        s["packs"] = _packs(db, s["scribe_mode"])
    return s


@router.post("/topup-request")
def ask_for_topup(body: TopupRequestIn, db: Session = Depends(get_db),
                  current: Doctor = Depends(require_roles("admin"))):
    h = _own_hospital(db, current)
    try:
        req = ce.request_topup(db, h, current, body.size)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"id": req.id, "credits": req.credits, "price": req.price, "status": req.status}


@router.get("/hospitals/{hospital_id}")
def hospital_credits(hospital_id: int, db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    h = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if h is None:
        raise HTTPException(status_code=404, detail="Hospital not found")
    s = ce.wallet_summary(db, h)
    ledger = db.query(CreditLedger).filter(CreditLedger.hospital_id == h.id).order_by(CreditLedger.id.desc()).limit(50).all()
    pending = db.query(TopupRequest).filter(TopupRequest.hospital_id == h.id, TopupRequest.status == "pending").all()
    return {
        "summary": s,
        "packs": _packs(db, s["scribe_mode"]) if s.get("included") else [],
        "pending_requests": [{"id": r.id, "credits": r.credits, "price": r.price,
                              "requested_at": r.created_at.isoformat() if r.created_at else None} for r in pending],
        "ledger": [{"at": r.created_at.isoformat(), "kind": r.kind, "bucket": r.bucket,
                    "credits": r.units_delta / ce.U, "seconds": r.seconds, "reason": r.reason} for r in ledger],
    }


@router.post("/hospitals/{hospital_id}/topups")
def add_hospital_topup(hospital_id: int, body: AddTopupIn, db: Session = Depends(get_db),
                       current: Doctor = Depends(require_super_admin)):
    h = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if h is None:
        raise HTTPException(status_code=404, detail="Hospital not found")
    try:
        t = ce.add_topup(db, h, current, size_key=body.size, request_id=body.request_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"id": t.id, "credits": t.credits, "expires_at": t.expires_at.isoformat() if t.expires_at else None}


@router.post("/hospitals/{hospital_id}/topup-requests/{request_id}/reject")
def reject_topup_request(hospital_id: int, request_id: int, db: Session = Depends(get_db),
                         current: Doctor = Depends(require_super_admin)):
    r = db.query(TopupRequest).filter(TopupRequest.id == request_id, TopupRequest.hospital_id == hospital_id,
                                      TopupRequest.status == "pending").first()
    if r is None:
        raise HTTPException(status_code=404, detail="Request not found")
    r.status, r.processed_at, r.processed_by = "rejected", now_ist_naive(), current.id
    db.commit()
    return {"id": r.id, "status": r.status}