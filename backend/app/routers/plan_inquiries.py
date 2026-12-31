from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.plan import Plan
from app.models.plan_inquiry import PlanInquiry
from app.utils.rate_limit import limiter
from app.utils.text_safety import SafeTextModel
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/plan-inquiries", tags=["plan-inquiries"])


class PlanInquiryIn(SafeTextModel):
    facility_type: Optional[str] = None   # clinic | nursing_home | hospital | enterprise
    requested_tier: Optional[str] = None  # what the website form sends, e.g. "clinic_basic"
    plan_code: Optional[str] = None
    hospital_name: str
    contact_name: str
    contact_phone: str
    contact_email: str
    state: str
    city: str
    preferred_language: str
    message: Optional[str] = None


@router.post("")
@limiter.limit("10/hour")  # per-IP safety net; the per-person limit is inside
def submit_plan_inquiry(request: Request, body: PlanInquiryIn, db: Session = Depends(get_db)):
    """Fully public: no login. The inquiry buttons on the home page (Enterprise and the three hospital types) post here."""
    facility, wanted = body.facility_type, body.plan_code
    if facility is None:
        tier = (body.requested_tier or "").strip().lower()
        facility = next((t for t in ("nursing_home", "hospital", "enterprise", "clinic")
                         if tier == t or tier.startswith(t + "_")), "clinic")
        wanted = tier[len(facility) + 1:]
    code = None
    if facility != "enterprise":
        code = wanted or None
        q = db.query(Plan.id).filter(Plan.facility_type == facility, Plan.is_active == True)  # noqa: E712
        if code:
            q = q.filter(Plan.code == code)
        if not q.first():
            if body.facility_type is not None:
                raise HTTPException(status_code=400, detail="Invalid plan")
            code = None  # never lose a website lead over a plan name
    for _v, _max in ((body.hospital_name, 150), (body.contact_name, 100), (body.contact_phone, 20),
                     (body.contact_email, 150), (body.state, 80), (body.city, 80),
                     (body.preferred_language, 40), (body.message or "", 1000)):
        if len(_v) > _max:
            raise HTTPException(status_code=400, detail="One of the fields is too long")
    import re
    _digits = re.sub(r"\D", "", body.contact_phone)
    if not (10 <= len(_digits) <= 13):
        raise HTTPException(status_code=400, detail="Please enter a valid phone number")
    if body.contact_email.strip() and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", body.contact_email.strip()):
        raise HTTPException(status_code=400, detail="Please enter a valid email address")
    if not body.hospital_name.strip() or not body.contact_name.strip() or not body.contact_phone.strip():
        raise HTTPException(status_code=400, detail="Hospital, contact name and phone are required")
    # At most 3 forms in 15 minutes for one email, and separately for one phone number
    email, phone = body.contact_email.strip().lower(), _digits[-10:]
    recent = db.query(PlanInquiry.contact_email, PlanInquiry.contact_phone).filter(
        PlanInquiry.created_at >= now_ist_naive() - timedelta(minutes=15)).all()
    by_email = sum(1 for e, _ in recent if email and (e or "").strip().lower() == email)
    by_phone = sum(1 for _, p in recent if re.sub(r"\D", "", p or "")[-10:] == phone)
    if by_email >= 3 or by_phone >= 3:
        raise HTTPException(status_code=429, detail="We have received your previous request. Our team will get back to you.")
    db.add(PlanInquiry(
        requested_facility_type=facility,
        requested_plan_code=code,
        hospital_name=body.hospital_name.strip(),
        contact_name=body.contact_name.strip(),
        contact_phone=body.contact_phone.strip(),
        contact_email=body.contact_email.strip(),
        state=body.state.strip(),
        city=body.city.strip(),
        preferred_language=body.preferred_language.strip(),
        message=(body.message or "").strip() or None,
    ))
    db.commit()
    return {"message": "Thanks — our team will reach out shortly."}