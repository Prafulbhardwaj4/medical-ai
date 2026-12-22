from fastapi import APIRouter, Depends, HTTPException, Header, Request
from pydantic import BaseModel, Field, EmailStr, validator
from app.utils.text_safety import SafeTextModel
from typing import Optional, List, Literal
from sqlalchemy.orm import Session
import json
from app.database import get_db
from app.models.hospital import Hospital
from app.models.doctor import Doctor, UserRole
from app.config import settings
import secrets
from app.utils.auth import hash_password, get_current_doctor, now_ist_naive, ist_today, ist_day_bounds, generate_temp_password
from app.services.whatsapp_flows import queue_staff_account_messages, temp_password_expiry
from app.services.whatsapp_messages import wipe_secrets_for_recipient
from app.utils.inventory import line_total
from app.utils.audit import log_action
from app.utils.rate_limit import limiter, client_ip
from app.utils.auth import check_password_strength
import hmac
import re
from app.models.consultation import Consultation
from app.models.patient import Patient
from app.models.admission import Admission
from app.models.checkin import Checkin
from sqlalchemy import func
from datetime import datetime, timedelta
from app.utils.ai_scribe_gate import get_ai_scribe_status
from app.models.suggestion import Suggestion
from app.models.upgrade_request import UpgradeRequest
from app.utils.plan_labels import plan_label
from app.models.hospital_lead import HospitalLead
from app.models.plan_inquiry import PlanInquiry
from app.models.portal import PatientProfileLink
from app.models.superadmin_alert_seen import SuperAdminAlertSeen
from app.models.superadmin_event import SuperAdminEvent

router = APIRouter(prefix="/admin", tags=["admin"])

from app.utils.roles import require_super_admin, require_roles
from app.utils.phone import normalize_phone
from app.services import phone_change as phone_change_svc


@router.get("/notifications-feed")
def get_notifications_feed(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Super admin's own notification feed — deliberately NOT the generic
    per-hospital Notification system (super admin has no hospital_id, so
    that system structurally can't apply). Aggregates exactly the things
    that are actually his to act on: new plan inquiries, hospital leads,
    upgrade requests, unseen suggestions, and stored events (plan ending,
    hospital deactivated, top-up requested, low credits). Each item's "unread" reflects its own real status field
    (or, for the two computed ones, is just always true — they're ongoing
    states with no dismiss action of their own yet)."""
    require_super_admin(current_doctor)
    items = []

    seen = {(r.alert_key, r.marker) for r in db.query(SuperAdminAlertSeen).filter(SuperAdminAlertSeen.doctor_id == current_doctor.id).all()}
    hosp_names = {hid: nm for hid, nm in db.query(Hospital.id, Hospital.name).all()}

    for pi in db.query(PlanInquiry).order_by(PlanInquiry.created_at.desc()).limit(50).all():
        items.append({
            "id": f"plan_inquiry-{pi.id}", "notif_type": "plan_inquiry", "severity": "info",
            "title": "New plan inquiry", "message": f"{pi.hospital_name} enquired about a plan.",
            "created_at": pi.created_at, "unread": pi.status == "new", "nav_section": "plan-inquiries",
        })

    for hl in db.query(HospitalLead).order_by(HospitalLead.created_at.desc()).limit(50).all():
        items.append({
            "id": f"hospital_lead-{hl.id}", "notif_type": "hospital_lead", "severity": "info",
            "title": "New hospital lead", "message": f"New lead: {hl.hospital_name}.",
            "created_at": hl.created_at, "unread": hl.status == "new", "nav_section": "hospital-leads",
        })

    for ur in db.query(UpgradeRequest).filter(UpgradeRequest.status != "awaiting_admin").order_by(UpgradeRequest.created_at.desc()).limit(50).all():
        items.append({
            "id": f"upgrade_request-{ur.id}", "notif_type": "upgrade_request", "severity": "info",
            "title": "New upgrade request", "message": f"{hosp_names.get(ur.hospital_id, 'A hospital')} requested an upgrade.",
            "created_at": ur.created_at, "unread": ur.status == "new", "nav_section": "upgrade-requests",
        })

    for s in db.query(Suggestion).order_by(Suggestion.created_at.desc()).limit(50).all():
        items.append({
            "id": f"suggestion-{s.id}", "notif_type": "suggestion", "severity": "info",
            "title": "New suggestion", "message": f"New suggestion from {s.hospital_name}.",
            "created_at": s.created_at, "unread": s.status == "sent", "nav_section": "suggestions",
        })

    # Stored events (plan ending, hospital deactivated, top-up requested, low credits). Each exists once; seen state is per Super Admin.
    stored_events = (
        db.query(SuperAdminEvent)
        .join(Hospital, Hospital.id == SuperAdminEvent.hospital_id)
        .filter(SuperAdminEvent.event_type.in_(("plan_ending", "hospital_deactivated", "topup_requested", "low_credits")))
        .order_by(SuperAdminEvent.created_at.desc()).limit(50).all()
    )
    for ev in stored_events:
        ev_id = f"event-{ev.id}"
        items.append({
            "id": ev_id, "notif_type": ev.event_type, "severity": ev.severity,
            "title": ev.title, "message": ev.message,
            "created_at": ev.created_at, "unread": (ev_id, ev.dedupe_key) not in seen,
            "nav_section": "hospitals", "hospital_id": ev.hospital_id, "computed": True,
        })

    items.sort(key=lambda x: x["created_at"], reverse=True)
    for it in items:
        it["created_at"] = it["created_at"].isoformat()
    unread_rows = (
        db.query(PlanInquiry).filter(PlanInquiry.status == "new").count()
        + db.query(HospitalLead).filter(HospitalLead.status == "new").count()
        + db.query(UpgradeRequest).filter(UpgradeRequest.status == "new").count()
        + db.query(Suggestion).filter(Suggestion.status == "sent").count()
    )
    unread_computed = sum(1 for it in items if it.get("computed") and it["unread"])
    return {"notifications": items, "unread_count": unread_rows + unread_computed}

class AlertSeenIn(BaseModel):
    alert_id: str = Field(max_length=60)


def _mark_alert_seen(db: Session, doctor: Doctor, alert_id: str):
    kind, _, hid = alert_id.rpartition("-")
    if kind == "event" and hid.isdigit():
        ev = db.query(SuperAdminEvent).filter(SuperAdminEvent.id == int(hid)).first()
        if not ev:
            raise HTTPException(status_code=404, detail="Notification not found")
        already = db.query(SuperAdminAlertSeen).filter(
            SuperAdminAlertSeen.doctor_id == doctor.id,
            SuperAdminAlertSeen.alert_key == alert_id,
            SuperAdminAlertSeen.marker == ev.dedupe_key,
        ).first()
        if not already:
            db.add(SuperAdminAlertSeen(doctor_id=doctor.id, alert_key=alert_id, marker=ev.dedupe_key))
        return
    raise HTTPException(status_code=400, detail="Invalid alert")


@router.post("/notifications-feed/seen")
def mark_alert_seen(
    body: AlertSeenIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    _mark_alert_seen(db, current_doctor, body.alert_id)
    db.commit()
    return {"ok": True}


@router.post("/notifications-feed/seen-all")
def mark_all_alerts_seen(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    feed = get_notifications_feed(db=db, current_doctor=current_doctor)
    for it in feed["notifications"]:
        if it.get("computed") and it["unread"]:
            _mark_alert_seen(db, current_doctor, it["id"])
    db.commit()
    return {"ok": True}


@router.get("/upgrade-requests")
def list_upgrade_requests(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    requests = db.query(UpgradeRequest).filter(UpgradeRequest.status != "awaiting_admin").order_by(UpgradeRequest.created_at.desc()).all()
    result = []
    for r in requests:
        hospital = db.query(Hospital).filter(Hospital.id == r.hospital_id).first()
        result.append({
            "id": r.id,
            "hospital_id": r.hospital_id,
            "hospital_name": hospital.name if hospital else "Unknown",
            "requested_tier": plan_label(r.requested_facility_type, r.requested_plan_code),
            "forwarded_by_id": r.forwarded_by_id,
            "message": r.message,
            "contact_name": r.contact_name,
            "contact_phone": r.contact_phone,
            "contact_email": r.contact_email,
            "follow_up_notes": r.follow_up_notes,
            "owner": r.owner,
            "next_follow_up_at": r.next_follow_up_at.date().isoformat() if r.next_follow_up_at else None,
            "contacted_at": r.contacted_at.isoformat() if r.contacted_at else None,
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        })
    return result


@router.patch("/upgrade-requests/{request_id}/mark-contacted")
def mark_upgrade_request_contacted(
    request_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    req = db.query(UpgradeRequest).filter(UpgradeRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    req.status = "contacted" if req.status == "new" else "new"
    req.contacted_at = now_ist_naive() if req.status == "contacted" else None
    db.commit()
    log_action(db, current_doctor, action="upgrade_request_status_changed", target_type="upgrade_request", target_id=req.id,
               target_label=plan_label(req.requested_facility_type, req.requested_plan_code), details=f"Status set to {req.status}", hospital_id=req.hospital_id)
    return {"id": req.id, "status": req.status}


@router.get("/hospital-leads")
def list_hospital_leads(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    leads = db.query(HospitalLead).order_by(HospitalLead.created_at.desc()).all()
    result = []
    for l in leads:
        # "Requested By" needs a name, not just a phone number — resolved via
        # the account's EARLIEST linked patient profile (the one created at
        # signup, per PatientProfileLink's own docstring), so a family
        # account with multiple profiles always shows the main/first person,
        # not whichever profile happens to be most recent.
        main_link = (
            db.query(PatientProfileLink)
            .filter(PatientProfileLink.account_id == l.patient_account_id)
            .order_by(PatientProfileLink.id.asc())
            .first()
        )
        contact_name = main_link.patient.name if main_link and main_link.patient else None
        result.append({
            "id": l.id,
            "contact_name": contact_name,
            "contact_phone": l.contact_phone,
            "state": l.state,
            "city": l.city,
            "hospital_name": l.hospital_name,
            "location": l.location,
            "note": l.note,
            "follow_up_notes": l.follow_up_notes,
            "owner": l.owner,
            "next_follow_up_at": l.next_follow_up_at.date().isoformat() if l.next_follow_up_at else None,
            "contacted_at": l.contacted_at.isoformat() if l.contacted_at else None,
            "converted_hospital_id": l.converted_hospital_id,
            "converted_hospital_name": (db.query(Hospital.name).filter(Hospital.id == l.converted_hospital_id).scalar() if l.converted_hospital_id else None),
            "status": l.status,
            "created_at": l.created_at.isoformat() if l.created_at else None,
        })
    return result


@router.patch("/hospital-leads/{lead_id}/mark-contacted")
def mark_hospital_lead_contacted(
    lead_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    lead = db.query(HospitalLead).filter(HospitalLead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if lead.status == "converted":
        raise HTTPException(status_code=400, detail="This lead is already converted")
    lead.status = "contacted" if lead.status == "new" else "new"
    lead.contacted_at = now_ist_naive() if lead.status == "contacted" else None
    db.commit()
    log_action(db, current_doctor, action="hospital_lead_status_changed", target_type="hospital_lead", target_id=lead.id,
               target_label=lead.hospital_name, details=f"Status set to {lead.status}", hospital_id=None)
    return {"id": lead.id, "status": lead.status}


class FollowUpIn(SafeTextModel):
    status: Optional[Literal["new", "contacted", "closed"]] = None
    owner: Optional[str] = Field(default=None, max_length=100)
    next_follow_up_at: Optional[str] = None  # YYYY-MM-DD; empty string clears it
    follow_up_notes: Optional[str] = Field(default=None, max_length=2000)


def _apply_follow_up(db: Session, current_doctor: Doctor, row, body: FollowUpIn, kind: str, label: str, hospital_id=None):
    data = body.dict(exclude_unset=True)
    changes = []
    if data.get("status") and data["status"] != row.status:
        if row.status == "converted":
            raise HTTPException(status_code=400, detail="This lead is already converted")
        changes.append(f"status: {row.status} -> {data['status']}")
        row.status = data["status"]
        if row.status == "contacted" and not row.contacted_at:
            row.contacted_at = now_ist_naive()
    if "owner" in data:
        new_owner = (data["owner"] or "").strip() or None
        if new_owner != row.owner:
            changes.append(f"owner: {row.owner or '-'} -> {new_owner or '-'}")
            row.owner = new_owner
    if "next_follow_up_at" in data:
        raw = (data["next_follow_up_at"] or "").strip()
        parsed = None
        if raw:
            try:
                parsed = datetime.strptime(raw, "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Follow-up date must be YYYY-MM-DD")
        old = row.next_follow_up_at.date().isoformat() if row.next_follow_up_at else "-"
        if (parsed.date().isoformat() if parsed else "-") != old:
            changes.append(f"next follow-up: {old} -> {raw or '-'}")
            row.next_follow_up_at = parsed
    if "follow_up_notes" in data:
        new_notes = (data["follow_up_notes"] or "").strip() or None
        if new_notes != row.follow_up_notes:
            changes.append("notes updated")
            row.follow_up_notes = new_notes
    if not changes:
        return
    db.commit()
    log_action(db, current_doctor, action=f"{kind}_follow_up_updated", target_type=kind, target_id=row.id,
               target_label=label, details="; ".join(changes), hospital_id=hospital_id)


@router.patch("/hospital-leads/{lead_id}/follow-up")
def update_hospital_lead_follow_up(
    lead_id: int,
    body: FollowUpIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    lead = db.query(HospitalLead).filter(HospitalLead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    _apply_follow_up(db, current_doctor, lead, body, "hospital_lead", lead.hospital_name)
    return {"id": lead.id, "status": lead.status}


@router.patch("/upgrade-requests/{request_id}/follow-up")
def update_upgrade_request_follow_up(
    request_id: int,
    body: FollowUpIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    req = db.query(UpgradeRequest).filter(UpgradeRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    _apply_follow_up(db, current_doctor, req, body, "upgrade_request", plan_label(req.requested_facility_type, req.requested_plan_code), hospital_id=req.hospital_id)
    return {"id": req.id, "status": req.status}

@router.get("/plan-inquiries")
def list_plan_inquiries(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    inquiries = db.query(PlanInquiry).order_by(PlanInquiry.created_at.desc()).all()
    return [
        {
            "id": i.id,
            "requested_tier": plan_label(i.requested_facility_type, i.requested_plan_code),
            "billing_period": "yearly",
            "hospital_name": i.hospital_name,
            "contact_name": i.contact_name,
            "contact_phone": i.contact_phone,
            "contact_email": i.contact_email,
            "state": i.state,
            "city": i.city,
            "preferred_language": i.preferred_language,
            "message": i.message,
            "status": i.status,
            "created_at": i.created_at.isoformat() if i.created_at else None,
        }
        for i in inquiries
    ]


@router.patch("/plan-inquiries/{inquiry_id}/mark-contacted")
def mark_plan_inquiry_contacted(
    inquiry_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_super_admin(current_doctor)
    inquiry = db.query(PlanInquiry).filter(PlanInquiry.id == inquiry_id).first()
    if not inquiry:
        raise HTTPException(status_code=404, detail="Inquiry not found")
    inquiry.status = "contacted" if inquiry.status == "new" else "new"
    db.commit()
    log_action(db, current_doctor, action="plan_inquiry_status_changed", target_type="plan_inquiry", target_id=inquiry.id,
               target_label=inquiry.hospital_name, details=f"Status set to {inquiry.status}", hospital_id=None)
    return {"id": inquiry.id, "status": inquiry.status}








def serialize_billing_block(db: Session, hospital: Hospital) -> dict:
    """Plan, dates, status and credits of one hospital, shared by the hospital list and detail views."""
    from app.utils.hospital_status import plan_phase, days_to_plan_end
    from app.utils.plan_gate import plan_usage
    usage = plan_usage(db, hospital)
    status = get_ai_scribe_status(db, hospital)
    iso = lambda d: d.isoformat() if d else None
    return {
        "facility_type": hospital.facility_type,
        "plan": usage["plan"],
        "doctors_allowed": hospital.doctors_allowed,
        "is_trial": hospital.is_trial,
        "trial_ends_at": iso(hospital.trial_ends_at),
        "plan_start_date": iso(hospital.plan_start_date),
        "plan_end_date": iso(hospital.plan_end_date),
        "plan_year_number": hospital.plan_year_number,
        "plan_phase": plan_phase(hospital),
        "days_to_plan_end": days_to_plan_end(hospital),
        "deactivation_reason": hospital.deactivation_reason,
        "has_ai_scribe": status["scribe_mode"] != "none",
        "credits_left": status["total_remaining"],
        "limits": usage["limits"],
        "usage": usage["usage"],
    }





def verify_super_admin_key(x_super_admin_key: str = Header(...)):
    expected = settings.SUPER_ADMIN_KEY
    # An unset/empty key must never match anything (previously an empty
    # header matched an empty setting). Constant-time compare on bytes.
    if not expected or not secrets.compare_digest(
        x_super_admin_key.encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(status_code=403, detail="Invalid super admin key")

def validate_fields(name, email, phone):
    # Password is never admin-supplied: every new account gets a random
    # one-time password (generate_temp_password) that is shown to the creating
    # admin once, and must be replaced via /auth/set-new-password on first login.
    if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
        raise HTTPException(status_code=400, detail="Invalid email format")
    if not re.match(r'^\+?[0-9]{10,13}$', phone):
        raise HTTPException(status_code=400, detail="Invalid phone number")
    if len(name.strip()) < 2:
        raise HTTPException(status_code=400, detail="Name too short")

VALID_HOSPITAL_TYPES = {"government", "private"}







def generate_doctor_uid(db: Session, hospital_code: str) -> str:
    import secrets, string
    prefix = (hospital_code or "STAF").replace("-", "")[:4].upper()
    alphabet = string.ascii_uppercase + string.digits
    while True:
        suffix = "".join(secrets.choice(alphabet) for _ in range(6))
        uid = f"{prefix}-{suffix}"
        if not db.query(Doctor).filter(Doctor.doctor_uid == uid).first():
            return uid


class CreateDoctorIn(SafeTextModel):
    hospital_id: int
    name: str = Field(max_length=100)
    email: str = Field(max_length=150)
    phone: str = Field(max_length=20)
    specialization: str = Field(default="", max_length=100)
    title: str = Field(default="Dr.", max_length=20)
    registration_number: str = Field(default="", max_length=50)
    role: str = Field(default="doctor", max_length=20)
    room_number: str = Field(default="", max_length=30)
    consultation_fee: Optional[float] = Field(default=None, ge=0, le=1000000)
    professional_fee_per_admission: Optional[float] = Field(default=None, ge=0, le=10000000)


@router.post("/doctors", status_code=201)
def create_doctor(
    body: CreateDoctorIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin", "super_admin"))
):
    # Personal data comes in the JSON body, never the URL, so it stays out of access logs.
    hospital_id = body.hospital_id
    name = body.name.strip()
    email = body.email.strip()
    phone = body.phone.strip()
    specialization = body.specialization.strip()
    title = body.title
    registration_number = body.registration_number.strip()
    role = body.role
    room_number = body.room_number
    consultation_fee = body.consultation_fee
    professional_fee_per_admission = body.professional_fee_per_admission
    # Only admin can create doctors
    
    if role not in ["admin", "doctor", "receptionist", "nurse", "assistant", "lab", "pharmacy"]:
        raise HTTPException(status_code=400, detail="Invalid role")
    if role == "doctor" and not registration_number:
        raise HTTPException(status_code=400, detail="Medical registration number is required for doctors (it is printed on prescriptions)")

    # Admin can only create doctors for their own hospital
    if current_doctor.role.value != "super_admin" and current_doctor.hospital_id != hospital_id:
        raise HTTPException(status_code=403, detail="Cannot create doctor for another hospital")

    validate_fields(name, email, phone)

    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    email = email.lower().strip()
    existing = db.query(Doctor).filter(Doctor.email == email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    from app.utils.plan_gate import check_can_add_account
    check_can_add_account(db, hospital, role, current_doctor.role.value)  # plan roles, doctor count, staff cap -> 403

    temp_password = generate_temp_password()
    doctor = Doctor(
        title=title,
        name=name,
        email=email,
        phone=phone,
        specialization=specialization,
        registration_number=registration_number,
        room_number=room_number or None,
        clinic_name=hospital.name,
        hashed_password=hash_password(temp_password),
        must_change_password=True,
        temp_password_expires_at=temp_password_expiry(),
        role=UserRole(role),
        hospital_id=hospital_id,
        is_active=True,
        created_by=current_doctor.id,
        consultation_fee=consultation_fee if role in ["doctor", "admin"] else None,
        professional_fee_per_admission=professional_fee_per_admission if role in ["doctor", "admin"] else None,
        doctor_uid=generate_doctor_uid(db, hospital.hospital_code),
        is_main_doctor=(role == "admin"),
    )
    db.add(doctor)
    db.flush()
    queue_staff_account_messages(db, doctor, hospital, temp_password, creator=current_doctor)  # welcome + temporary password
    db.commit()
    db.refresh(doctor)

    log_action(
        db, current_doctor,
        action="account_created",
        target_type="doctor",
        target_id=doctor.id,
        target_label=f"{doctor.title} {doctor.name}",
        details=f"Created as {doctor.role.value} in {hospital.name}"
    )

    return {
        "id": doctor.id,
        "name": doctor.name,
        "email": doctor.email,
        "role": doctor.role.value,
        "hospital": hospital.name,
        "temporary_password": temp_password  # shown to the admin once, never stored in plain text
    }

@router.post("/doctors/{doctor_id}/reset-password")
def reset_staff_password(
    doctor_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    # Hospital admins only (Super Admin has /accounts/{id}/reset-password).
    if current_doctor.role.value != "admin":
        raise HTTPException(status_code=403, detail="Not authorized")

    target = db.query(Doctor).filter(Doctor.id == doctor_id).first()
    # Same 404 for "doesn't exist" and "another hospital's staff": no probing.
    if not target or target.hospital_id != current_doctor.hospital_id:
        raise HTTPException(status_code=404, detail="Staff member not found")
    if target.id == current_doctor.id:
        raise HTTPException(status_code=400, detail="Use Change Password to change your own password")
    if target.role.value in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="Admin accounts can only be reset by the platform administrator")

    temp_password = generate_temp_password()
    target.hashed_password = hash_password(temp_password)
    target.must_change_password = True
    target.temp_password_expires_at = temp_password_expiry()
    wipe_secrets_for_recipient(db, recipient_kind="staff", recipient_id=target.id)
    target.password_changed_at = datetime.utcnow()  # signs out every existing session
    target.failed_login_attempts = 0
    target.locked_until = None
    db.commit()

    log_action(
        db, current_doctor,
        action="password_reset",
        target_type="doctor",
        target_id=target.id,
        target_label=f"{target.title} {target.name}",
        hospital_id=target.hospital_id
    )
    return {"id": target.id, "new_password": temp_password}

@router.get("/billing/today")
def billing_today(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin"))
):

    from app.models.checkin import Checkin
    from app.models.medicine_order import MedicineOrder

    checkins = db.query(Checkin).filter(
        Checkin.hospital_id == current_doctor.hospital_id,
        Checkin.visit_date == ist_today()
    ).all()

    paid = [c for c in checkins if c.is_paid]
    unpaid = [c for c in checkins if not c.is_paid]

    from app.models.refund import Refund as _Refund
    _rs, _re = ist_day_bounds()
    _paid_on = func.coalesce(_Refund.settled_at, _Refund.processed_at)
    refunds_today = round(sum((r.amount or 0) for r in db.query(_Refund).filter(
        _Refund.hospital_id == current_doctor.hospital_id,
        _Refund.status == "completed",
        _paid_on >= _rs, _paid_on < _re
    ).all()), 2)

    from app.models.test_order import TestOrder

    consultation_collected = round(sum((c.consultation_fee or 0) for c in paid), 2)
    consultation_unpaid = round(sum((c.consultation_fee or 0) for c in unpaid), 2)

    # Test money comes ONLY from lab orders, never from Checkin.test_fee.
    # admission_id empty = OPD test. IPD tests are billed on the discharge bill.
    _t_start, _t_end = ist_day_bounds()
    tests_collected = round(db.query(func.coalesce(func.sum(TestOrder.price), 0)).filter(
        TestOrder.hospital_id == current_doctor.hospital_id,
        TestOrder.admission_id.is_(None),
        TestOrder.status != "payment_pending",
        TestOrder.paid_at >= _t_start, TestOrder.paid_at < _t_end
    ).scalar() or 0, 2)
    tests_unpaid = round(db.query(func.coalesce(func.sum(TestOrder.price), 0)).filter(
        TestOrder.hospital_id == current_doctor.hospital_id,
        TestOrder.admission_id.is_(None),
        TestOrder.status == "payment_pending",
        TestOrder.included == True,  # noqa: E712
        TestOrder.created_at >= _t_start, TestOrder.created_at < _t_end
    ).scalar() or 0, 2)

    total_collected = round(consultation_collected + tests_collected, 2)
    total_unpaid = round(consultation_unpaid + tests_unpaid, 2)

    today_start, today_end = ist_day_bounds()
    medicine_total = db.query(MedicineOrder).filter(
        MedicineOrder.hospital_id == current_doctor.hospital_id,
        MedicineOrder.status.in_(["paid", "dispensed"]),
        MedicineOrder.paid_at >= today_start,
        MedicineOrder.paid_at < today_end
    ).all()
    pharmacy_collected = round(sum(line_total(m.unit_price or 0, ((m.billed_quantity if m.billed_quantity is not None else m.quantity) or 0)) for m in medicine_total), 2)
    pharmacy_by_method = {}
    for m in medicine_total:
        key = m.payment_method or "unspecified"
        pharmacy_by_method[key] = round(pharmacy_by_method.get(key, 0) + line_total(m.unit_price or 0, ((m.billed_quantity if m.billed_quantity is not None else m.quantity) or 0)), 2)

    from app.utils.money_totals import collected_summary, billed_total
    _money = collected_summary(db, current_doctor.hospital_id, today_start, today_end)
    billed_today = billed_total(db, current_doctor.hospital_id, today_start, today_end)

    return {
        # "Collected" = by payment date, net of refunds and approved waivers.
        # "Billed" = invoices dated today. Same numbers as day-end and revenue history.
        "total_collected": _money["net"],
        "collected": _money["net"],
        "billed": billed_today,
        "waivers_today": _money["waivers"],
        "refunds_today": refunds_today,
        "consultation_and_test_collected": total_collected,
        "consultation_collected": consultation_collected,
        "tests_collected": tests_collected,
        "pharmacy_collected": pharmacy_collected,
        "pharmacy_by_method": pharmacy_by_method,
        "paid_count": len(paid),
        "unpaid_count": len(unpaid),
        "unpaid_amount": total_unpaid
    }

@router.patch("/hospital/fee-settings")
def update_fee_settings(
    default_consultation_fee: float,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin"))
):

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    if not (0 <= default_consultation_fee <= 1_000_000):
        raise HTTPException(status_code=400, detail="Consultation fee must be between 0 and 10,00,000")
    _old_fee = hospital.default_consultation_fee
    hospital.default_consultation_fee = default_consultation_fee
    db.commit()
    log_action(
        db, current_doctor,
        action="fee_settings_updated",
        target_type="hospital",
        target_id=hospital.id,
        target_label=hospital.name,
        details=f"default_consultation_fee: {_old_fee!r} -> {default_consultation_fee!r}",
        hospital_id=hospital.id,
    )
    return {"default_consultation_fee": hospital.default_consultation_fee}


@router.get("/hospital/details")
def get_hospital_details(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin"))
):

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    return {
        # Read-only — set by super admin only, tied to billing/plan tracking, never editable here
        "name": hospital.name,
        "hospital_code": hospital.hospital_code,
        "hospital_type": hospital.hospital_type,
        "city": hospital.city,
        "state": hospital.state,
        # Editable by hospital admin
        "address": hospital.address,
        "gstin": hospital.gstin,
        "clinical_establishment_reg_no": hospital.clinical_establishment_reg_no,
        "drug_licence_no": hospital.drug_licence_no,
        "phone": hospital.phone,
        "contact_numbers": json.loads(hospital.contact_numbers) if hospital.contact_numbers else [],
        "emails": json.loads(hospital.emails) if hospital.emails else [],
        "logo_base64": hospital.logo_base64,
        "default_consultation_fee": hospital.default_consultation_fee,
        "consultation_gst_percent": hospital.consultation_gst_percent,
        "test_gst_percent": hospital.test_gst_percent,
        "room_gst_percent": hospital.room_gst_percent,
        "charge_gst_percent": hospital.charge_gst_percent,
        "room_gst_threshold_per_day": hospital.room_gst_threshold_per_day,
        "waiver_auto_approve_cap": hospital.waiver_auto_approve_cap,
        "waiver_auto_approve_percent": hospital.waiver_auto_approve_percent,
        "hsn_consultation": hospital.hsn_consultation,
        "hsn_test": hospital.hsn_test,
        "hsn_room": hospital.hsn_room,
        "hsn_charge": hospital.hsn_charge
    }


class ContactNumberIn(BaseModel):
    type: Literal["mobile", "landline"]
    number: str

    @validator("number")
    def validate_number(cls, v, values):
        v = (v or "").strip()
        ctype = values.get("type")
        if ctype == "mobile":
            digits = re.sub(r"\D", "", v)
            if len(digits) != 10:
                raise ValueError("Mobile number must be exactly 10 digits")
            return f"+91{digits}"
        # landline — deliberately no fixed pattern (extensions, STD codes,
        # dashes all vary), just make sure something was actually entered
        if not v:
            raise ValueError("Landline number can't be empty")
        return v


class HospitalDetailsUpdate(SafeTextModel):
    address: Optional[str] = None
    gstin: Optional[str] = None
    clinical_establishment_reg_no: Optional[str] = Field(default=None, max_length=60)
    drug_licence_no: Optional[str] = Field(default=None, max_length=60)
    phone: Optional[str] = None
    contact_numbers: Optional[List[ContactNumberIn]] = None
    emails: Optional[List[EmailStr]] = None

    @validator("gstin")
    def validate_gstin(cls, v):
        if v is None:
            return v
        v = v.strip().upper()
        if not v:
            return None
        if not re.fullmatch(r"(0[1-9]|[12][0-9]|3[0-8])[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", v):
            raise ValueError("Enter a valid 15-character GSTIN (e.g. 06ABCDE1234F1Z5)")
        return v

    @validator("consultation_gst_percent", "test_gst_percent", "room_gst_percent", "charge_gst_percent",
               "waiver_auto_approve_percent", allow_reuse=True)
    def validate_percent(cls, v):
        if v is not None and not (0 <= v <= 100):
            raise ValueError("Percentage must be between 0 and 100")
        return v

    @validator("waiver_auto_approve_cap", "room_gst_threshold_per_day", allow_reuse=True)
    def validate_amount(cls, v):
        if v is not None and not (0 <= v <= 10_000_000):
            raise ValueError("Amount must be between 0 and 1,00,00,000")
        return v

    logo_base64: Optional[str] = None
    consultation_gst_percent: Optional[float] = None
    test_gst_percent: Optional[float] = None
    room_gst_percent: Optional[float] = None
    charge_gst_percent: Optional[float] = None
    room_gst_threshold_per_day: Optional[float] = None
    waiver_auto_approve_cap: Optional[float] = None
    waiver_auto_approve_percent: Optional[float] = None
    hsn_consultation: Optional[str] = None
    hsn_test: Optional[str] = None
    hsn_room: Optional[str] = None
    hsn_charge: Optional[str] = None
    # Deliberately no name/city/state/hospital_code/hospital_type here —
    # those are set once by super admin at hospital creation and tied to
    # billing/plan tracking. Admin cannot touch them even via direct API call.


@router.patch("/hospital/details")
def update_hospital_details(
    payload: HospitalDetailsUpdate,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin"))
):

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    _audit_fields = (
        "address", "gstin", "phone", "consultation_gst_percent", "test_gst_percent", "room_gst_percent",
        "charge_gst_percent", "room_gst_threshold_per_day", "waiver_auto_approve_cap",
        "waiver_auto_approve_percent", "hsn_consultation", "hsn_test", "hsn_room", "hsn_charge",
        "contact_numbers", "emails",
    )
    _before = {k: getattr(hospital, k) for k in _audit_fields}
    _logo_before = bool(hospital.logo_base64)

    if payload.address is not None:
        hospital.address = payload.address.strip()
    if payload.gstin is not None:
        hospital.gstin = payload.gstin.strip() or None
    if payload.clinical_establishment_reg_no is not None:
        hospital.clinical_establishment_reg_no = payload.clinical_establishment_reg_no.strip() or None
    if payload.drug_licence_no is not None:
        hospital.drug_licence_no = payload.drug_licence_no.strip() or None
    if payload.phone is not None:
        hospital.phone = payload.phone.strip() or None
    if payload.contact_numbers is not None:
        hospital.contact_numbers = json.dumps([{"type": c.type, "number": c.number} for c in payload.contact_numbers]) if payload.contact_numbers else None
    if payload.emails is not None:
        hospital.emails = json.dumps([str(e) for e in payload.emails]) if payload.emails else None
    if payload.logo_base64 is not None:
        logo = payload.logo_base64.strip()
        if not logo:
            hospital.logo_base64 = None
        else:
            if not (logo.startswith("data:image/png;base64,") or logo.startswith("data:image/jpeg;base64,")):
                raise HTTPException(status_code=400, detail="Logo must be a PNG or JPEG image")
            if len(logo) > 700_000:
                raise HTTPException(status_code=400, detail="Logo image is too large (max ~500KB)")
            hospital.logo_base64 = logo
    if payload.consultation_gst_percent is not None:
        hospital.consultation_gst_percent = payload.consultation_gst_percent or None
    if payload.test_gst_percent is not None:
        hospital.test_gst_percent = payload.test_gst_percent or None
    if payload.room_gst_percent is not None:
        hospital.room_gst_percent = payload.room_gst_percent or None
    if payload.charge_gst_percent is not None:
        hospital.charge_gst_percent = payload.charge_gst_percent or None
    if payload.room_gst_threshold_per_day is not None:
        hospital.room_gst_threshold_per_day = payload.room_gst_threshold_per_day
    if payload.waiver_auto_approve_cap is not None:
        hospital.waiver_auto_approve_cap = payload.waiver_auto_approve_cap or None
    if payload.waiver_auto_approve_percent is not None:
        hospital.waiver_auto_approve_percent = payload.waiver_auto_approve_percent or None
    if payload.hsn_consultation is not None:
        hospital.hsn_consultation = payload.hsn_consultation or None
    if payload.hsn_test is not None:
        hospital.hsn_test = payload.hsn_test or None
    if payload.hsn_room is not None:
        hospital.hsn_room = payload.hsn_room or None
    if payload.hsn_charge is not None:
        hospital.hsn_charge = payload.hsn_charge or None

    db.commit()

    _changes = [f"{k}: {_before[k]!r} -> {getattr(hospital, k)!r}" for k in _audit_fields if _before[k] != getattr(hospital, k)]
    if _logo_before != bool(hospital.logo_base64):
        _changes.append(f"logo: {'set' if hospital.logo_base64 else 'removed'}")
    if _changes:
        log_action(
            db, current_doctor,
            action="hospital_details_updated",
            target_type="hospital",
            target_id=hospital.id,
            target_label=hospital.name,
            details="; ".join(_changes)[:1800],
            hospital_id=hospital.id,
        )
    return {
        "address": hospital.address,
        "gstin": hospital.gstin,
        "phone": hospital.phone,
        "contact_numbers": json.loads(hospital.contact_numbers) if hospital.contact_numbers else [],
        "emails": json.loads(hospital.emails) if hospital.emails else [],
        "logo_base64": hospital.logo_base64,
        "clinical_establishment_reg_no": hospital.clinical_establishment_reg_no,
        "drug_licence_no": hospital.drug_licence_no,
        "consultation_gst_percent": hospital.consultation_gst_percent,
        "test_gst_percent": hospital.test_gst_percent,
        "room_gst_percent": hospital.room_gst_percent,
        "charge_gst_percent": hospital.charge_gst_percent,
        "room_gst_threshold_per_day": hospital.room_gst_threshold_per_day,
        "waiver_auto_approve_cap": hospital.waiver_auto_approve_cap,
        "waiver_auto_approve_percent": hospital.waiver_auto_approve_percent,
        "hsn_consultation": hospital.hsn_consultation,
        "hsn_test": hospital.hsn_test,
        "hsn_room": hospital.hsn_room,
        "hsn_charge": hospital.hsn_charge
    }

ROOM_TYPE_PICKER_MAP = {"doctor": "Doctor", "nurse": "Nurse", "lab": "Lab"}

def serialize_room(r):
    return {
        "id": r.id,
        "room_number": r.room_number or "",
        "name": r.name or "",
        "room_type": r.room_type or "General",
        "type_confirmed": r.type_confirmed,
        "sequence_number": r.sequence_number,
        "display": f"{r.name or ''}{' (' + r.room_number + ')' if r.room_number else ''}".strip()
    }

def _make_room_slot(db, hospital_id, seq, exclude_room_id=None):
    """Free up sequence_number `seq` by shifting every active room at/after it up by one,
    so a new/moved room can drop into that slot (e.g. an inserted OPD room pushes the
    Emergency block after it down, keeping each type's numbers contiguous)."""
    from app.models.room import Room
    query = db.query(Room).filter(
        Room.hospital_id == hospital_id,
        Room.is_active == True,
        Room.sequence_number != None,
        Room.sequence_number >= seq
    )
    if exclude_room_id is not None:
        query = query.filter(Room.id != exclude_room_id)
    for r in query.order_by(Room.sequence_number.desc()).all():
        r.sequence_number += 1

@router.get("/rooms")
def list_rooms(
    for_picker: str = "",
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    from app.models.room import Room
    query = db.query(Room).filter(
        Room.hospital_id == current_doctor.hospital_id,
        Room.is_active == True
    )
    picker_type = ROOM_TYPE_PICKER_MAP.get(for_picker.strip().lower())
    if picker_type:
        # Doctor picker only shows Doctor-type rooms, nurse picker only Nurse-type —
        # General/Emergency/Other are deliberately excluded from both staff pickers.
        query = query.filter(Room.room_type == picker_type)
    rooms = query.all()
    return [serialize_room(r) for r in rooms]

@router.post("/rooms")
def create_room(
    room_number: str = "",
    name: str = "",
    room_type: str = "General",
    sequence_number: Optional[int] = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin"))
):

    if not room_number.strip() and not name.strip():
        raise HTTPException(status_code=400, detail="At least a room number or name is required")

    from app.models.room import Room
    if sequence_number is not None:
        if sequence_number < 1:
            raise HTTPException(status_code=400, detail="Sequence number must be positive")
        _make_room_slot(db, current_doctor.hospital_id, sequence_number)

    room = Room(
        hospital_id=current_doctor.hospital_id,
        room_number=room_number.strip() or None,
        name=name.strip() or None,
        room_type=room_type.strip() or "General",
        type_confirmed=True,
        is_active=True,
        sequence_number=sequence_number
    )
    db.add(room)
    db.commit()
    db.refresh(room)
    return serialize_room(room)

@router.patch("/rooms/{room_id}")
def update_room_type(
    room_id: int,
    room_type: str = "",
    sequence_number: Optional[int] = None,
    clear_sequence_number: bool = False,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin"))
):

    if not room_type.strip():
        raise HTTPException(status_code=400, detail="Room type is required")

    from app.models.room import Room
    room = db.query(Room).filter(
        Room.id == room_id,
        Room.hospital_id == current_doctor.hospital_id
    ).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    if sequence_number is not None:
        if sequence_number < 1:
            raise HTTPException(status_code=400, detail="Sequence number must be positive")
        if room.sequence_number != sequence_number:
            _make_room_slot(db, current_doctor.hospital_id, sequence_number, exclude_room_id=room.id)
            room.sequence_number = sequence_number
    elif clear_sequence_number:
        room.sequence_number = None

    room.room_type = room_type.strip()
    room.type_confirmed = True
    db.commit()
    db.refresh(room)
    return serialize_room(room)

@router.delete("/rooms/{room_id}")
def delete_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin"))
):

    from app.models.room import Room
    room = db.query(Room).filter(
        Room.id == room_id,
        Room.hospital_id == current_doctor.hospital_id
    ).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    from app.models.attendance import AttendanceRecord
    from app.utils.timezone import ist_today as _ist_today
    _in_use = db.query(AttendanceRecord).filter(
        AttendanceRecord.hospital_id == current_doctor.hospital_id,
        AttendanceRecord.room_id == room.id,
        AttendanceRecord.date == _ist_today(),
        AttendanceRecord.status.in_(["present", "on_break", "away_emergency"]),
    ).first()
    if _in_use:
        raise HTTPException(status_code=400, detail="A doctor is currently marked present in this room. Ask them to go off duty or change room first.")

    room.is_active = False
    db.commit()
    log_action(
        db, current_doctor,
        action="room_deleted",
        target_type="room",
        target_id=room.id,
        target_label=room.name or room.room_number or f"Room {room.id}",
        hospital_id=current_doctor.hospital_id,
    )
    return {"deleted": True}

@router.get("/doctors")
def list_doctors(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin", "super_admin"))
):

    doctors_query = db.query(Doctor).filter(
        Doctor.role.in_([UserRole.doctor, UserRole.admin, UserRole.receptionist, UserRole.nurse, UserRole.assistant, UserRole.lab, UserRole.pharmacy, UserRole.radiology])
    )
    if current_doctor.role.value != "super_admin":
        doctors_query = doctors_query.filter(Doctor.hospital_id == current_doctor.hospital_id)
    doctors = doctors_query.all()

    now = now_ist_naive()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = now - timedelta(days=7)

    from app.models.checkin import Checkin

    result = []
    for d in doctors:
        if d.role.value in ("nurse", "assistant"):
            total = db.query(Checkin).filter(Checkin.vitals_recorded_by == d.id).count()
            today = db.query(Checkin).filter(Checkin.vitals_recorded_by == d.id, Checkin.vitals_recorded_at >= today_start).count()
            week = db.query(Checkin).filter(Checkin.vitals_recorded_by == d.id, Checkin.vitals_recorded_at >= week_start).count()
        elif d.role.value == "receptionist":
            total = db.query(Checkin).filter(Checkin.created_by == d.id).count()
            today = db.query(Checkin).filter(Checkin.created_by == d.id, Checkin.created_at >= today_start).count()
            week = db.query(Checkin).filter(Checkin.created_by == d.id, Checkin.created_at >= week_start).count()
        else:
            total = db.query(Consultation).filter(
                Consultation.doctor_id == d.id,
                Consultation.token_number != None,
                Consultation.is_voided == False
            ).count()
            today = db.query(Consultation).filter(
                Consultation.doctor_id == d.id,
                Consultation.token_number != None,
                Consultation.is_voided == False,
                Consultation.created_at >= today_start
            ).count()
            week = db.query(Consultation).filter(
                Consultation.doctor_id == d.id,
                Consultation.token_number != None,
                Consultation.is_voided == False,
                Consultation.created_at >= week_start
            ).count()
        result.append({
            "id": d.id,
            "name": d.name,
            "title": d.title,
            "email": d.email,
            "phone": d.phone,
            "specialization": d.specialization,
            "registration_number": d.registration_number or "",
            "is_active": d.is_active,
            "role": d.role.value,
            "is_hiv_authorized": d.is_hiv_authorized,
            "consultation_fee": d.consultation_fee,
            "professional_fee_per_admission": d.professional_fee_per_admission,
            "consultations_today": today,
            "consultations_week": week,
            "consultations_total": total
        })
    return result

@router.patch("/doctors/{doctor_id}/toggle-active")
def toggle_doctor_active(
    doctor_id: int,
    confirm: bool = False,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin", "super_admin"))
):

    doctor_query = db.query(Doctor).filter(Doctor.id == doctor_id)
    if current_doctor.role.value != "super_admin":
        doctor_query = doctor_query.filter(Doctor.hospital_id == current_doctor.hospital_id)
    doctor = doctor_query.first()

    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found")

    # Prevent deactivating yourself
    if doctor.id == current_doctor.id:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account")

    # An admin cannot deactivate an admin account. If the main doctor leaves, the super admin creates a new
    # admin and deactivates the old one.
    if current_doctor.role.value == "admin" and doctor.role.value == "admin":
        raise HTTPException(status_code=403, detail="Cannot deactivate an admin account")

    if not doctor.is_active:  # this call would REACTIVATE: the plan limits apply again
        from app.utils.plan_gate import check_capacity
        check_capacity(db, db.query(Hospital).filter(Hospital.id == doctor.hospital_id).first(), doctor.role.value, exclude_id=doctor.id)

    _warnings = []
    if doctor.is_active:  # this call would DEACTIVATE
        from app.models.portal import Appointment, AppointmentStatus
        from app.models.checkin import Checkin
        from app.models.doctor_slot import DoctorSlot
        _today = ist_today()
        _open_appts = db.query(Appointment).filter(
            Appointment.doctor_id == doctor.id,
            Appointment.status.in_([AppointmentStatus.booked, AppointmentStatus.confirmed, AppointmentStatus.pending_review]),
            Appointment.requested_time >= datetime.combine(_today, datetime.min.time()),
        ).count()
        _waiting = db.query(Checkin).filter(
            Checkin.doctor_id == doctor.id, Checkin.visit_date == _today,
            Checkin.is_finalized == False,  # noqa: E712
        ).count()
        if _open_appts:
            _warnings.append(f"{_open_appts} upcoming online appointment(s)")
        if _waiting:
            _warnings.append(f"{_waiting} patient(s) in today's queue")
        if doctor.role.value in ("lab", "pharmacy", "nurse"):
            _others = db.query(Doctor).filter(
                Doctor.hospital_id == doctor.hospital_id, Doctor.role == doctor.role,
                Doctor.is_active == True, Doctor.id != doctor.id,  # noqa: E712
            ).count()
            if _others == 0:
                _warnings.append(f"this is the only active {doctor.role.value} user")
        if _warnings and not confirm:
            raise HTTPException(
                status_code=409,
                detail={"message": "Deactivating this account affects: " + "; ".join(_warnings) + ". Confirm to continue.", "needs_confirm": True},
            )
        # Free their unbooked future slots so patients can't book a deactivated doctor.
        if doctor.role.value == "doctor":
            db.query(DoctorSlot).filter(
                DoctorSlot.doctor_id == doctor.id,
                DoctorSlot.slot_date >= _today, DoctorSlot.booked_count == 0,
            ).delete(synchronize_session=False)

    doctor.is_active = not doctor.is_active
    db.commit()

    log_action(
        db, current_doctor,
        action="account_activated" if doctor.is_active else "account_deactivated",
        target_type="doctor",
        target_id=doctor.id,
        target_label=f"{doctor.title} {doctor.name}",
        details=("Confirmed despite: " + "; ".join(_warnings)) if (_warnings and not doctor.is_active) else None
    )

    return {"id": doctor.id, "is_active": doctor.is_active}


@router.patch("/doctors/{doctor_id}/toggle-hiv-authorized")
def toggle_hiv_authorized(
    doctor_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("admin", "super_admin"))
):
    """Explicit, per-person grant — tighter than the general 'lab' role
    for HIV result access (Phase 6 item 21)."""

    doctor_query = db.query(Doctor).filter(Doctor.id == doctor_id)
    if current_doctor.role.value != "super_admin":
        doctor_query = doctor_query.filter(Doctor.hospital_id == current_doctor.hospital_id)
    doctor = doctor_query.first()
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found")
    if doctor.role.value != "lab":
        raise HTTPException(status_code=400, detail="Only lab-role staff can be granted HIV authorization")

    doctor.is_hiv_authorized = not doctor.is_hiv_authorized
    db.commit()

    log_action(
        db, current_doctor,
        action="hiv_authorization_granted" if doctor.is_hiv_authorized else "hiv_authorization_revoked",
        target_type="doctor", target_id=doctor.id, target_label=f"{doctor.title} {doctor.name}"
    )
    return {"id": doctor.id, "is_hiv_authorized": doctor.is_hiv_authorized}


class CreateSuperAdminBody(SafeTextModel):
    name: str
    email: str
    phone: str
    password: str


@router.post("/create-superadmin", status_code=201)
@limiter.limit("5/minute")
def create_superadmin(
    request: Request,
    body: CreateSuperAdminBody,
    x_super_admin_key: str = Header(default=""),
    db: Session = Depends(get_db),
):
    # Password comes in the JSON body, never the URL, so it stays out of
    # proxy and platform access logs.
    ip = client_ip(request)
    expected = settings.SUPER_ADMIN_KEY
    if not expected:
        # No key configured on the server: this route does not exist.
        raise HTTPException(status_code=404, detail="Not found")
    if not hmac.compare_digest((x_super_admin_key or "").encode("utf-8"), expected.encode("utf-8")):
        log_action(db, None, action="create_superadmin_failed", target_type="doctor",
                   details=f"ip={ip}; reason=bad_key", hospital_id=None)
        raise HTTPException(status_code=403, detail="Invalid super admin key")
    name = body.name.strip()
    email = body.email.lower().strip()
    phone = body.phone.strip()
    password = body.password
    validate_fields(name, email, phone)
    if len(password) < 10:
        raise HTTPException(status_code=400, detail="Password must be at least 10 characters")
    check_password_strength(password, email, name)
    existing = db.query(Doctor).filter(Doctor.email == email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    superadmin = Doctor(
        title="",
        name=name,
        email=email,
        phone=phone,
        specialization="",
        clinic_name="",
        hashed_password=hash_password(password),
        role=UserRole.super_admin,
        hospital_id=None,
        is_active=True
    )
    db.add(superadmin)
    db.commit()
    db.refresh(superadmin)
    log_action(db, None, action="create_superadmin", target_type="doctor", target_id=superadmin.id,
               target_label=superadmin.email, details=f"ip={ip}; account starts without 2FA and must enrol with a one-time code",
               hospital_id=None)
    return {
        "id": superadmin.id,
        "name": superadmin.name,
        "email": superadmin.email,
        "role": superadmin.role.value,
        # The new account cannot sign in until it enrols 2FA with a one-time code made for it by this script:
        "next_step": "python scripts/issue_totp_enrolment_code.py " + superadmin.email,
    }

@router.get("/hospitals-list")
def list_hospitals_jwt(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value != "super_admin":
        raise HTTPException(status_code=403, detail="Not authorized")
    
    hospitals = db.query(Hospital).all()
    return [
        {
            "id": h.id,
            "name": h.name,
            "hospital_code": h.hospital_code,
            "hospital_type": h.hospital_type,
            "billing_enabled": h.billing_enabled,
            "facility_type": h.facility_type,
            "city": h.city,
            "state": h.state,
            "is_active": h.is_active,
            **serialize_billing_block(db, h),
        }
        for h in hospitals
    ]




















@router.patch("/hospitals/{hospital_id}/toggle-billing")
def toggle_hospital_billing(
    hospital_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):

    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    hospital.billing_enabled = not hospital.billing_enabled
    db.commit()

    log_action(
        db, current_doctor,
        action="billing_enabled_toggled",
        target_type="hospital",
        target_id=hospital.id,
        target_label=hospital.name,
        details=f"Billing {'enabled' if hospital.billing_enabled else 'disabled'}",
        hospital_id=hospital.id
    )

    return {"id": hospital.id, "billing_enabled": hospital.billing_enabled}





@router.get("/hospitals/{hospital_id}/live-load")
def hospital_live_load(
    hospital_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):
    """What would be cut off if this hospital were deactivated right now."""
    admitted = db.query(func.count(Admission.id)).filter(
        Admission.hospital_id == hospital_id, Admission.status == "admitted"
    ).scalar() or 0
    opd_today = db.query(func.count(Checkin.id)).filter(
        Checkin.hospital_id == hospital_id, Checkin.visit_date == ist_today()
    ).scalar() or 0
    return {"admitted_patients": admitted, "opd_checkins_today": opd_today}


@router.patch("/hospitals/{hospital_id}/toggle-active")
def toggle_hospital_active(
    hospital_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):

    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    was_active = hospital.is_active
    if not was_active:
        from app.utils.hospital_status import plan_phase
        if plan_phase(hospital) == "ended":
            raise HTTPException(status_code=400, detail="This plan has ended. Renew or change the plan first, then activate.")
    hospital.is_active = not hospital.is_active
    hospital.deactivation_reason = None if hospital.is_active else "manual"
    hospital.deactivated_at = None if hospital.is_active else now_ist_naive()

    db.commit()

    log_action(
        db, current_doctor,
        action="hospital_activated" if hospital.is_active else "hospital_deactivated",
        target_type="hospital",
        target_id=hospital.id,
        target_label=hospital.name,
        hospital_id=hospital.id
    )

    return {"id": hospital.id, "is_active": hospital.is_active}


class CreateAdminIn(SafeTextModel):
    hospital_id: int
    name: str = Field(max_length=100)
    email: str = Field(max_length=150)
    phone: str = Field(max_length=20)
    specialization: str = Field(default="Hospital Admin", max_length=100)
    title: str = Field(default="Dr.", max_length=20)


@router.post("/create-admin-jwt", status_code=201)
def create_admin_jwt(
    body: CreateAdminIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):

    # Personal data comes in the JSON body, never the URL, so it stays out of access logs.
    hospital_id = body.hospital_id
    name = body.name.strip()
    email = body.email.strip()
    phone = body.phone.strip()
    specialization = body.specialization.strip() or "Hospital Admin"
    title = body.title

    validate_fields(name, email, phone)

    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    email = email.lower().strip()
    existing = db.query(Doctor).filter(Doctor.email == email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    if not hospital.is_active:
        raise HTTPException(status_code=400, detail="This hospital is deactivated — activate it before adding an admin")
    from app.utils.plan_gate import check_can_add_account
    check_can_add_account(db, hospital, "admin", "super_admin")  # one admin; counts as doctor 1
    if db.query(Doctor).filter(Doctor.hospital_id == hospital_id, Doctor.phone == phone).first():
        raise HTTPException(status_code=400, detail="Another account at this hospital already uses that phone number")

    temp_password = generate_temp_password()
    admin = Doctor(
        title=title, name=name, email=email, phone=phone,
        specialization=specialization, clinic_name=hospital.name,
        hashed_password=hash_password(temp_password),
        must_change_password=True,
        temp_password_expires_at=temp_password_expiry(),
        role=UserRole.admin, hospital_id=hospital_id, is_active=True, is_main_doctor=True
    )
    db.add(admin)
    db.flush()
    queue_staff_account_messages(db, admin, hospital, temp_password, creator=current_doctor, hospital_admin=True)  # password message: super admin only
    db.commit()
    db.refresh(admin)

    log_action(
        db, current_doctor,
        action="account_created",
        target_type="doctor",
        target_id=admin.id,
        target_label=f"{admin.title} {admin.name}",
        details=f"Created as admin in {hospital.name}",
        hospital_id=hospital_id
    )

    return {"id": admin.id, "name": admin.name, "email": admin.email, "role": admin.role.value, "temporary_password": temp_password}

@router.get("/stats")
def superadmin_stats(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):

    month_start = now_ist_naive().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    active_hospitals = db.query(Hospital).filter(Hospital.is_active == True).all()
    total_hospitals = len(active_hospitals)
    new_hospitals_this_month = db.query(Hospital).filter(
        Hospital.created_at >= month_start
    ).count()

    monthly_revenue = 0  # Step 7: revenue comes from recorded subscription payments

    hospitals_by_tier = {}
    for h in active_hospitals:
        hospitals_by_tier[h.facility_type] = hospitals_by_tier.get(h.facility_type, 0) + 1

    return {
        "total_hospitals": db.query(Hospital).count(),
        "active_hospitals": total_hospitals,
        "new_hospitals_this_month": new_hospitals_this_month,
        "monthly_revenue": monthly_revenue,
        "hospitals_by_tier": hospitals_by_tier,
    }







@router.get("/analytics/platform/bookings-by-hospital")
def platform_bookings_by_hospital(
    range: str = "30d",
    from_date: str = None,
    to_date: str = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):
    """Online vs walk-in consultation counts, per hospital, platform-wide —
    a real number breakdown rather than a single aggregated chart."""

    from app.models.checkin import Checkin

    now = now_ist_naive()
    start, end = _resolve_date_range(range, from_date, to_date, now)
    start_date, end_date = start.date(), end.date()

    rows = (
        db.query(Checkin.hospital_id, Checkin.source, func.count(Checkin.id))
        .filter(Checkin.visit_date >= start_date, Checkin.visit_date < end_date)
        .group_by(Checkin.hospital_id, Checkin.source)
        .all()
    )
    by_hospital = {}
    for hid, source, count in rows:
        by_hospital.setdefault(hid, {"online": 0, "walk_in": 0})[source] = count

    hospitals_by_id = {h.id: h.name for h in db.query(Hospital).filter(Hospital.id.in_(by_hospital.keys())).all()}
    results = [
        {
            "hospital_id": hid,
            "hospital_name": hospitals_by_id.get(hid, "(unknown)"),
            "online": vals.get("online", 0),
            "walk_in": vals.get("walk_in", 0),
            "total": vals.get("online", 0) + vals.get("walk_in", 0),
        }
        for hid, vals in by_hospital.items()
    ]
    results.sort(key=lambda r: -r["total"])

    return {
        "range": range,
        "range_start": start_date.strftime("%Y-%m-%d"),
        "range_end": (end_date - timedelta(days=1)).strftime("%Y-%m-%d"),
        "hospitals": results,
    }


@router.get("/analytics/platform/patients-usage")
def platform_patients_usage_analytics(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):
    """Phase 1 — Patient & usage metrics, platform-wide, as plain totals
    (no trend charts — see chat). Average consultation duration is
    deliberately NOT included: Consultation only stores created_at, no
    start/confirm timestamp pair exists to compute a duration from. Will be
    added once that's tracked (needed for usage-based hospital billing)."""

    total_patients = db.query(func.count(Patient.id)).scalar() or 0
    portal_activated = db.query(func.count(func.distinct(PatientProfileLink.patient_id))).scalar() or 0
    total_consultations = db.query(func.count(Consultation.id)).filter(
        Consultation.token_number != None, Consultation.is_voided == False
    ).scalar() or 0
    total_admissions = db.query(func.count(Admission.id)).scalar() or 0
    online_count = db.query(func.count(Checkin.id)).filter(Checkin.source == "online").scalar() or 0
    walkin_count = db.query(func.count(Checkin.id)).filter(Checkin.source == "walk_in").scalar() or 0

    return {
        "total_patients": total_patients,
        "portal_activated_patients": portal_activated,
        "portal_adoption_rate": round((portal_activated / total_patients) * 100, 1) if total_patients else 0,
        "total_opd_consultations": total_consultations,
        "total_ipd_admissions": total_admissions,
        "online_bookings": online_count,
        "walk_in_registrations": walkin_count,
        "average_consultation_duration": None,
    }



@router.patch("/hospital/{hospital_id}/details")
def update_hospital(
    hospital_id: int,
    name: str,
    city: str,
    state: str,
    address: str = "",
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):

    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    from app.utils.text_safety import ensure_safe_text_or_400
    ensure_safe_text_or_400(name, "Hospital name")
    ensure_safe_text_or_400(city, "City")
    ensure_safe_text_or_400(state, "State")
    ensure_safe_text_or_400(address, "Address", multiline=True)

    hospital.name = name
    hospital.city = city
    hospital.state = state
    hospital.address = address
    db.commit()

    log_action(
        db, current_doctor,
        action="hospital_updated",
        target_type="hospital",
        target_id=hospital.id,
        target_label=hospital.name,
        hospital_id=hospital.id
    )
    return {"id": hospital.id, "name": hospital.name, "city": hospital.city, "state": hospital.state, "address": hospital.address}

class UpdateAccountIn(SafeTextModel):
    name: str = Field(max_length=100)
    email: str = Field(max_length=150)
    phone: str = Field(max_length=20)
    title: Optional[str] = Field(default=None, max_length=20)
    specialization: str = Field(default="", max_length=100)
    room_number: str = Field(default="", max_length=30)
    consultation_fee: Optional[float] = Field(default=None, ge=0, le=1000000)
    professional_fee_per_admission: Optional[float] = Field(default=None, ge=0, le=10000000)
    role: Optional[str] = Field(default=None, max_length=20)
    phone_change_id: Optional[int] = None  # from /phone-change/verify, needed only when the number changes


@router.patch("/accounts/{doctor_id}")
def update_account(
    doctor_id: int,
    body: UpdateAccountIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("super_admin", "admin"))
):
    name = body.name.strip()
    email = body.email.strip()
    phone = body.phone.strip()
    title = body.title
    specialization = body.specialization.strip()
    room_number = body.room_number
    consultation_fee = body.consultation_fee
    professional_fee_per_admission = body.professional_fee_per_admission
    role = body.role

    query = db.query(Doctor).filter(Doctor.id == doctor_id)
    if current_doctor.role.value == "admin":
        query = query.filter(Doctor.hospital_id == current_doctor.hospital_id)

    account = query.first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    if role is not None:   # nobody can change a role; create a new account instead
        raise HTTPException(status_code=400, detail="Roles cannot be changed. Create a new account for the new role.")

    if account.role.value == "super_admin" and account.id != current_doctor.id:
        raise HTTPException(status_code=403, detail="Not authorized for this action")
    if title and title not in ("Dr.", "Mr.", "Ms."):
        raise HTTPException(status_code=400, detail="Designation must be Dr., Mr. or Ms.")
    if normalize_phone(phone) != normalize_phone(account.phone or ""):
        phone_change_svc.require_verified(db, current_doctor, "staff", account.id, phone, body.phone_change_id)
    email = email.lower().strip()
    existing = db.query(Doctor).filter(Doctor.email == email, Doctor.id != doctor_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    account.name = name
    account.email = email
    account.phone = phone
    if title and not (account.role.value == "doctor" or (account.role.value == "admin" and account.is_main_doctor)):
        account.title = title  # doctors keep Dr.
    if specialization:
        account.specialization = specialization
    if room_number is not None:
        account.room_number = room_number or None
    if consultation_fee is not None:
        account.consultation_fee = consultation_fee
    if professional_fee_per_admission is not None:
        account.professional_fee_per_admission = professional_fee_per_admission
    db.commit()

    log_action(
        db, current_doctor,
        action="account_updated",
        target_type="doctor",
        target_id=account.id,
        target_label=f"{account.title} {account.name}",
        hospital_id=account.hospital_id
    )
    return {"id": account.id, "name": account.name, "email": account.email, "phone": account.phone}

@router.patch("/accounts/{doctor_id}/toggle-active")
def toggle_account_active(
    doctor_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):

    account = db.query(Doctor).filter(
        Doctor.id == doctor_id,
        Doctor.role.in_([UserRole.admin])
    ).first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    account.is_active = not account.is_active
    db.commit()

    log_action(
        db, current_doctor,
        action="account_activated" if account.is_active else "account_deactivated",
        target_type="doctor",
        target_id=account.id,
        target_label=f"{account.title} {account.name}",
        hospital_id=account.hospital_id
    )
    return {"id": account.id, "is_active": account.is_active}

@router.post("/accounts/{doctor_id}/reset-password")
def reset_account_password(
    doctor_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):

    account = db.query(Doctor).filter(Doctor.id == doctor_id).first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    new_password = generate_temp_password()

    account.hashed_password = hash_password(new_password)
    account.must_change_password = True
    account.temp_password_expires_at = temp_password_expiry()
    wipe_secrets_for_recipient(db, recipient_kind="staff", recipient_id=account.id)
    account.password_changed_at = datetime.utcnow()  # signs out every existing session
    account.failed_login_attempts = 0
    account.locked_until = None
    db.commit()

    log_action(
        db, current_doctor,
        action="password_reset",
        target_type="doctor",
        target_id=account.id,
        target_label=f"{account.title} {account.name}",
        hospital_id=account.hospital_id
    )
    return {"id": account.id, "new_password": new_password}

def _resolve_date_range(range_key: str, from_date: str, to_date: str, now):
    """Shared range resolver for hospital-wise drill-down analytics —
    today/7d/30d/custom rather than one hardcoded window per metric."""
    if range_key == "today":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
    elif range_key == "7d":
        end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        start = end - timedelta(days=7)
    elif range_key == "30d":
        end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        start = end - timedelta(days=30)
    elif range_key == "custom":
        if not from_date or not to_date:
            raise HTTPException(status_code=400, detail="from_date and to_date are required for range=custom")
        try:
            start = datetime.strptime(from_date, "%Y-%m-%d")
            end = datetime.strptime(to_date, "%Y-%m-%d") + timedelta(days=1)
        except ValueError:
            raise HTTPException(status_code=400, detail="from_date/to_date must be YYYY-MM-DD")
    else:
        raise HTTPException(status_code=400, detail="range must be one of: today, 7d, 30d, custom")
    return start, end


@router.get("/analytics/hospital/{hospital_id}/staff-patients")
def hospital_staff_patients_analytics(
    hospital_id: int,
    range: str = "30d",
    from_date: str = None,
    to_date: str = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):
    """Phase 2 — Staff + Patients volume/patterns for one hospital's
    Analytics tab. Weekly pattern is all-time (not range-scoped) — a
    day-of-week pattern over just 7-30 days isn't a meaningful signal."""

    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    now = now_ist_naive()
    start, end = _resolve_date_range(range, from_date, to_date, now)

    # ── Staff by role ──
    staff_rows = (
        db.query(Doctor.role, func.count(Doctor.id))
        .filter(Doctor.hospital_id == hospital_id, Doctor.is_active == True)
        .group_by(Doctor.role)
        .all()
    )
    staff_by_role = {}
    for role, count in staff_rows:
        key = "admin" if role.value in ("admin",) else role.value
        staff_by_role[key] = staff_by_role.get(key, 0) + count
    total_staff = sum(staff_by_role.values())

    # ── Patients — totals & portal adoption (all-time) ──
    total_patients = db.query(func.count(Patient.id)).filter(Patient.hospital_id == hospital_id).scalar() or 0
    portal_activated = (
        db.query(func.count(func.distinct(PatientProfileLink.patient_id)))
        .join(Patient, Patient.id == PatientProfileLink.patient_id)
        .filter(Patient.hospital_id == hospital_id)
        .scalar() or 0
    )

    # ── Patients per day trend (range-scoped, DB-grouped, zero-filled) ──
    day_rows = (
        db.query(func.date_trunc("day", Patient.created_at).label("day"), func.count(Patient.id))
        .filter(Patient.hospital_id == hospital_id, Patient.created_at >= start, Patient.created_at < end)
        .group_by("day")
        .all()
    )
    day_counts = {r[0].strftime("%Y-%m-%d"): r[1] for r in day_rows if r[0] is not None}
    patients_per_day = []
    cursor = start
    while cursor < end:
        label = cursor.strftime("%Y-%m-%d")
        patients_per_day.append({"date": label, "count": day_counts.get(label, 0)})
        cursor += timedelta(days=1)

    # ── Weekly pattern (all-time, day-of-week aggregate) ──
    dow_rows = (
        db.query(func.extract("dow", Patient.created_at).label("dow"), func.count(Patient.id))
        .filter(Patient.hospital_id == hospital_id)
        .group_by("dow")
        .all()
    )
    # Postgres dow: 0=Sunday..6=Saturday — remap to Mon..Sun for display
    dow_counts = {int(r[0]): r[1] for r in dow_rows if r[0] is not None}
    weekly_pattern = [
        {"day": label, "count": dow_counts.get(pg_dow, 0)}
        for label, pg_dow in [("Mon", 1), ("Tue", 2), ("Wed", 3), ("Thu", 4), ("Fri", 5), ("Sat", 6), ("Sun", 0)]
    ]

    return {
        "hospital_id": hospital_id,
        "hospital_name": hospital.name,
        "range": range,
        "range_start": start.strftime("%Y-%m-%d"),
        "range_end": (end - timedelta(days=1)).strftime("%Y-%m-%d"),
        "total_staff": total_staff,
        "staff_by_role": staff_by_role,
        "total_patients": total_patients,
        "portal_activated_patients": portal_activated,
        "portal_adoption_rate": round((portal_activated / total_patients) * 100, 1) if total_patients else 0,
        "patients_per_day": patients_per_day,
        "weekly_pattern": weekly_pattern,
    }


@router.get("/analytics/hospital/{hospital_id}/booking-behavior")
def hospital_booking_behavior_analytics(
    hospital_id: int,
    range: str = "30d",
    from_date: str = None,
    to_date: str = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):
    """Phase 2 — Booking behavior for one hospital: online vs walk-in
    ratio, and no-show rate on online bookings. No-show rate denominator is
    completed + no_show only — a cancelled booking is a different outcome,
    not a no-show, so it's excluded rather than silently counted either way."""

    from app.models.checkin import Checkin
    from app.models.portal import Appointment, AppointmentStatus

    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    now = now_ist_naive()
    start, end = _resolve_date_range(range, from_date, to_date, now)
    start_date, end_date = start.date(), end.date()

    # ── Online vs walk-in ratio ──
    source_rows = (
        db.query(Checkin.source, func.count(Checkin.id))
        .filter(Checkin.hospital_id == hospital_id, Checkin.visit_date >= start_date, Checkin.visit_date < end_date)
        .group_by(Checkin.source)
        .all()
    )
    source_counts = {s: c for s, c in source_rows}
    online_checkins = source_counts.get("online", 0)
    walkin_checkins = source_counts.get("walk_in", 0)
    total_checkins = online_checkins + walkin_checkins

    # ── No-show rate on online bookings ──
    # Nothing ever writes AppointmentStatus.no_show. A no-show is recorded by
    # detect_no_shows as no_show_detected_at (status stays "confirmed", later
    # "cancelled" when the 72h window expires). So: a no-show = detected and
    # never completed; resolved = completed + no-show.
    from sqlalchemy import or_, and_
    _is_no_show = and_(Appointment.no_show_detected_at.isnot(None), Appointment.status != AppointmentStatus.completed)
    resolved_appointments = (
        db.query(func.count(Appointment.id))
        .filter(
            Appointment.hospital_id == hospital_id,
            Appointment.requested_time >= start,
            Appointment.requested_time < end,
            or_(Appointment.status == AppointmentStatus.completed, _is_no_show),
        )
        .scalar() or 0
    )
    no_show_count = (
        db.query(func.count(Appointment.id))
        .filter(
            Appointment.hospital_id == hospital_id,
            Appointment.requested_time >= start,
            Appointment.requested_time < end,
            _is_no_show,
        )
        .scalar() or 0
    )
    no_show_rate = round((no_show_count / resolved_appointments) * 100, 1) if resolved_appointments else 0

    return {
        "hospital_id": hospital_id,
        "range": range,
        "range_start": start_date.strftime("%Y-%m-%d"),
        "range_end": (end_date - timedelta(days=1)).strftime("%Y-%m-%d"),
        "online_checkins": online_checkins,
        "walkin_checkins": walkin_checkins,
        "total_checkins": total_checkins,
        "online_ratio": round((online_checkins / total_checkins) * 100, 1) if total_checkins else 0,
        "resolved_online_appointments": resolved_appointments,
        "no_show_count": no_show_count,
        "no_show_rate": no_show_rate,
    }


@router.get("/analytics/hospital/{hospital_id}/clinical-volume")
def hospital_clinical_volume_analytics(
    hospital_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):
    """Phase 2 — Clinical volume for one hospital: live bed occupancy only.
    OPD/IPD trend charts and the module-usage breakdown were removed per
    request. Average consultation duration will be added once start/confirm
    timestamps exist (needed for usage-based hospital billing). Bed
    occupancy is a live snapshot, not range-scoped — 'currently admitted /
    total beds' doesn't have a meaningful range dimension."""

    from app.models.admission_ward_type import AdmissionWardType

    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    total_beds = db.query(func.sum(AdmissionWardType.total_beds)).filter(
        AdmissionWardType.hospital_id == hospital_id
    ).scalar() or 0
    occupied_beds = db.query(func.count(Admission.id)).filter(
        Admission.hospital_id == hospital_id, Admission.status == "admitted"
    ).scalar() or 0
    occupancy_rate = round((occupied_beds / total_beds) * 100, 1) if total_beds else 0

    return {
        "hospital_id": hospital_id,
        "total_beds": total_beds,
        "occupied_beds": occupied_beds,
        "occupancy_rate": occupancy_rate,
    }






@router.get("/hospital/{hospital_id}")
def hospital_detail(
    hospital_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_super_admin)
):

    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")

    admins = db.query(Doctor).filter(
        Doctor.hospital_id == hospital_id,
        Doctor.role.in_([UserRole.admin])
    ).all()

    doctors = db.query(Doctor).filter(
        Doctor.hospital_id == hospital_id,
        Doctor.role.in_([UserRole.doctor, UserRole.admin])
    ).all()

    return {
        "id": hospital.id,
        "name": hospital.name,
        "city": hospital.city,
        "state": hospital.state,
        "address": hospital.address,
        "hospital_code": hospital.hospital_code,
        "hospital_type": hospital.hospital_type,
        "billing_enabled": hospital.billing_enabled,
        "facility_type": hospital.facility_type,
        "is_active": hospital.is_active,
        "created_at": hospital.created_at.isoformat(),
        **serialize_billing_block(db, hospital),
        "admins": [
            {
                "id": a.id,
                "name": f"{a.title} {a.name}",
                "email": a.email,
                "phone": a.phone,
                "role": a.role.value,
                "is_active": a.is_active
            }
            for a in admins
        ],
        "doctors": [
            {
                "id": d.id,
                "name": f"{d.title} {d.name}",
                "specialization": d.specialization,
                "is_active": d.is_active
            }
            for d in doctors
        ],
        "doctor_count": len(doctors),
        "monthly_revenue": 0
    }