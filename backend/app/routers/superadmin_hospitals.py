# Super admin: Hospitals home, the hospital page, plan lifecycle actions and platform analytics.
# Business rules live in services/hospital_admin.py. Staff accounts are created with the existing
# POST /admin/create-admin-jwt (Add Admin) and POST /admin/doctors (Add Staff); credits with /credits/*;
# bills with /admin/sa/billing/*. Read endpoints return counts and money only, never patient data.
from collections import defaultdict
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.checkin import Checkin
from app.models.company import SubscriptionDocument
from app.models.consultation import Consultation
from app.models.credits import CreditLedger, CreditTopup, HospitalWallet, TopupRequest
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.plan import FacilityLimit, Plan
from app.models.subscription_payment import SubscriptionPayment
from app.services import hospital_admin as ha
from app.utils import credit_engine as ce
from app.utils.hospital_status import NOTICE_DAYS, days_to_plan_end, plan_phase
from app.utils.plan_gate import plan_usage
from app.utils.rate_limit import limiter
from app.utils.roles import require_super_admin
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/admin/sa/hospitals", tags=["superadmin-hospitals"])
U = ce.U


# ---------------- request bodies ----------------
class CreateIn(BaseModel):
    is_trial: bool = False
    trial_credits: Optional[int] = Field(None, ge=1, le=1000)
    name: str = Field(..., max_length=150)
    facility_type: str
    state: str = Field(..., max_length=80)
    city: str = Field(..., max_length=80)
    address: Optional[str] = Field(None, max_length=300)
    plan_code: Optional[str] = None
    doctors: Optional[int] = None
    plan_start_date: Optional[str] = None
    amount: Optional[float] = Field(None, ge=0)
    payment_mode: Optional[str] = None
    payment_reference: Optional[str] = Field(None, max_length=100)
    paid_on: Optional[str] = None
    lead_id: Optional[int] = None


class InfoIn(BaseModel):
    name: Optional[str] = Field(None, max_length=150)
    address: Optional[str] = Field(None, max_length=300)
    city: Optional[str] = Field(None, max_length=80)
    state: Optional[str] = Field(None, max_length=80)
    gstin: Optional[str] = Field(None, max_length=15)


class ChangePlanIn(BaseModel):
    facility_type: Optional[str] = None
    plan_code: Optional[str] = None
    doctors: Optional[int] = None


class RenewIn(BaseModel):
    facility_type: Optional[str] = None
    plan_code: Optional[str] = None
    doctors: Optional[int] = None
    start_date: Optional[str] = None
    year_number: Optional[int] = None
    amount: Optional[float] = Field(None, ge=0)
    payment_mode: Optional[str] = None
    payment_reference: Optional[str] = Field(None, max_length=100)
    paid_on: Optional[str] = None
    note: Optional[str] = Field(None, max_length=300)


class ExtendIn(BaseModel):
    days: Optional[int] = None
    to_date: Optional[str] = None
    reason: str = Field(..., min_length=3, max_length=300)


# ---------------- row building (bulk, no per-hospital queries) ----------------
def _iso(d):
    return d.isoformat() if d else None


def _status(h: Hospital) -> str:
    if not h.is_active:
        return "deactivated"
    if h.is_trial:
        return "trial"
    return {"not_started": "not_started", "grace": "grace"}.get(plan_phase(h), "active")


def _context(db: Session, hospitals: list) -> dict:
    now = now_ist_naive()
    ids = [h.id for h in hospitals]
    if not ids:
        return {"plans": {}, "wallets": {}, "topups": {}, "pending": {}, "doctors": {}}
    plans = {p.id: p for p in db.query(Plan).all()}
    wallets = {w.hospital_id: w for w in db.query(HospitalWallet).filter(HospitalWallet.hospital_id.in_(ids)).all()}
    topups = defaultdict(lambda: [0, 0])      # hospital -> [units_left, credits_bought] among live top-ups
    for t in db.query(CreditTopup).filter(CreditTopup.hospital_id.in_(ids)).all():
        if t.expires_at is None or t.expires_at > now:
            topups[t.hospital_id][0] += t.units_remaining or 0
            topups[t.hospital_id][1] += t.credits or 0
    pending = {r.hospital_id: r for r in db.query(TopupRequest).filter(TopupRequest.hospital_id.in_(ids), TopupRequest.status == "pending").all()}
    doctors = dict(db.query(Doctor.hospital_id, func.count(Doctor.id)).filter(
        Doctor.hospital_id.in_(ids), Doctor.is_active == True, Doctor.role.in_(["admin", "doctor"])).group_by(Doctor.hospital_id).all())  # noqa: E712
    return {"plans": plans, "wallets": wallets, "topups": topups, "pending": pending, "doctors": doctors}


def _row(h: Hospital, ctx: dict) -> dict:
    plan = ctx["plans"].get(h.plan_id)
    mode = plan.scribe_mode if plan else "none"
    credits_left = low = None
    if mode != "none":
        w = ctx["wallets"].get(h.id)
        t_left, t_bought = ctx["topups"].get(h.id, (0, 0))
        left = ((w.pool_remaining_units or 0) if w else 0) + t_left
        base = ((w.pool_total_units or 0) if w else 0) + t_bought * U
        credits_left = ce.display_credits(left, plan.display_step_units)
        low = bool(base > 0 and left <= base * ce.LOW_BALANCE_FRACTION)
    days = days_to_plan_end(h)
    end = h.trial_ends_at if h.is_trial else h.plan_end_date
    pend = ctx["pending"].get(h.id)
    return {
        "id": h.id, "code": h.hospital_code, "name": h.name, "city": h.city, "state": h.state,
        "facility_type": h.facility_type, "plan_code": plan.code if plan else None, "plan_name": plan.name if plan else None,
        "scribe_mode": mode, "status": _status(h), "is_active": bool(h.is_active), "is_trial": bool(h.is_trial),
        "deactivation_reason": h.deactivation_reason,
        "doctors_active": ctx["doctors"].get(h.id, 0), "doctors_allowed": h.doctors_allowed,
        "credits_left": credits_left, "low_credits": low, "renewal_date": _iso(end), "days_left": days,
        "ending_soon": bool(not h.is_trial and h.is_active and days is not None and 0 <= days <= NOTICE_DAYS),
        "pending_topup": ({"id": pend.id, "credits": pend.credits, "price": pend.price} if pend else None),
        "created_at": _iso(h.created_at),
    }


# ---------------- catalog, list, warnings ----------------
@router.get("/catalog")
def catalog(db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    return ha.plan_catalog(db)


@router.get("")
@limiter.limit("120/minute")
def list_hospitals(request: Request, q: str = Query("", max_length=60), facility_type: str = "", status: str = "", plan: str = "",
                   db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    query = db.query(Hospital)
    if facility_type:
        query = query.filter(Hospital.facility_type == facility_type)
    hospitals = query.order_by(Hospital.created_at.desc(), Hospital.id.desc()).limit(1000).all()
    ctx = _context(db, hospitals)
    rows = [_row(h, ctx) for h in hospitals]
    needle = q.strip().lower()
    if needle:
        rows = [r for r in rows if needle in " ".join(str(r[k] or "") for k in ("name", "code", "city", "state")).lower()]
    if status:
        rows = [r for r in rows if r["status"] == status]
    if plan:
        rows = [r for r in rows if r["plan_code"] == plan]
    from sqlalchemy import func
    from app.models.feedback import VisitFeedback
    ratings = {hid: (float(avg), n) for hid, avg, n in db.query(
        VisitFeedback.hospital_id, func.avg(VisitFeedback.rating), func.count(VisitFeedback.id)
    ).group_by(VisitFeedback.hospital_id)}
    for r in rows:
        avg, n = ratings.get(r["id"], (None, 0))
        r["rating"] = round(avg, 1) if avg is not None else None
        r["rating_count"] = n
    counts = defaultdict(int)
    for h in hospitals:
        counts[_status(h)] += 1
    return {"items": rows, "total": len(rows), "counts": dict(counts)}


@router.get("/warnings")
def warnings(db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    """Hospitals that need the super admin: low credits, plan ending within 15 days, a top-up request waiting."""
    hospitals = db.query(Hospital).filter(Hospital.is_active == True).all()  # noqa: E712
    ctx = _context(db, hospitals)
    out = []
    for h in hospitals:
        r = _row(h, ctx)
        issues = []
        if r["pending_topup"]:
            issues.append({"kind": "topup_request", "severity": "info",
                           "text": f"Top-up requested: {r['pending_topup']['credits']:,} credits (Rs {r['pending_topup']['price']:,})"})
        if r["low_credits"]:
            issues.append({"kind": "low_credits", "severity": "warning", "text": f"Credits low: {r['credits_left']:g} left"})
        if r["ending_soon"]:
            issues.append({"kind": "plan_ending", "severity": "warning", "text": f"Plan ends in {r['days_left']} day(s)"})
        if h.is_trial and r["days_left"] is not None and r["days_left"] <= 2:
            issues.append({"kind": "trial_ending", "severity": "info", "text": f"Trial ends in {max(r['days_left'], 0)} day(s)"})
        if r["status"] == "grace":
            issues.append({"kind": "grace", "severity": "critical", "text": "Plan ended: in grace days, will be deactivated"})
        if issues:
            out.append({"id": h.id, "name": h.name, "code": h.hospital_code, "facility_type": h.facility_type,
                        "issues": issues, "worst": min(issues, key=lambda i: {"critical": 0, "warning": 1, "info": 2}[i["severity"]])["severity"]})
    out.sort(key=lambda x: ({"critical": 0, "warning": 1, "info": 2}[x["worst"]], x["name"].lower()))
    return {"items": out, "total": len(out)}


# ---------------- platform analytics and revenue (More) ----------------
def _month_keys(n):
    now = now_ist_naive()
    y, m, keys = now.year, now.month, []
    for _ in range(n):
        keys.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return keys[::-1]


@router.get("/analytics")
def platform_analytics(db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    months12, months6 = _month_keys(12), _month_keys(6)
    revenue = {k: 0.0 for k in months12}
    bills = 0
    for amount, paid_on, created in db.query(SubscriptionPayment.amount, SubscriptionPayment.paid_on, SubscriptionPayment.created_at).all():
        d = paid_on or created
        if d and f"{d.year:04d}-{d.month:02d}" in revenue:
            revenue[f"{d.year:04d}-{d.month:02d}"] += float(amount or 0)
        bills += 1
    joined = {k: 0 for k in months12}
    by_type, by_plan, by_status = defaultdict(int), defaultdict(int), defaultdict(int)
    plans = {p.id: p.name for p in db.query(Plan).all()}
    hospitals = db.query(Hospital).all()
    for h in hospitals:
        k = f"{h.created_at.year:04d}-{h.created_at.month:02d}" if h.created_at else None
        if k in joined:
            joined[k] += 1
        by_status[_status(h)] += 1
        if h.is_active:
            by_type[h.facility_type] += 1
            by_plan[plans.get(h.plan_id, "No plan")] += 1
    used = {k: 0.0 for k in months6}
    for created, delta in db.query(CreditLedger.created_at, CreditLedger.units_delta).filter(CreditLedger.kind == "deduction").all():
        k = f"{created.year:04d}-{created.month:02d}"
        if k in used:
            used[k] += abs(delta) / U
    now = now_ist_naive()
    arr = 0.0
    for h in hospitals:
        if h.is_active and not h.is_trial and h.plan_end_date and h.plan_end_date > now:
            last = db.query(SubscriptionPayment.amount).filter(SubscriptionPayment.hospital_id == h.id).order_by(SubscriptionPayment.id.desc()).first()
            arr += float(last[0]) if last else 0.0
    return {
        "revenue_by_month": [{"month": k, "amount": round(v, 2)} for k, v in revenue.items()],
        "new_hospitals_by_month": [{"month": k, "count": v} for k, v in joined.items()],
        "credits_used_by_month": [{"month": k, "credits": round(v, 1)} for k, v in used.items()],
        "hospitals_by_type": dict(by_type), "hospitals_by_plan": dict(by_plan), "hospitals_by_status": dict(by_status),
        "totals": {"hospitals": len(hospitals), "collected": round(sum(revenue.values()), 2), "bills": bills, "yearly_run_rate": round(arr, 2)},
    }


# ---------------- create ----------------
@router.post("", status_code=201)
@limiter.limit("20/minute")
def create_hospital(request: Request, body: CreateIn, db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    h, payment, doc = ha.create_hospital(db, current, body.model_dump())
    return {"id": h.id, "code": h.hospital_code, "name": h.name, "is_trial": h.is_trial,
            "document": ({"id": doc.id, "number": doc.number, "kind": doc.doc_kind} if doc else None)}


# ---------------- one hospital ----------------
def _hospital(db: Session, hospital_id: int) -> Hospital:
    h = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if h is None:
        raise HTTPException(status_code=404, detail="Hospital not found")
    return h


def _usage_charts(db: Session, h: Hospital) -> dict:
    now = now_ist_naive()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    names = {d.id: f"{d.title} {d.name}".strip() for d in db.query(Doctor).filter(Doctor.hospital_id == h.id).all()}
    per_day, per_doc, month_total = defaultdict(float), defaultdict(float), 0.0
    for created, delta, doc_id in db.query(CreditLedger.created_at, CreditLedger.units_delta, CreditLedger.doctor_id).filter(
            CreditLedger.hospital_id == h.id, CreditLedger.kind == "deduction", CreditLedger.created_at >= month_start).all():
        c = abs(delta) / U
        per_day[created.day] += c
        per_doc[names.get(doc_id, "Unknown")] += c
        month_total += c
    since = now - timedelta(days=29)
    consult_day, visit_day = defaultdict(int), defaultdict(int)
    for (created,) in db.query(Consultation.created_at).join(Doctor, Doctor.id == Consultation.doctor_id).filter(
            Doctor.hospital_id == h.id, Consultation.created_at >= since).all():
        consult_day[created.date().isoformat()] += 1
    for (created,) in db.query(Checkin.created_at).filter(Checkin.hospital_id == h.id, Checkin.created_at >= since).all():
        visit_day[created.date().isoformat()] += 1
    days = [(since + timedelta(days=i)).date().isoformat() for i in range(30)]
    staff = defaultdict(int)
    for role, n in db.query(Doctor.role, func.count(Doctor.id)).filter(Doctor.hospital_id == h.id, Doctor.is_active == True).group_by(Doctor.role).all():  # noqa: E712
        staff[role.value] = n
    return {
        "credits_used_this_month": round(month_total, 1),
        "credits_by_day": [{"day": d, "credits": round(per_day.get(d, 0), 1)} for d in range(1, now.day + 1)],
        "credits_by_doctor": sorted([{"name": k, "credits": round(v, 1)} for k, v in per_doc.items()], key=lambda x: -x["credits"])[:8],
        "consultations_by_day": [{"day": d, "count": consult_day.get(d, 0)} for d in days],
        "visits_by_day": [{"day": d, "count": visit_day.get(d, 0)} for d in days],
        "staff_by_role": dict(staff),
    }


@router.get("/{hospital_id}")
@limiter.limit("120/minute")
def hospital_page(request: Request, hospital_id: int, db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    h = _hospital(db, hospital_id)
    ctx = _context(db, [h])
    row = _row(h, ctx)
    usage = plan_usage(db, h)
    credits = ce.wallet_summary(db, h)
    pending = db.query(TopupRequest).filter(TopupRequest.hospital_id == h.id, TopupRequest.status == "pending").order_by(TopupRequest.id.desc()).first()
    ledger = db.query(CreditLedger).filter(CreditLedger.hospital_id == h.id).order_by(CreditLedger.id.desc()).limit(30).all()
    docs = db.query(SubscriptionDocument).filter(SubscriptionDocument.hospital_id == h.id).order_by(SubscriptionDocument.issued_on.desc(), SubscriptionDocument.id.desc()).all()
    admins = db.query(Doctor).filter(Doctor.hospital_id == h.id, Doctor.role == "admin").order_by(Doctor.is_active.desc(), Doctor.id).all()
    return {
        "summary": row,
        "info": {"id": h.id, "code": h.hospital_code, "name": h.name, "address": h.address, "city": h.city, "state": h.state,
                 "gstin": h.gstin, "facility_type": h.facility_type, "is_active": bool(h.is_active), "is_trial": bool(h.is_trial),
                 "plan_start_date": _iso(h.plan_start_date), "plan_end_date": _iso(h.plan_end_date),
                 "trial_started_at": _iso(h.trial_started_at), "trial_ends_at": _iso(h.trial_ends_at),
                 "plan_year_number": h.plan_year_number, "deactivation_reason": h.deactivation_reason,
                 "doctors_allowed": h.doctors_allowed, "created_at": _iso(h.created_at), "internal_notes": h.internal_notes or ""},
        "plan": usage,
        "credits": credits,
        "topup_request": ({"id": pending.id, "credits": pending.credits, "price": pending.price, "requested_at": _iso(pending.created_at)} if pending else None),
        "ledger": [{"at": _iso(r.created_at), "kind": r.kind, "bucket": r.bucket, "credits": r.units_delta / U, "seconds": r.seconds, "reason": r.reason} for r in ledger],
        "usage": _usage_charts(db, h),
        "documents": [{"id": d.id, "kind": d.doc_kind, "number": d.number, "issued_on": _iso(d.issued_on), "total": d.total,
                       "tax_total": d.tax_total, "status": d.status, "against_id": d.against_id} for d in docs],
        "admins": [{"id": a.id, "name": f"{a.title} {a.name}".strip(), "email": a.email, "phone": a.phone, "is_active": bool(a.is_active)} for a in admins],
    }


@router.patch("/{hospital_id}")
def update_info(hospital_id: int, body: InfoIn, db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    h = ha.update_info(db, current, _hospital(db, hospital_id), body.model_dump(exclude_unset=True))
    return {"id": h.id, "name": h.name}


@router.post("/{hospital_id}/change-plan")
def change_plan(hospital_id: int, body: ChangePlanIn, db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    h = ha.change_plan(db, current, _hospital(db, hospital_id), body.model_dump(exclude_unset=True))
    return {"id": h.id, "facility_type": h.facility_type, "plan_id": h.plan_id, "doctors_allowed": h.doctors_allowed}


@router.post("/{hospital_id}/extend")
def extend(hospital_id: int, body: ExtendIn, db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    h = ha.extend(db, current, _hospital(db, hospital_id), body.model_dump(exclude_unset=True))
    return {"id": h.id, "is_active": h.is_active, "end": _iso(h.trial_ends_at if h.is_trial else h.plan_end_date)}


@router.post("/{hospital_id}/start-trial")
def start_trial(hospital_id: int, credits: Optional[int] = Query(None, ge=1, le=1000),
                db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    target = _hospital(db, hospital_id)
    target.trial_credits = credits
    h = ha.start_trial(db, current, target)
    return {"id": h.id, "trial_ends_at": _iso(h.trial_ends_at)}


@router.post("/{hospital_id}/renew")
@limiter.limit("20/minute")
def renew(request: Request, hospital_id: int, body: RenewIn, db: Session = Depends(get_db), current: Doctor = Depends(require_super_admin)):
    h, payment, doc, reactivated = ha.renew(db, current, _hospital(db, hospital_id), body.model_dump(exclude_unset=True))
    return {"id": h.id, "plan_start_date": _iso(h.plan_start_date), "plan_end_date": _iso(h.plan_end_date), "payment_id": payment.id,
            "amount": payment.amount, "document": {"id": doc.id, "number": doc.number, "kind": doc.doc_kind},
            "reactivated": reactivated, "is_active": h.is_active}