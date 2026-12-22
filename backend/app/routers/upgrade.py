"""Upgrade inquiries. Every role's profile menu has an Upgrade button that opens a modal showing the Clinic, Nursing Home and
Hospital plans (features only, no prices) with a Send inquiry button, plus an Enterprise contact form.
Admin sends: it goes straight to the super admin's Upgrade requests. Any other staff: it goes to the hospital admin first,
who sends it on (or dismisses it)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.notification import Notification
from app.models.plan import FacilityLimit, Plan, PlanFeature, PlanVariant
from app.models.upgrade_request import UpgradeRequest
from app.utils.auth import get_current_doctor
from app.utils.plan_labels import plan_label
from app.utils.superadmin_events import record_superadmin_event
from app.utils.text_safety import SafeTextModel

router = APIRouter(prefix="/upgrade", tags=["upgrade"])

FEATURE_LABELS = {
    "receptionist_portal": "Receptionist portal", "doctor_portal": "Doctor portal", "nurse_portal": "Nurse portal",
    "whatsapp": "WhatsApp messages to patients", "patient_portal": "Patient portal", "clinic_analytics": "Admin analytics",
    "staff_attendance": "Staff attendance", "lab": "Lab portal", "pharmacy": "Pharmacy portal",
    "staff_chat": "Staff chat (text only)", "ipd": "IPD: admissions, wards, vitals, consents, discharge",
    "assistant_portal": "Assistant portal", "referral": "Referral to another hospital", "templates": "Pre-filled templates",
    "discharge_whatsapp": "Discharge message on WhatsApp", "radiology_soon": "Radiology (coming soon)",
    "maternity_soon": "Maternity (coming soon)", "ot_soon": "OT / surgery notes (coming soon)",
    "bloodbank_soon": "Blood bank (coming soon)", "setup_support": "Setup support by our team",
    "scribe_dictation": "AI dictation scribe (credits)", "scribe_consultation": "AI consultation scribe, full recording (credits)",
}
OPEN = ("awaiting_admin", "new", "contacted")


class InquiryIn(SafeTextModel):
    facility_type: str            # clinic | nursing_home | hospital | enterprise
    plan_code: Optional[str] = None
    message: Optional[str] = None


def _staff_only(doc: Doctor):
    if doc.role.value in ("super_admin", "patient"):
        raise HTTPException(status_code=403, detail="Not available for this account")


def _scope(lim, doctors) -> str:
    parts = [f"{doctors[0]}–{doctors[-1]} doctors" if len(doctors) > 1 else f"{doctors[0]} doctor"]
    parts.append("unlimited beds" if lim.max_beds is None else (f"up to {lim.max_beds} beds" if lim.max_beds else "OPD"))
    if lim.max_staff_users:
        parts.append(f"up to {lim.max_staff_users} staff users")
    parts.append(f"{lim.storage_gb} GB storage")
    return " · ".join(parts)


@router.get("/catalog")
def catalog(db: Session = Depends(get_db), current: Doctor = Depends(get_current_doctor)):
    """Plans by hospital type, FEATURES ONLY (no prices). Everything comes from the plan tables."""
    _staff_only(current)
    hospital = db.query(Hospital).filter(Hospital.id == current.hospital_id).first()
    plans = db.query(Plan).filter(Plan.is_active == True).order_by(Plan.sort_order, Plan.id).all()  # noqa: E712
    feats, doctors = {}, {}
    for f in db.query(PlanFeature).all():
        feats.setdefault(f.plan_id, []).append(f.feature_key)
    for v in db.query(PlanVariant).all():
        doctors.setdefault(v.plan_id, []).append(v.doctors)
    types = []
    for lim in db.query(FacilityLimit).order_by(FacilityLimit.included_doctors).all():
        mine = [p for p in plans if p.facility_type == lim.facility_type]
        if not mine:
            continue
        basic = next((p for p in mine if p.code == "basic"), mine[0])
        basic_set = set(feats.get(basic.id, []))
        docs = sorted({d for p in mine for d in doctors.get(p.id, [])})
        entries = []
        for p in mine:
            keys = feats.get(p.id, [])
            shown = keys if p is basic else [k for k in keys if k not in basic_set]
            entries.append({"code": p.code, "name": p.name, "scribe_mode": p.scribe_mode, "is_base": p is basic,
                            "features": [FEATURE_LABELS.get(k, k.replace("_", " ").capitalize()) for k in shown]})
        types.append({"facility_type": lim.facility_type, "label": lim.label, "scope": _scope(lim, docs or [lim.included_doctors]),
                      "plans": entries})
    return {"current": {"facility_type": hospital.facility_type if hospital else None,
                        "plan_code": next((p.code for p in plans if hospital and p.id == hospital.plan_id), None)},
            "types": types}


@router.post("/inquiry")
def send_inquiry(body: InquiryIn, db: Session = Depends(get_db), current: Doctor = Depends(get_current_doctor)):
    _staff_only(current)
    hospital = db.query(Hospital).filter(Hospital.id == current.hospital_id).first()
    if hospital is None:
        raise HTTPException(status_code=400, detail="No hospital for this account")
    if body.facility_type == "enterprise":
        code = None
    else:
        code = body.plan_code
        ok = db.query(Plan.id).filter(Plan.facility_type == body.facility_type, Plan.code == code, Plan.is_active == True).first()  # noqa: E712
        if not ok:
            raise HTTPException(status_code=400, detail="Choose a plan from the list")
    if len(body.message or "") > 1000:
        raise HTTPException(status_code=400, detail="Message is too long")
    if db.query(UpgradeRequest.id).filter(UpgradeRequest.hospital_id == hospital.id,
                                          UpgradeRequest.requested_facility_type == body.facility_type,
                                          UpgradeRequest.requested_plan_code == code,
                                          UpgradeRequest.status.in_(OPEN)).first():
        raise HTTPException(status_code=400, detail="An inquiry for this plan is already open. Our team will reach out shortly.")
    is_admin = current.role.value == "admin"
    req = UpgradeRequest(hospital_id=hospital.id, requested_by_id=current.id, requested_facility_type=body.facility_type,
                         requested_plan_code=code, message=(body.message or "").strip() or None,
                         contact_name=f"{current.title or ''} {current.name}".strip(), contact_phone=current.phone or "",
                         contact_email=current.email or "", status="new" if is_admin else "awaiting_admin")
    db.add(req)
    db.flush()
    label = plan_label(body.facility_type, code)
    if is_admin:
        record_superadmin_event(db, hospital, "upgrade_request", f"upgrade_request:{req.id}", "Upgrade inquiry",
                                f"{hospital.name} asked about {label}.", severity="info")
        msg = "Inquiry sent. Our team will reach out shortly."
    else:
        role = current.role.value.replace("_", " ").title()
        db.add(Notification(hospital_id=hospital.id, source_key=f"upgrade_inquiry:{req.id}", type="upgrade_request_internal",
                            severity="info", title="Staff asked about a plan upgrade",
                            message=f"{req.contact_name} ({role}) asked about {label}. Open Upgrade to send it on.",
                            target_doctor_id=None, link_type="upgrade", link_id=req.id))
        msg = "Sent to your hospital admin, who can send it on to our team."
    db.commit()
    return {"message": msg, "id": req.id, "status": req.status}


def _admin_only(doc: Doctor):
    if doc.role.value != "admin":
        raise HTTPException(status_code=403, detail="Only the hospital admin can do this")


@router.get("/pending")
def pending(db: Session = Depends(get_db), current: Doctor = Depends(get_current_doctor)):
    """Staff inquiries waiting for the admin to send on."""
    _admin_only(current)
    rows = db.query(UpgradeRequest).filter(UpgradeRequest.hospital_id == current.hospital_id,
                                           UpgradeRequest.status == "awaiting_admin").order_by(UpgradeRequest.created_at.desc()).all()
    return [{"id": r.id, "plan": plan_label(r.requested_facility_type, r.requested_plan_code), "message": r.message,
             "from": r.contact_name, "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]


def _waiting(db, current, request_id) -> UpgradeRequest:
    _admin_only(current)
    r = db.query(UpgradeRequest).filter(UpgradeRequest.id == request_id, UpgradeRequest.hospital_id == current.hospital_id,
                                        UpgradeRequest.status == "awaiting_admin").first()
    if r is None:
        raise HTTPException(status_code=404, detail="Inquiry not found")
    return r


def _close_notification(db, request_id):
    db.query(Notification).filter(Notification.source_key == f"upgrade_inquiry:{request_id}").update({Notification.is_read: True})


@router.post("/{request_id}/forward")
def forward(request_id: int, db: Session = Depends(get_db), current: Doctor = Depends(get_current_doctor)):
    r = _waiting(db, current, request_id)
    hospital = db.query(Hospital).filter(Hospital.id == r.hospital_id).first()
    r.status, r.forwarded_by_id = "new", current.id
    record_superadmin_event(db, hospital, "upgrade_request", f"upgrade_request:{r.id}", "Upgrade inquiry",
                            f"{hospital.name} asked about {plan_label(r.requested_facility_type, r.requested_plan_code)}.", severity="info")
    _close_notification(db, r.id)
    db.commit()
    return {"message": "Sent to our team. We will reach out shortly."}


@router.post("/{request_id}/dismiss")
def dismiss(request_id: int, db: Session = Depends(get_db), current: Doctor = Depends(get_current_doctor)):
    r = _waiting(db, current, request_id)
    r.status, r.follow_up_notes = "closed", "Dismissed by the hospital admin"
    _close_notification(db, r.id)
    db.commit()
    return {"message": "Dismissed."}