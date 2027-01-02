"""Super admin: the Pharmacies tab and the (unpublished) pharmacy plan tiers."""
from datetime import timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.hospital import Hospital
from app.models.pharmacy import PharmacyPlan, PharmacyProfile, PharmacyTierHistory
from app.services import pharmacy_lifecycle, pharmacy_public, pharmacy_tiers
from app.utils.audit import log_action
from app.utils.pharmacy_rules import clean_username
from app.utils.roles import require_super_admin
from app.utils.text_safety import SafeTextModel
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/admin/sa/pharmacies", tags=["superadmin-pharmacies"],
                   dependencies=[Depends(require_super_admin)])


class ActionIn(BaseModel):
    action: Literal["extend", "activate", "deactivate", "reactivate", "banner_off", "banner_on"]
    days: Optional[int] = Field(None, ge=1, le=365)
    plan_id: Optional[int] = None


class EditIn(SafeTextModel):
    notes: Optional[str] = Field(None, max_length=1000)
    username: Optional[str] = Field(None, max_length=30)
    grace_days: Optional[int] = Field(None, ge=0, le=365)


class PlanIn(SafeTextModel):
    code: str = Field(..., pattern="^[a-z0-9-]{2,30}$")
    name: str = Field(..., min_length=2, max_length=80)
    price_yearly: Optional[float] = Field(None, ge=0)
    sort_order: int = 0
    is_active: bool = True


def _status(p, now):
    if p.status == "inactive":
        return "inactive"
    grace = pharmacy_public._grace_state(p, now)
    return "inactive" if grace is None else "grace" if grace else p.status


def _row(db, p, h, now):
    state = pharmacy_lifecycle.state(db, p, now)
    tier, end = pharmacy_tiers.get_tier(db, p.tier_code), pharmacy_tiers.ends_at(p)
    price = tier.price_per_period if tier else None
    return {"tier_code": p.tier_code, "tier_name": tier.name if tier else p.tier_code,
            "tier_name_hi": tier.name_hi if tier else p.tier_code,
            "billing_type": tier.billing_type if tier else None,
            "price": float(price) if price is not None else None,
            "paid_until": p.paid_until.isoformat() if p.paid_until else None,
            "documents_due_at": p.documents_due_at.isoformat() if p.documents_due_at else None,
            "off": p.status == "inactive", "notice": state["notice"],
            "id": h.id, "name": h.name, "username": p.username, "city": h.city, "state": h.state,
            "owner_name": p.owner_name, "mobile": p.mobile, "email": p.email, "licence_no": p.licence_no,
            "status": _status(p, now), "days_left": max((end - now).days, 0) if end else state["days_left"], "missing_documents": state["missing"],
            "trial_end": p.trial_end.isoformat() if p.trial_end else None, "plan_id": p.plan_id,
            "notes": h.internal_notes or "", "banner_off": p.trial_banner_off, "grace_days": p.grace_days}


def _get(db, hospital_id):
    found = db.query(PharmacyProfile, Hospital).join(Hospital, Hospital.id == PharmacyProfile.hospital_id) \
        .filter(Hospital.id == hospital_id).first()
    if not found:
        raise HTTPException(status_code=404, detail="Not found")
    return found


def _plan(p):
    return {k: getattr(p, k) for k in ("id", "code", "name", "price_yearly", "sort_order", "is_active")}


@router.get("/plans")
def plans(db: Session = Depends(get_db)):
    return [_plan(p) for p in db.query(PharmacyPlan).order_by(PharmacyPlan.sort_order, PharmacyPlan.id)]


@router.post("/plans")
def save_plan(body: PlanIn, db: Session = Depends(get_db), current=Depends(require_super_admin)):
    plan = db.query(PharmacyPlan).filter(PharmacyPlan.code == body.code).first() or PharmacyPlan(code=body.code)
    for key, value in body.model_dump(exclude={"code"}).items():
        setattr(plan, key, value)
    db.add(plan)
    db.commit()
    log_action(db, current, action="pharmacy_plan_saved", target_type="pharmacy_plan", target_id=plan.id,
               target_label=plan.name)
    return _plan(plan)


@router.get("")
def listing(q: str = Query("", max_length=60), status: str = Query("", max_length=10),
            tier: str = Query("", max_length=30), db: Session = Depends(get_db)):
    now = now_ist_naive()
    rows = [_row(db, p, h, now) for p, h in db.query(PharmacyProfile, Hospital)
            .join(Hospital, Hospital.id == PharmacyProfile.hospital_id).order_by(PharmacyProfile.id.desc()).limit(500)]
    term = q.strip().lower()
    if term:
        rows = [r for r in rows if term in " ".join(
            str(r[k] or "") for k in ("name", "username", "city", "mobile", "licence_no")).lower()]
    if tier:
        rows = [r for r in rows if r["tier_code"] == tier]
    counts = {s: sum(r["status"] == s for r in rows) for s in ("trial", "active", "grace", "inactive")}
    return {"items": [r for r in rows if not status or r["status"] == status], "counts": counts}


@router.post("/{hospital_id}/action")
def action(hospital_id: int, body: ActionIn, db: Session = Depends(get_db), current=Depends(require_super_admin)):
    p, h = _get(db, hospital_id)
    now = now_ist_naive()
    if body.action == "extend":
        if not body.days or (p.status == "active" and not p.paid_until):
            raise HTTPException(status_code=400, detail="cannot_extend")
        if p.paid_until:  # extra days on a paid tier, with no payment
            p.paid_until = max(p.paid_until, now) + timedelta(days=body.days)
            p.status = "active"
        else:
            p.trial_end = max(p.trial_end or now, now) + timedelta(days=body.days)
            p.status, p.trial_banner_off = "trial", False
        db.add(PharmacyTierHistory(
            hospital_id=h.id, from_tier=p.tier_code, tier_code=p.tier_code, action="extend",
            ends_at=pharmacy_tiers.ends_at(p), note=f"{body.days} days", changed_by=current.id))
    elif body.action == "activate":
        if body.plan_id and not db.get(PharmacyPlan, body.plan_id):
            raise HTTPException(status_code=400, detail="plan_unknown")
        p.status, p.plan_id = "active", body.plan_id
    elif body.action == "deactivate":
        if p.status != "inactive":  # remembered, so reactivate can put it back
            db.add(PharmacyTierHistory(
                hospital_id=h.id, from_tier=p.tier_code, tier_code=p.tier_code, action="deactivate",
                ends_at=pharmacy_tiers.ends_at(p), note=p.status, changed_by=current.id))
        p.status = "inactive"
        h.is_active, h.deactivation_reason, h.deactivated_at = False, "manual", now
    elif body.action == "reactivate":
        if p.status != "inactive":
            raise HTTPException(status_code=400, detail="not_inactive")
        last = db.query(PharmacyTierHistory).filter(PharmacyTierHistory.hospital_id == h.id) \
            .order_by(PharmacyTierHistory.id.desc()).first()
        was_active = bool(last and last.action == "deactivate" and last.note == "active")  # not if the tier changed since
        p.status = "active" if p.paid_until or was_active else "trial"  # an ended period stays ended
    else:
        p.trial_banner_off = body.action == "banner_off"
    if body.action in ("extend", "activate", "reactivate"):
        h.is_active, h.deactivation_reason, h.deactivated_at = True, None, None
    db.commit()
    log_action(db, current, action=f"pharmacy_{body.action}", target_type="pharmacy", target_id=h.id,
               target_label=h.name, details=f"days={body.days}; plan={body.plan_id}", hospital_id=h.id)
    return _row(db, p, h, now)


@router.patch("/{hospital_id}")
def edit(hospital_id: int, body: EditIn, db: Session = Depends(get_db), current=Depends(require_super_admin)):
    p, h = _get(db, hospital_id)
    if body.notes is not None:
        h.internal_notes = body.notes.strip() or None
    if body.grace_days is not None:
        p.grace_days = body.grace_days
    if body.username is not None:
        try:
            name = clean_username(body.username)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if db.query(PharmacyProfile.id).filter(PharmacyProfile.username == name, PharmacyProfile.id != p.id).first():
            raise HTTPException(status_code=409, detail="username_taken")
        p.username = name
    db.commit()
    log_action(db, current, action="pharmacy_edited", target_type="pharmacy", target_id=h.id,
               target_label=h.name, details=f"username={p.username}", hospital_id=h.id)
    return _row(db, p, h, now_ist_naive())