"""What a pharmacy may do today. Worked out from dates on every request."""
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.hospital import Hospital
from app.models.pharmacy import PharmacyFile, PharmacyProfile
from app.services.pharmacy_public import REQUIRED_KINDS, _grace_state
from app.services.pharmacy_tiers import ends_at
from app.utils.auth import get_current_doctor
from app.utils.timezone import now_ist_naive


def notice(p, now=None):
    """The tier message due right now, or None. Used by both banners and the daily job."""
    now = now or now_ist_naive()
    end = ends_at(p)
    if p.status == "inactive" or not end:
        return None
    paid = bool(p.paid_until)
    if p.status == "grace" or now >= end:
        if _grace_state(p, now) is None:
            return {"code": "renewal_closed" if paid else "trial_closed", "date": end, "days": 0}
        grace = p.grace_days if p.grace_days is not None else settings.PHARMACY_GRACE_DAYS
        return {"code": "renewal_overdue" if paid else "trial_ended", "date": end + timedelta(days=grace), "days": 0}
    if paid:
        due = end - now <= timedelta(days=7)
    else:
        due = bool(p.trial_start and (now - p.trial_start).days + 1 >= 80 and not p.trial_banner_off)
    if not due:
        return None
    return {"code": "renewal_due" if paid else "trial_ending", "date": end, "days": (end - now).days}


def state(db, p, now=None) -> dict:
    now = now or now_ist_naive()
    have = {k for (k,) in db.query(PharmacyFile.kind).filter(
        PharmacyFile.hospital_id == p.hospital_id, PharmacyFile.status.in_(("pending", "approved")))}
    missing = sorted(REQUIRED_KINDS - have)
    overdue = bool(missing and p.documents_due_at and now > p.documents_due_at)
    trial = p.status == "trial"
    end = ends_at(p)
    ended = p.status in ("grace", "inactive") or bool(end and now >= end)
    day = (now - p.trial_start).days + 1 if p.trial_start else None
    signup_day = (now - (p.documents_due_at - timedelta(days=7))).days if p.documents_due_at else None
    return {
        "blocked": "documents" if overdue else "unpaid" if ended else None,
        "missing": missing,
        "pharmacist_needed": not (p.pharmacist_name and p.pharmacist_reg_no),
        "documents_due_at": p.documents_due_at,
        "tier_code": p.tier_code,
        "paid_until": p.paid_until,
        "notice": notice(p, now),
        "days_left": max((p.trial_end - now).days, 0) if trial and p.trial_end else None,
        "trial_banner": bool(trial and day and day >= 80 and not p.trial_banner_off),
        "reminder_modal": bool(missing and not overdue and signup_day in (4, 5)),
    }


def require_pharmacy_open(request: Request, current_doctor=Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Blocks a pharmacy's stock and billing routes. Other facility types pass untouched."""
    h = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    if not h or h.facility_type != "pharmacy":
        return
    # Pharmacists may read stock; adding or repricing medicines is the admin's job
    if (current_doctor.role.value == "pharmacy" and request.method not in ("GET", "HEAD")
            and request.url.path.startswith(("/admin/medicine", "/admin/master-select/medicines"))):
        raise HTTPException(status_code=403, detail="pharmacy_admin_only")
    p = db.query(PharmacyProfile).filter(PharmacyProfile.hospital_id == h.id).first()
    reason = state(db, p)["blocked"] if p else "unpaid"
    if reason:
        raise HTTPException(status_code=403, detail=f"pharmacy_blocked_{reason}")