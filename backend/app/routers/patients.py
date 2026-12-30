from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from sqlalchemy.exc import IntegrityError
from typing import List, Optional
from datetime import date, datetime, timedelta
import json
import random
from app.database import get_db
from app.models.patient import Patient
from app.models.consultation import Consultation
from app.models.doctor import Doctor, UserRole
from app.models.hospital import Hospital
from app.models.checkin import Checkin
from app.models.test_catalog import TestCatalogItem
from app.models.test_order import TestOrder
from app.models.checkin import Checkin
import os
from app.schemas.patient import PatientCreate, PatientOut, PatientSummary, CheckinCreate, CheckinOut, DoctorLite, NurseNoteCreate, PaymentMethodIn, PatientMergeIn, ReasonIn
from sqlalchemy import or_
from app.utils.auth import get_current_doctor, ist_today, ist_day_bounds
from app.utils.roles import require_roles, effective_role
from app.utils.phone import normalize_phone
from app.services import phone_change as phone_change_svc
from app.utils.timezone import now_ist_naive
from app.utils.audit import log_action, log_record_access
from app.models.attendance import AttendanceRecord
from app.utils.order_lifecycle import is_order_expired
from app.models.medicine_order import MedicineOrder
from app.models.opd_charge import OpdCharge
from app.models.admission import Admission
from app.models.admission_deposit import AdmissionDepositTopupRequest
from app.models.refund import Refund
from app.models.opd_referral import OpdReferral
from app.models.admission_referral import AdmissionReferral
from app.models.invoice import Invoice
from app.models.feedback import VisitFeedback
from app.models.patient_merge_request import PatientMergeRequest
from app.models.portal import PatientProfileLink, InviteStatus
from app.schemas.patient import MergeRequestIn, MergeConfirmIn, PatientAllergyIn
from app.models.patient_allergy import PatientAllergy
from app.models.credit_debit_note import CreditDebitNote
from app.models.cross_hospital_referral import CrossHospitalReferral
from app.models.radiology_order import RadiologyOrder

router = APIRouter(prefix="/patients", tags=["patients"])


FRONT_DESK_ROLES = ("receptionist", "admin")
CLINICAL_FRONT_ROLES = ("receptionist", "admin", "doctor", "nurse", "assistant")


def _require_roles(current_doctor: Doctor, roles) -> None:
    if current_doctor.role.value not in roles:
        raise HTTPException(status_code=403, detail="Not authorized for this action")


@router.get("/lookup")
def unified_patient_lookup(
    query: str,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES, "pharmacy"))
):
    """§1 — single reception entry point: search by phone/UID/token and see which
    situations apply to the patient(s) found, instead of hunting across separate screens."""
    q = query.strip()
    if len(q) < 3:
        return []  # one or two characters would match half the hospital

    patients_found = {}

    by_phone_uid = db.query(Patient).filter(
        Patient.hospital_id == current_doctor.hospital_id,
        Patient.merged_into_id.is_(None),
        Patient.is_active == True,
        or_(Patient.phone.like(f"%{q}%"), Patient.patient_uid.ilike(f"%{q}%"))
    ).limit(10).all()
    for p in by_phone_uid:
        patients_found[p.id] = p

    by_token = db.query(Checkin).filter(
        Checkin.hospital_id == current_doctor.hospital_id, Checkin.token_number.ilike(f"%{q}%")
    ).order_by(Checkin.created_at.desc()).limit(5).all()
    for c in by_token:
        p = db.query(Patient).filter(Patient.id == c.patient_id, Patient.merged_into_id.is_(None), Patient.is_active == True).first()
        if p:
            patients_found[p.id] = p

    results = []
    for p in patients_found.values():
        situations = []

        todays_checkin = db.query(Checkin).filter(
            Checkin.patient_id == p.id, Checkin.hospital_id == current_doctor.hospital_id,
            Checkin.visit_date == ist_today()
        ).order_by(Checkin.created_at.desc()).first()
        if todays_checkin and not todays_checkin.is_paid:
            situations.append("pending_opd_payment")

        if db.query(OpdCharge).filter(OpdCharge.patient_id == p.id, OpdCharge.hospital_id == current_doctor.hospital_id, OpdCharge.status == "payment_pending").count():
            situations.append("pending_opd_charges")
        if db.query(TestOrder).filter(TestOrder.patient_id == p.id, TestOrder.hospital_id == current_doctor.hospital_id, TestOrder.status == "payment_pending").count():
            situations.append("pending_test_payment")

        active_admission = db.query(Admission).filter(
            Admission.patient_id == p.id, Admission.hospital_id == current_doctor.hospital_id, Admission.status == "admitted"
        ).first()
        if active_admission:
            situations.append("active_admission")
            if db.query(AdmissionDepositTopupRequest).filter(AdmissionDepositTopupRequest.admission_id == active_admission.id, AdmissionDepositTopupRequest.status == "pending").count():
                situations.append("pending_topup_request")

        if db.query(Refund).filter(Refund.patient_id == p.id, Refund.hospital_id == current_doctor.hospital_id, Refund.status == "pending").count():
            situations.append("refund_settling")

        results.append({
            "id": p.id, "name": p.name, "patient_uid": p.patient_uid, "phone": p.phone,
            "situations": situations,
            "active_admission_token": active_admission.public_token if active_admission else None,
        })

    return results

def generate_patient_uid(db: Session, hospital_id: int, hospital_code: str) -> str:
    import secrets, string
    prefix = hospital_code.replace("-", "")[:4].upper()
    alphabet = string.ascii_uppercase + string.digits
    while True:
        suffix = "".join(secrets.choice(alphabet) for _ in range(6))
        uid = f"{prefix}-{suffix}"
        existing = db.query(Patient).filter(Patient.patient_uid == uid).first()
        if not existing:
            return uid

def generate_url_token(db: Session) -> str:
    import secrets
    while True:
        token = secrets.token_urlsafe(9)
        existing = db.query(Patient).filter(Patient.url_token == token).first()
        if not existing:
            return token

def pick_random_nurse(db: Session, hospital_id: int, doctor_id: int = None):
    present_nurse_ids = [
        r[0] for r in db.query(AttendanceRecord.doctor_id).filter(
            AttendanceRecord.hospital_id == hospital_id,
            AttendanceRecord.date == ist_today(),
            AttendanceRecord.status.in_(["present", "on_break"])
        ).all()
    ]
    if not present_nurse_ids:
        return None

    base_query = db.query(Doctor).filter(
        Doctor.hospital_id == hospital_id,
        Doctor.role.in_([UserRole.nurse, UserRole.assistant]),
        Doctor.is_active == True,
        Doctor.id.in_(present_nurse_ids)
    )

    if doctor_id:
        from app.models.attendance_coverage import AttendanceCoverage
        covering_staff_ids = [
            r[0] for r in db.query(AttendanceRecord.doctor_id).join(
                AttendanceCoverage, AttendanceCoverage.attendance_record_id == AttendanceRecord.id
            ).filter(
                AttendanceRecord.hospital_id == hospital_id,
                AttendanceRecord.date == ist_today(),
                AttendanceRecord.status.in_(["present", "on_break"]),
                AttendanceCoverage.doctor_id == doctor_id
            ).all()
        ]
        if covering_staff_ids:
            covering = base_query.filter(Doctor.id.in_(covering_staff_ids)).all()
            if covering:
                return random.choice(covering)
        # No one has explicitly signed up to cover this doctor — fall back to
        # any present nurse/assistant, same as before coverage existed.

    nurses = base_query.all()
    return random.choice(nurses) if nurses else None

def is_doctor_covered_and_present(db: Session, hospital_id: int, doctor_id: int) -> bool:
    """True if at least one nurse/assistant who is explicitly covering this
    doctor is currently Present/On Break — the same coverage data
    pick_random_nurse consults, but without its fallback-to-any-nurse
    behaviour, since this is used purely as a gate (see checkin_patient's
    walk-in flow and /doctor-coverage-status)."""
    from app.models.attendance_coverage import AttendanceCoverage
    covering_staff_ids = [
        r[0] for r in db.query(AttendanceRecord.doctor_id).join(
            AttendanceCoverage, AttendanceCoverage.attendance_record_id == AttendanceRecord.id
        ).filter(
            AttendanceRecord.hospital_id == hospital_id,
            AttendanceRecord.date == ist_today(),
            AttendanceRecord.status.in_(["present", "on_break"]),
            AttendanceCoverage.doctor_id == doctor_id
        ).all()
    ]
    return len(covering_staff_ids) > 0

@router.post("/", response_model=PatientOut, status_code=201)
def create_patient(
    payload: PatientCreate,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, CLINICAL_FRONT_ROLES)
    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    hospital_code = hospital.hospital_code if hospital else "GEN"

    if not payload.force:
        existing_matches = db.query(Patient).filter(
            Patient.hospital_id == current_doctor.hospital_id,
            Patient.phone == payload.phone
        ).all()
        if existing_matches:
            count = len(existing_matches)
            raise HTTPException(status_code=409, detail={
                "message": (
                    f"{existing_matches[0].name} ({existing_matches[0].patient_uid}) is already registered with this phone number."
                    if count == 1 else
                    f"{count} patients are already registered with this phone number — pick the right one, or create a new record."
                ),
                "existing_patients": [
                    {
                        "id": p.id,
                        "name": p.name,
                        "patient_uid": p.patient_uid,
                        "age": p.age,
                        "gender": p.gender,
                        "phone": p.phone
                    } for p in existing_matches
                ]
            })

    patient = Patient(
        patient_uid=generate_patient_uid(db, current_doctor.hospital_id, hospital_code),
        url_token=generate_url_token(db),
        name=payload.name,
        phone=payload.phone,
        age=_age_from_dob(payload.date_of_birth, payload.age),
        date_of_birth=payload.date_of_birth,
        blood_group=payload.blood_group,
        gender=payload.gender,
        abha_number=payload.abha_number,
        address=payload.address,
        hospital_id=current_doctor.hospital_id,
        created_by=current_doctor.id
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)

    log_action(
        db, current_doctor,
        action="patient_created",
        target_type="patient",
        target_id=patient.id,
        target_label=f"{patient.name} ({patient.patient_uid})"
    )

    _auto_link_portal_profile(db, patient)
    auto_checkin = _auto_complete_matching_appointment(db, patient, current_doctor.hospital_id)
    patient.auto_checked_in_token = auto_checkin.token_number if auto_checkin else None

    return patient


def _auto_complete_matching_appointment(db: Session, patient: Patient, hospital_id: int):
    """If this patient had booked ahead or reserved a queue-from-home slot
    for today at this hospital, generate their real day-of Checkin/token now
    that reception has created their actual Patient record — the same
    conversion the lazy sweep does for already-linked returning patients,
    see utils/portal_checkin.py. Returns the resulting Checkin (so the
    caller can skip the usual walk-in doctor-selection step — this patient's
    doctor was already chosen when they booked online), or None if there
    was no matching booking."""
    from datetime import datetime, timedelta
    from app.models.portal import Appointment, AppointmentStatus, PatientProfileLink
    from app.utils.portal_checkin import convert_appointment_to_checkin

    today_start = datetime.combine(now_ist_naive().date(), datetime.min.time())
    today_end = today_start + timedelta(days=1)

    from app.models.portal import PatientAccount
    from app.utils.phone import normalize_phone
    account = db.query(PatientAccount).filter(PatientAccount.phone == normalize_phone(patient.phone)).first()
    if not account:
        return None

    checkin = None
    for a in db.query(Appointment).filter(
        Appointment.account_id == account.id,
        Appointment.hospital_id == hospital_id,
        Appointment.status.in_([AppointmentStatus.booked, AppointmentStatus.confirmed]),
        Appointment.payment_status == "paid",
        Appointment.requested_time >= today_start,
        Appointment.requested_time < today_end,
    ).all():
        if not a.profile_link_id:
            link = db.query(PatientProfileLink).filter(PatientProfileLink.patient_id == patient.id).first()
            if link:
                a.profile_link_id = link.id
        if not a.arrived_at:
            a.arrived_at = now_ist_naive()
        checkin = convert_appointment_to_checkin(db, a, patient)
    return checkin


def _auto_link_portal_profile(db: Session, patient: Patient) -> None:
    """If this phone number already has a registered Health Portal account,
    link this new hospital record to it automatically — no confirmation
    step right now since there's no messaging channel yet to confirm via.
    Revisit before public launch (shared/family numbers can auto-link)."""
    from app.models.portal import PatientAccount, PatientProfileLink
    from app.utils.phone import normalize_phone

    account = db.query(PatientAccount).filter(PatientAccount.phone == normalize_phone(patient.phone)).first()
    if not account:
        from app.services.whatsapp_flows import ensure_patient_portal_account
        # First-ever registration of this number: portal account + welcome + temporary password messages.
        account = ensure_patient_portal_account(db, patient)
        if not account:
            return
    existing_link = db.query(PatientProfileLink).filter(PatientProfileLink.patient_id == patient.id).first()
    if existing_link:
        return
    db.add(PatientProfileLink(
        account_id=account.id, patient_id=patient.id,
        relation="self", linked_at=now_ist_naive()
    ))
    db.commit()

@router.post("/merge")
def merge_duplicate_patients(
    body: PatientMergeIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor),
):
    """Interim stopgap until ABHA — manually flag two records as the same
    person and merge their clinical history. Requires phone confirmation
    with the patient first (no reliable automatic way to verify identity
    otherwise)."""
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    raise HTTPException(
        status_code=410,
        detail="This one-step merge has been retired. Flag the duplicate for review, confirm by phone, then an admin executes it."
    )
    if not body.phone_confirmed:
        raise HTTPException(status_code=400, detail="Please confirm this with the patient by phone before merging")
    if body.primary_patient_id == body.duplicate_patient_id:
        raise HTTPException(status_code=400, detail="Can't merge a record with itself")

    primary = db.query(Patient).filter(
        Patient.id == body.primary_patient_id, Patient.hospital_id == current_doctor.hospital_id
    ).first()
    duplicate = db.query(Patient).filter(
        Patient.id == body.duplicate_patient_id, Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not primary or not duplicate:
        raise HTTPException(status_code=404, detail="One or both patient records not found at this hospital")
    if primary.merged_into_id or duplicate.merged_into_id:
        raise HTTPException(status_code=400, detail="One of these records has already been merged")

    from app.models.portal import PatientProfileLink
    primary_link = db.query(PatientProfileLink).filter(PatientProfileLink.patient_id == primary.id).first()
    duplicate_link = db.query(PatientProfileLink).filter(PatientProfileLink.patient_id == duplicate.id).first()
    if primary_link and duplicate_link and primary_link.account_id != duplicate_link.account_id:
        raise HTTPException(
            status_code=400,
            detail="Both records are already linked to different portal accounts — this needs manual support review before merging",
        )
    if duplicate_link and not primary_link:
        duplicate_link.patient_id = primary.id

    from app.models.admission import Admission
    from app.models.admission_referral import AdmissionReferral
    from app.models.checkin import Checkin
    from app.models.consultation import Consultation
    from app.models.invoice import Invoice
    from app.models.medicine_order import MedicineOrder
    from app.models.opd_charge import OpdCharge
    from app.models.opd_referral import OpdReferral
    from app.models.refund import Refund
    from app.models.test_order import TestOrder

    for model in (Admission, AdmissionReferral, Checkin, Consultation, Invoice, MedicineOrder, OpdCharge, OpdReferral, Refund, TestOrder):
        db.query(model).filter(model.patient_id == duplicate.id).update({"patient_id": primary.id})

    duplicate.merged_into_id = primary.id
    db.commit()
    return {"message": f"Merged into {primary.name} ({primary.patient_uid})"}


@router.get("/", response_model=List[PatientSummary])
def list_patients(
    search: str = "",
    page: int = 1,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES, "pharmacy"))
):
    page = max(page, 1)
    limit = min(max(limit, 1), 200)
    offset = (page - 1) * limit
    query = db.query(Patient).filter(Patient.hospital_id == current_doctor.hospital_id, Patient.merged_into_id.is_(None), Patient.is_active == True)
    if search:
        query = query.filter(
            Patient.name.ilike(f"%{search}%") |
            Patient.phone.ilike(f"%{search}%") |
            Patient.patient_uid.ilike(f"%{search}%")
        )
    patients = query.order_by(desc(Patient.created_at)).offset(offset).limit(limit).all()

    patient_ids = [p.id for p in patients]

    from app.models.admission import Admission
    admitted_ids = {row[0] for row in db.query(Admission.patient_id).filter(
        Admission.patient_id.in_(patient_ids), Admission.status == "admitted"
    ).all()}

    latest_consult_subq = (
        db.query(
            Consultation.patient_id,
            func.max(Consultation.created_at).label("max_created_at")
        )
        .filter(Consultation.patient_id.in_(patient_ids))
        .group_by(Consultation.patient_id)
        .subquery()
    )
    latest_consults = (
        db.query(Consultation)
        .join(
            latest_consult_subq,
            (Consultation.patient_id == latest_consult_subq.c.patient_id) &
            (Consultation.created_at == latest_consult_subq.c.max_created_at)
        )
        .all()
    )
    consult_map = {c.patient_id: c for c in latest_consults}

    latest_checkin_subq = (
        db.query(
            Checkin.patient_id,
            func.max(Checkin.created_at).label("max_created_at")
        )
        .filter(Checkin.patient_id.in_(patient_ids))
        .group_by(Checkin.patient_id)
        .subquery()
    )
    latest_checkins = (
        db.query(Checkin)
        .join(
            latest_checkin_subq,
            (Checkin.patient_id == latest_checkin_subq.c.patient_id) &
            (Checkin.created_at == latest_checkin_subq.c.max_created_at)
        )
        .all()
    )
    checkin_map = {c.patient_id: c for c in latest_checkins}

    result = []
    for p in patients:
        last_consult = consult_map.get(p.id)
        last_checkin = checkin_map.get(p.id)

        candidates = []
        if last_consult:
            candidates.append((last_consult.created_at, last_consult.token_number))
        if last_checkin:
            candidates.append((last_checkin.created_at, last_checkin.token_number))

        if candidates:
            candidates.sort(key=lambda x: x[0], reverse=True)
            last_visit, last_token = candidates[0]
        else:
            last_visit, last_token = None, None

        checked_in_today = bool(last_checkin and last_checkin.visit_date == ist_today())

        result.append(PatientSummary(
            id=p.id,
            patient_uid=p.patient_uid,
            url_token=p.url_token,
            name=p.name,
            phone=p.phone,
            age=p.age,
            blood_group=p.blood_group,
            gender=p.gender,
            last_visit=last_visit,
            last_token=last_token,
            checked_in_today=checked_in_today,
            currently_admitted=p.id in admitted_ids,
            address=p.address,
        ))
    if result:
        log_record_access(db, current_doctor, "patient_list_viewed", "patient_list", current_doctor.hospital_id, "Patient list")
    return result

@router.get("/hospital-doctors", response_model=List[DoctorLite])
def hospital_doctors(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    from app.models.attendance import AttendanceRecord
    from app.models.attendance_coverage import AttendanceCoverage
    doctors = db.query(Doctor).filter(
        Doctor.hospital_id == current_doctor.hospital_id,
        Doctor.role.in_([UserRole.doctor, UserRole.admin]),
        Doctor.is_active == True
    ).all()

    today_attendance = {
        r.doctor_id: r for r in db.query(AttendanceRecord).filter(
            AttendanceRecord.hospital_id == current_doctor.hospital_id,
            AttendanceRecord.date == ist_today()
        ).all()
    }
    present_ids = {doc_id for doc_id, r in today_attendance.items() if r.status == "present"}

    result = []
    for d in doctors:
        rec = today_attendance.get(d.id)
        result.append(DoctorLite(
            id=d.id, title=d.title, name=d.name, specialization=d.specialization,
            consultation_fee=d.consultation_fee,
            on_duty_today=d.id in present_ids,
            room_number=d.room_number,
            attendance_status=rec.status if rec else "not_marked",
            doctor_location=rec.doctor_location if rec else None
        ))
    return result

@router.get("/doctors-in-room/{room_id}")
def doctors_in_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    from app.models.room import Room
    room = db.query(Room).filter(
        Room.id == room_id,
        Room.hospital_id == current_doctor.hospital_id,
        Room.is_active == True
    ).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    records = db.query(AttendanceRecord).filter(
        AttendanceRecord.hospital_id == current_doctor.hospital_id,
        AttendanceRecord.date == ist_today(),
        AttendanceRecord.room_id == room_id,
        AttendanceRecord.status.in_(["present", "on_break"])
    ).all()
    status_by_doctor = {r.doctor_id: r.status for r in records}
    location_by_doctor = {r.doctor_id: r.doctor_location for r in records}
    if not status_by_doctor:
        return []

    doctors = db.query(Doctor).filter(
        Doctor.id.in_(status_by_doctor.keys()),
        Doctor.hospital_id == current_doctor.hospital_id,
        Doctor.role.in_([UserRole.doctor, UserRole.admin]),
        Doctor.is_active == True
    ).all()

    result = [{
        "id": d.id,
        "title": d.title,
        "name": d.name,
        "specialization": d.specialization,
        "consultation_fee": d.consultation_fee,
        "status": status_by_doctor.get(d.id, "present"),
        "location": location_by_doctor.get(d.id)
    } for d in doctors]
    random.shuffle(result)
    return result

@router.get("/doctor-coverage-status/{doctor_id}")
def doctor_coverage_status(
    doctor_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*FRONT_DESK_ROLES))
):
    """Used by reception's walk-in check-in flow to gate the 'Notify Doctor'
    (straight-to-doctor, no nurse) option — only available when nobody
    covering this doctor is currently present."""
    in_my_hospital = db.query(Doctor.id).filter(
        Doctor.id == doctor_id, Doctor.hospital_id == current_doctor.hospital_id
    ).first()
    if not in_my_hospital:
        raise HTTPException(status_code=404, detail="Doctor not found")
    covered = is_doctor_covered_and_present(db, current_doctor.hospital_id, doctor_id)
    return {"covered": covered}

@router.get("/resolve/{token}")
def resolve_patient_token(
    token: str,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES))
):
    patient = db.query(Patient).filter(
        Patient.url_token == token,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return {"id": patient.id, "url_token": patient.url_token}

@router.get("/{patient_id}/preferred-doctor")
def preferred_doctor(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*FRONT_DESK_ROLES))
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    result = (
        db.query(Consultation.doctor_id, func.count(Consultation.id).label("visit_count"))
        .filter(Consultation.patient_id == patient_id, Consultation.is_voided == False)
        .group_by(Consultation.doctor_id)
        .order_by(desc("visit_count"))
        .first()
    )
    return {"doctor_id": result.doctor_id if result else None}

@router.get("/{patient_id}/checkin-today")
def checkin_today(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES))
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    checkin = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.visit_date == ist_today()
    ).order_by(desc(Checkin.created_at)).first()

    if not checkin:
        return {"exists": False}

    # A doctor sees their own check-in when the patient has several today
    checkin = db.query(Checkin).filter(
        Checkin.patient_id == patient_id, Checkin.visit_date == ist_today(),
        Checkin.doctor_id == current_doctor.id,
    ).order_by(desc(Checkin.created_at)).first() or checkin

    doctor = db.query(Doctor).filter(Doctor.id == checkin.doctor_id).first()

    if checkin.vitals_status == "done" and checkin.vitals_recorded_by:
        attending_nurse = db.query(Doctor).filter(Doctor.id == checkin.vitals_recorded_by).first()
    else:
        attending_nurse = db.query(Doctor).filter(Doctor.id == checkin.nurse_id).first() if checkin.nurse_id else None

    if checkin.post_consult_status == "done" and checkin.post_consult_recorded_by:
        post_consult_nurse = db.query(Doctor).filter(Doctor.id == checkin.post_consult_recorded_by).first()
    else:
        post_consult_nurse = db.query(Doctor).filter(Doctor.id == checkin.nurse_id).first() if checkin.nurse_id else None

    additional_checkins = []
    if checkin.visit_group_id:
        additional_checkins = db.query(Checkin).filter(
            Checkin.visit_group_id == checkin.visit_group_id,
            Checkin.id != checkin.id,
        ).all()
    additional_tokens_out = []
    for ac in additional_checkins:
        ac_doctor = db.query(Doctor).filter(Doctor.id == ac.doctor_id).first()
        additional_tokens_out.append({
            "checkin_id": ac.id,
            "token_number": ac.token_number,
            "doctor_name": f"{ac_doctor.title} {ac_doctor.name}" if ac_doctor else "—",
            "specialization": ac_doctor.specialization if ac_doctor else None,
            "room_number": get_checkin_room(db, ac, current_doctor.hospital_id) if ac_doctor else None,
            "consultation_fee": ac.consultation_fee,
        })

    return {
        "exists": True,
        "checkin_id": checkin.id,
        "token_number": checkin.token_number,
        "patient_name": patient.name,
        "patient_uid": patient.patient_uid,
        "doctor_name": f"{doctor.title} {doctor.name}" if doctor else "—",
        "doctor_specialization": doctor.specialization if doctor else None,
        "doctor_room_number": get_checkin_room(db, checkin, current_doctor.hospital_id) if doctor else None,
        "issue_category": checkin.issue_category,
        "additional_tokens": additional_tokens_out or None,
        "visit_date": checkin.visit_date.isoformat(),
        "checked_in_at": checkin.created_at.isoformat() if checkin.created_at else None,
        "vitals_status": checkin.vitals_status,
        "vitals_data": json.loads(checkin.vitals_data) if checkin.vitals_data else None,
        "nurse_name": f"{attending_nurse.title} {attending_nurse.name}" if attending_nurse else None,
        "post_consult_status": checkin.post_consult_status,
        "post_consult_note": checkin.post_consult_note,
        "post_consult_data": json.loads(checkin.post_consult_data) if checkin.post_consult_data else None,
        "post_consult_nurse_name": f"{post_consult_nurse.title} {post_consult_nurse.name}" if post_consult_nurse else None,
        "checkin_id": checkin.id,
        "consultation_fee": checkin.consultation_fee,
        "test_fee": checkin.test_fee,
        "total_fee": (checkin.consultation_fee or 0),  # tests are billed from lab orders, not Checkin.test_fee
        "is_paid": checkin.is_paid,
        "is_consulted": db.query(Consultation).filter(
            Consultation.token_number == checkin.token_number
        ).first() is not None,
        "is_returned": checkin.is_returned
    }

@router.post("/requeue/{checkin_id}")
def requeue_checkin(
    checkin_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, CLINICAL_FRONT_ROLES)
    checkin = db.query(Checkin).filter(
        Checkin.id == checkin_id,
        Checkin.hospital_id == current_doctor.hospital_id,
        Checkin.visit_date == ist_today()
    ).first()
    if not checkin:
        raise HTTPException(status_code=404, detail="Check-in not found")

    already_consulted = db.query(Consultation).filter(
        Consultation.token_number == checkin.token_number
    ).first() is not None
    if not already_consulted:
        raise HTTPException(status_code=400, detail="This patient hasn't been consulted yet today")

    checkin.is_returned = True
    checkin.returned_at = now_ist_naive()
    db.commit()

    patient = db.query(Patient).filter(Patient.id == checkin.patient_id).first()
    log_action(
        db, current_doctor,
        action="checkin_requeued",
        target_type="checkin",
        target_id=checkin.id,
        target_label=f"{patient.name} ({patient.patient_uid})" if patient else str(checkin.patient_id),
        details=f"Token {checkin.token_number} sent back to Dr. {(db.query(Doctor).filter(Doctor.id == checkin.doctor_id).first() or Doctor()).name or ''} without new payment"
    )
    return {"status": "returned", "token_number": checkin.token_number}


@router.get("/checkins/{checkin_id}/slip")
def get_checkin_slip(
    checkin_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*FRONT_DESK_ROLES))
):
    checkin = db.query(Checkin).filter(
        Checkin.id == checkin_id,
        Checkin.hospital_id == current_doctor.hospital_id
    ).first()
    if not checkin:
        raise HTTPException(status_code=404, detail="Visit not found")

    patient = db.query(Patient).filter(Patient.id == checkin.patient_id).first()
    doctor = db.query(Doctor).filter(Doctor.id == checkin.doctor_id).first()

    if checkin.vitals_status == "done" and checkin.vitals_recorded_by:
        attending_nurse = db.query(Doctor).filter(Doctor.id == checkin.vitals_recorded_by).first()
    else:
        attending_nurse = db.query(Doctor).filter(Doctor.id == checkin.nurse_id).first() if checkin.nurse_id else None

    additional_checkins = []
    if checkin.visit_group_id:
        additional_checkins = db.query(Checkin).filter(
            Checkin.visit_group_id == checkin.visit_group_id,
            Checkin.id != checkin.id,
        ).all()
    additional_tokens_out = []
    for ac in additional_checkins:
        ac_doctor = db.query(Doctor).filter(Doctor.id == ac.doctor_id).first()
        additional_tokens_out.append({
            "checkin_id": ac.id,
            "token_number": ac.token_number,
            "doctor_name": f"{ac_doctor.title} {ac_doctor.name}" if ac_doctor else "—",
            "specialization": ac_doctor.specialization if ac_doctor else None,
            "room_number": get_checkin_room(db, ac, current_doctor.hospital_id) if ac_doctor else None,
        })

    return {
        "token_number": checkin.token_number,
        "patient_name": patient.name if patient else "—",
        "patient_uid": patient.patient_uid if patient else None,
        "doctor_name": f"{doctor.title} {doctor.name}" if doctor else "—",
        "doctor_specialization": doctor.specialization if doctor else None,
        "doctor_room_number": get_checkin_room(db, checkin, current_doctor.hospital_id) if doctor else None,
        "issue_category": checkin.issue_category,
        "additional_tokens": additional_tokens_out or None,
        "visit_date": checkin.visit_date.isoformat(),
        "checked_in_at": checkin.created_at.isoformat() if checkin.created_at else None,
        "nurse_name": f"{attending_nurse.title} {attending_nurse.name}" if attending_nurse else None,
        "checkin_id": checkin.id,
        "total_fee": (checkin.consultation_fee or 0),
        "is_paid": checkin.is_paid
    }

@router.post("/{patient_id}/send-to-nurse")
def send_to_nurse(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, CLINICAL_FRONT_ROLES)
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    _q = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.visit_date == ist_today()
    )
    if effective_role(current_doctor) == "doctor":
        _q = _q.filter(Checkin.doctor_id == current_doctor.id)  # multi-doctor visit: act on MY check-in
    checkin = _q.order_by(desc(Checkin.created_at)).first()
    if not checkin:
        raise HTTPException(status_code=400, detail="No check-in found for today.")

    nurse = pick_random_nurse(db, current_doctor.hospital_id, current_doctor.id)
    if not nurse:
        raise HTTPException(status_code=400, detail="No nurse available at this hospital yet.")

    checkin.nurse_id = nurse.id
    checkin.vitals_status = "pending"
    db.commit()

    log_action(
        db, current_doctor,
        action="sent_to_nurse_vitals",
        target_type="patient",
        target_id=patient.id,
        target_label=f"{patient.name} ({patient.patient_uid})",
        details=f"Assigned to {nurse.title} {nurse.name}"
    )

    return {"nurse_name": f"{nurse.title} {nurse.name}"}

@router.post("/{patient_id}/send-to-nurse-postconsult")
def send_to_nurse_postconsult(
    patient_id: int,
    payload: NurseNoteCreate,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, CLINICAL_FRONT_ROLES)
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    _q = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.visit_date == ist_today()
    )
    if effective_role(current_doctor) == "doctor":
        _q = _q.filter(Checkin.doctor_id == current_doctor.id)
    checkin = _q.order_by(desc(Checkin.created_at)).first()
    if not checkin:
        raise HTTPException(status_code=400, detail="No check-in found for today.")

    nurse = pick_random_nurse(db, current_doctor.hospital_id, current_doctor.id)
    if not nurse:
        raise HTTPException(status_code=400, detail="No nurse available at this hospital yet.")

    checkin.nurse_id = nurse.id
    checkin.post_consult_status = "pending"
    checkin.post_consult_note = payload.note
    db.commit()

    log_action(
        db, current_doctor,
        action="sent_to_nurse_postconsult",
        target_type="patient",
        target_id=patient.id,
        target_label=f"{patient.name} ({patient.patient_uid})",
        details=f"{payload.note} → {nurse.title} {nurse.name}"
    )

    return {"nurse_name": f"{nurse.title} {nurse.name}"}

@router.post("/{patient_id}/refer")
def refer_to_doctor(
    patient_id: int,
    payload: NurseNoteCreate,  # reused: .note carries the referral reason
    to_doctor_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """OPD-level referral to another doctor, same visit — separate from the
    IPD-only AdmissionReferral. Creates its own Checkin for the receiving
    doctor (its own token, its own queue slot) so it flows through the exact
    same queue mechanism everything else does, tagged as a referral.

    Referrals are fee-free: the referral check-in carries consultation_fee=0 and
    is marked paid, because it continues the same paid OPD visit.
    """
    if effective_role(current_doctor) != "doctor":
        raise HTTPException(status_code=403, detail="Only a doctor can refer a patient")

    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    to_doctor = db.query(Doctor).filter(
        Doctor.id == to_doctor_id,
        Doctor.hospital_id == current_doctor.hospital_id,
        Doctor.role == UserRole.doctor
    ).first()
    if not to_doctor:
        raise HTTPException(status_code=404, detail="Receiving doctor not found")
    if to_doctor.id == current_doctor.id:
        raise HTTPException(status_code=400, detail="Can't refer a patient to yourself")

    origin_checkin = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.doctor_id == current_doctor.id,
        Checkin.visit_date == ist_today()
    ).order_by(desc(Checkin.created_at)).first()
    if not origin_checkin:
        raise HTTPException(status_code=400, detail="No check-in found for today under you for this patient.")

    _already_referred = db.query(OpdReferral.id).join(
        Checkin, Checkin.id == OpdReferral.checkin_id
    ).filter(
        OpdReferral.patient_id == patient.id,
        OpdReferral.referred_to_doctor_id == to_doctor.id,
        Checkin.visit_date == ist_today(),
    ).first()
    if _already_referred:
        raise HTTPException(status_code=400, detail="This patient was already referred to that doctor today.")

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    token = generate_token_number(db, current_doctor.hospital_id, hospital.hospital_code)

    # Fee-free referral: continuation of the same paid OPD visit.
    referral_fee = 0

    referral_checkin = Checkin(
        hospital_id=current_doctor.hospital_id,
        patient_id=patient.id,
        token_number=token,
        issue_category=origin_checkin.issue_category,
        doctor_id=to_doctor.id,
        created_by=current_doctor.id,
        visit_date=ist_today(),
        consultation_fee=referral_fee,
        test_fee=0,
        is_paid=True,
        paid_at=now_ist_naive()
    )
    db.add(referral_checkin)
    db.flush()

    # Same visit: share the visit group, and carry the vitals over so the nurse does not repeat them.
    if not origin_checkin.visit_group_id:
        origin_checkin.visit_group_id = origin_checkin.id
    referral_checkin.visit_group_id = origin_checkin.visit_group_id
    if origin_checkin.vitals_status == "done" and origin_checkin.vitals_data:
        referral_checkin.vitals_status = "done"
        referral_checkin.vitals_data = origin_checkin.vitals_data
        referral_checkin.vitals_recorded_by = origin_checkin.vitals_recorded_by
        referral_checkin.vitals_recorded_at = origin_checkin.vitals_recorded_at
    elif origin_checkin.vitals_status in ("pending", "sent_back"):
        referral_checkin.vitals_status = "pending"  # same group, so one set of vitals fans out to both

    referral = OpdReferral(
        hospital_id=current_doctor.hospital_id,
        patient_id=patient.id,
        referring_doctor_id=current_doctor.id,
        referred_to_doctor_id=to_doctor.id,
        checkin_id=referral_checkin.id,
        note=payload.note.strip() or None
    )
    db.add(referral)
    db.commit()

    log_action(
        db, current_doctor,
        action="opd_referral_sent",
        target_type="patient",
        target_id=patient.id,
        target_label=f"{patient.name} ({patient.patient_uid})",
        details=f"Referred to {to_doctor.title} {to_doctor.name}" + (f": {payload.note}" if payload.note else "")
    )

    return {"message": f"Referred to {to_doctor.title} {to_doctor.name}", "token_number": token}

@router.post("/{patient_id}/send-back-vitals")
def send_back_for_vitals(
    patient_id: int,
    payload: NurseNoteCreate,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, CLINICAL_FRONT_ROLES)
    """Mid-consultation recheck request — patient re-enters the SAME nurse
    (checkin.nurse_id is untouched) with priority over fresh vitals-pending
    patients, and the consultation stays open (nothing here confirms it)."""
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    _q = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.visit_date == ist_today()
    )
    if effective_role(current_doctor) == "doctor":
        _q = _q.filter(Checkin.doctor_id == current_doctor.id)
    checkin = _q.order_by(desc(Checkin.created_at)).first()
    if not checkin:
        raise HTTPException(status_code=400, detail="No check-in found for today.")

    note = payload.note.strip()
    if not note:
        raise HTTPException(status_code=400, detail="Say what needs to be rechecked.")

    if not checkin.nurse_id:
        # Pick from nurses covering the doctor this check-in belongs to, and store the
        # nurse's id (this line used to assign the whole nurse object to the id column).
        _nurse = pick_random_nurse(db, current_doctor.hospital_id, checkin.doctor_id)
        checkin.nurse_id = _nurse.id if _nurse else None

    checkin.vitals_status = "sent_back"
    checkin.vitals_recheck_request = note
    db.commit()

    log_action(
        db, current_doctor,
        action="sent_back_for_vitals",
        target_type="patient",
        target_id=patient.id,
        target_label=f"{patient.name} ({patient.patient_uid})",
        details=note
    )

    return {"status": "sent_back"}

@router.get("/hospital-tests")
def get_hospital_tests(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    items = db.query(TestCatalogItem).filter(
        TestCatalogItem.hospital_id == current_doctor.hospital_id,
        TestCatalogItem.is_active == True
    ).order_by(TestCatalogItem.name).all()
    return [
        {"id": t.id, "test_name": t.name, "price": t.fee, "aliases": t.aliases or "", "category": t.category}
        for t in items
    ]

# Must stay registered before /{patient_id} too — same literal-path-vs-int-param gotcha noted above.
@router.get("/hospital-radiology-templates")
def get_hospital_radiology_templates(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    from app.models.radiology_template import RadiologyTemplate
    from app.utils.plan_gate import hospital_has_feature
    from app.config import settings
    if not settings.RADIOLOGY_ENABLED or not hospital_has_feature(db, current_doctor.hospital_id, "radiology"):
        return []
    items = db.query(RadiologyTemplate).filter(
        RadiologyTemplate.hospital_id == current_doctor.hospital_id,
        RadiologyTemplate.is_active == True
    ).order_by(RadiologyTemplate.name).all()
    return [
        {"id": t.id, "study_name": t.name, "study_type": t.study_type, "price": t.fee}
        for t in items
    ]

@router.get("/master-suggestions")
def get_master_suggestions(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Clinic Basic only: the platform master lists, names only, never rates."""
    from app.models.hospital import Hospital
    from app.models.plan import Plan
    from app.models.master_medicine import MasterMedicine
    from app.models.master_test import MasterTest
    plan = db.query(Plan).join(Hospital, Hospital.plan_id == Plan.id).filter(Hospital.id == current_doctor.hospital_id).first()
    medicines = db.query(MasterMedicine).filter(MasterMedicine.is_active == True).order_by(MasterMedicine.generic_name).all()  # noqa: E712
    tests = db.query(MasterTest).filter(MasterTest.is_active == True).order_by(MasterTest.name).all()  # noqa: E712
    return {
        "hide_rates": bool(plan and (plan.facility_type, plan.code) == ("clinic", "basic")),
        "medicines": [{"id": m.id, "name": m.generic_name, "strength": m.strength, "schedule": m.schedule} for m in medicines],
        "tests": [{"id": t.id, "name": t.name, "category": t.category} for t in tests],
    }


@router.get("/hospital-medicines")
def get_hospital_medicines(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    from app.models.hospital_medicine import HospitalMedicine
    items = db.query(HospitalMedicine).filter(
        HospitalMedicine.hospital_id == current_doctor.hospital_id,
        HospitalMedicine.is_active == True
    ).order_by(HospitalMedicine.generic_name).all()
    return [
        {
            "id": m.id,
            "name": m.generic_name,
            "brand_name": m.brand_name,
            "strength": m.strength,
            "schedule": m.schedule,
            "price": m.price,
        }
        for m in items
    ]

@router.get("/{patient_id:int}", response_model=PatientOut)
def get_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES))
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    log_record_access(db, current_doctor, "patient_record_viewed", "patient", patient.id, f"Patient {patient.id}")
    return patient

def _age_from_dob(dob, fallback_age):
    """Whole years from date of birth (IST today); falls back to the typed age."""
    if not dob:
        return fallback_age
    from app.utils.timezone import ist_today
    t = ist_today()
    return max(0, t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day)))


@router.put("/{patient_id}", response_model=PatientOut)
def update_patient(
    patient_id: int,
    payload: PatientCreate,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, CLINICAL_FRONT_ROLES)
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    if effective_role(current_doctor) == "admin":
        raise HTTPException(status_code=403, detail="Hospital admins cannot edit patient details. Switch to Doctor view.")
    if normalize_phone(payload.phone) != normalize_phone(patient.phone or ""):
        phone_change_svc.require_verified(db, current_doctor, "patient", patient.id, payload.phone, payload.phone_change_id)
    _fields = ("name", "phone", "age", "blood_group", "gender", "abha_number", "address")
    _before = {k: getattr(patient, k) for k in _fields}
    patient.name = payload.name
    patient.phone = payload.phone
    patient.age = _age_from_dob(payload.date_of_birth, payload.age)
    patient.date_of_birth = payload.date_of_birth
    patient.blood_group = payload.blood_group
    patient.gender = payload.gender
    patient.abha_number = payload.abha_number
    patient.address = payload.address
    db.commit()
    db.refresh(patient)

    _changes = [f"{k}: {_before[k]!r} -> {getattr(patient, k)!r}" for k in _fields if _before[k] != getattr(patient, k)]
    if _before["phone"] != patient.phone:
        _auto_link_portal_profile(db, patient)

    log_action(
        db, current_doctor,
        action="patient_updated",
        target_type="patient",
        target_id=patient.id,
        target_label=f"{patient.name} ({patient.patient_uid})",
        details="; ".join(_changes)[:1500] or "no field changes"
    )

    return patient

def get_doctor_current_room(db: Session, doctor_id: int, hospital_id: int) -> Optional[str]:
    """The room a doctor is CURRENTLY sitting in, per today's attendance
    record (AttendanceRecord.room_id, set when they mark Present in a
    room) — NOT Doctor.room_number, which is a static field almost no
    doctor has set and doesn't reflect where they actually are today."""
    from app.models.attendance import AttendanceRecord
    from app.models.room import Room
    record = db.query(AttendanceRecord).filter(
        AttendanceRecord.doctor_id == doctor_id,
        AttendanceRecord.hospital_id == hospital_id,
        AttendanceRecord.date == ist_today()
    ).first()
    if not record or not record.room_id:
        return None
    room = db.query(Room).filter(Room.id == record.room_id).first()
    if not room:
        return None
    display = f"{room.name or ''}{' (' + room.room_number + ')' if room.room_number else ''}".strip()
    return display or None


def get_checkin_room(db: Session, checkin, hospital_id: int) -> Optional[str]:
    """The room fixed on this check-in when its token was issued. Only older
    tokens (doctor_room is NULL, from before the column existed) fall back to
    today's live attendance lookup."""
    if checkin.consult_finished_at is not None and checkin.doctor_room is not None:
        return checkin.doctor_room or None            # consultation done: the room it happened in is fixed for good
    # not seen yet: the doctor's room right now (they may have moved since check-in)
    return get_doctor_current_room(db, checkin.doctor_id, hospital_id) or (checkin.doctor_room or None)


def generate_token_number(db: Session, hospital_id: int, hospital_code: str) -> str:
    import secrets, string
    prefix = hospital_code.replace("-", "")[:4].upper()
    alphabet = string.ascii_uppercase + string.digits
    while True:
        suffix = "".join(secrets.choice(alphabet) for _ in range(6))
        token = f"{prefix}-{suffix}"
        existing = db.query(Checkin).filter(Checkin.token_number == token).first()
        if not existing:
            return token

def _apply_recent_vitals_if_available(db: Session, checkin, patient_id: int, hospital_id: int):
    """If this same patient had vitals recorded anywhere in this hospital
    within the last 4 hours, reuse that reading instead of sending them to
    a nurse again — vitals that fresh are still valid for a same-day return,
    a second doctor on the same visit, or a fresh walk-in token shortly
    after another one. Applied at checkin creation, before it ever has a
    chance to show up in the vitals queue."""
    cutoff = now_ist_naive() - timedelta(hours=4)
    recent = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.hospital_id == hospital_id,
        Checkin.vitals_status == "done",
        Checkin.vitals_recorded_at.isnot(None),
        Checkin.vitals_recorded_at >= cutoff,
    ).order_by(desc(Checkin.vitals_recorded_at)).first()
    if recent:
        checkin.vitals_data = recent.vitals_data
        checkin.vitals_status = "done"
        checkin.vitals_recorded_by = recent.vitals_recorded_by
        checkin.vitals_recorded_at = recent.vitals_recorded_at
        return True
    return False


@router.post("/{patient_id}/checkin", response_model=CheckinOut, status_code=201)
def checkin_patient(
    patient_id: int,
    payload: CheckinCreate,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, CLINICAL_FRONT_ROLES)
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    if not payload.force:
        from app.models.admission import Admission
        active_admission = db.query(Admission).filter(
            Admission.patient_id == patient.id,
            Admission.hospital_id == current_doctor.hospital_id,
            Admission.status == "admitted",
        ).first()
        if active_admission:
            raise HTTPException(status_code=409, detail={
                "message": f"{patient.name} is already admitted (Ward {active_admission.ward}, Bed {active_admission.bed_number}) at this hospital. A new OPD token usually isn't needed.",
                "admission": {
                    "public_token": active_admission.public_token,
                    "ward": active_admission.ward,
                    "bed_number": active_admission.bed_number,
                }
            })

    doctor = db.query(Doctor).filter(
        Doctor.id == payload.doctor_id,
        Doctor.hospital_id == current_doctor.hospital_id,
        Doctor.is_active == True,  # noqa: E712
        Doctor.role.in_([UserRole.doctor, UserRole.admin])
    ).first()
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found or no longer active")

    # Same patient, same doctor, same day, not yet seen: almost always a double click or a
    # second desk. Needs an explicit reason so we don't create two tokens and two fees.
    _ds, _de = ist_day_bounds()
    _open_same = db.query(Checkin).filter(
        Checkin.patient_id == patient.id,
        Checkin.doctor_id == doctor.id,
        Checkin.hospital_id == current_doctor.hospital_id,
        Checkin.visit_date == ist_today(),
    ).first()
    if _open_same:
        _seen = db.query(Consultation.id).filter(
            Consultation.patient_id == patient.id,
            Consultation.doctor_id == doctor.id,
            Consultation.token_number != None,
            Consultation.is_voided == False,
            Consultation.created_at >= _ds, Consultation.created_at < _de,
        ).first()
        if not _seen and not (payload.duplicate_reason or "").strip():
            raise HTTPException(status_code=409, detail={
                "message": f"{patient.name} already has token {_open_same.token_number} with this doctor today. Give a reason to issue another one.",
                "existing_token": _open_same.token_number,
                "needs_duplicate_reason": True,
            })

    nurse = None
    if payload.send_to_nurse:
        nurse = pick_random_nurse(db, current_doctor.hospital_id, doctor.id)
        # No nurse/assistant available right now — proceed without one rather
        # than blocking the token. vitals_status stays "none" below, which
        # already reads as "not recorded" on the doctor's and assistant's
        # dashboards.
    elif is_doctor_covered_and_present(db, current_doctor.hospital_id, doctor.id):
        # Server-side backstop for the reception "Notify Doctor" gate — a
        # present nurse/assistant is covering this doctor, so walking the
        # patient straight to the doctor isn't allowed even if the frontend
        # check was bypassed.
        raise HTTPException(status_code=400, detail="A nurse/assistant covering this doctor is present — send the patient to them for vitals instead.")

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    token = generate_token_number(db, current_doctor.hospital_id, hospital.hospital_code)

    _standard_fee = doctor.consultation_fee
    if _standard_fee is None and hospital:
        _standard_fee = hospital.default_consultation_fee
    consultation_fee = payload.consultation_fee if payload.consultation_fee is not None else _standard_fee
    _override_note = ""
    if payload.consultation_fee is not None and payload.consultation_fee != _standard_fee:
        _override_note += f" · consultation fee OVERRIDDEN to Rs.{payload.consultation_fee:.2f} (standard Rs.{(_standard_fee or 0):.2f})"
    if payload.test_fee:
        _override_note += f" · test fee Rs.{payload.test_fee:.2f} entered at check-in"

    # generate_token_number's check-then-generate isn't airtight under real
    # concurrency — the DB's unique constraint on token_number is the actual
    # hard backstop. Retry on the IntegrityError it raises rather than
    # letting a genuine race surface as a raw 500.
    max_token_attempts = 5
    issued_room = get_doctor_current_room(db, doctor.id, current_doctor.hospital_id) or ""
    for attempt in range(max_token_attempts):
        checkin = Checkin(
            hospital_id=current_doctor.hospital_id,
            patient_id=patient.id,
            token_number=token,
            issue_category=payload.issue_category,
            doctor_id=doctor.id,
            created_by=current_doctor.id,
            visit_date=ist_today(),
            nurse_id=nurse.id if nurse else None,
            vitals_status="pending" if nurse else "none",
            consultation_fee=consultation_fee,
            test_fee=payload.test_fee,
            doctor_room=issued_room,
        )
        db.add(checkin)
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            if attempt == max_token_attempts - 1:
                raise HTTPException(status_code=500, detail="Could not generate a unique token — please try again")
            token = generate_token_number(db, current_doctor.hospital_id, hospital.hospital_code)
    db.refresh(checkin)

    reused_vitals = _apply_recent_vitals_if_available(db, checkin, patient.id, current_doctor.hospital_id)
    if reused_vitals:
        db.commit()
        db.refresh(checkin)

    log_action(
        db, current_doctor,
        action="patient_checked_in",
        target_type="patient",
        target_id=patient.id,
        target_label=f"{patient.name} ({patient.patient_uid})",
        details=f"Token {token} → {doctor.title} {doctor.name} ({payload.issue_category})" + _override_note + (
            " · vitals reused from within the last 4 hours" if reused_vitals else
            (f" · sent to {nurse.title} {nurse.name} for vitals" if nurse else "")
        )
    )

    from app.services.whatsapp_visit import queue_visit_token_message
    queue_visit_token_message(db, checkin=checkin, patient=patient, doctor=doctor, hospital=hospital, created_by=current_doctor.id)

    additional_tokens_out = []
    if payload.additional_doctors:
        checkin.visit_group_id = checkin.id
        for extra in payload.additional_doctors:
            extra_doctor = db.query(Doctor).filter(
                Doctor.id == extra.doctor_id,
                Doctor.hospital_id == current_doctor.hospital_id,
                Doctor.is_active == True,  # noqa: E712
                Doctor.role.in_([UserRole.doctor, UserRole.admin])
            ).first()
            if not extra_doctor or extra_doctor.id == doctor.id:
                continue  # skip silently rather than failing the whole visit over one bad row

            extra_fee = extra.consultation_fee
            if extra_fee is None:
                extra_fee = extra_doctor.consultation_fee
            if extra_fee is None and hospital:
                extra_fee = hospital.default_consultation_fee

            extra_nurse = None
            if payload.send_to_nurse:
                extra_nurse = pick_random_nurse(db, current_doctor.hospital_id, extra_doctor.id)

            # Same visit, same token — not a second independently-generated
            # token. token_number still has to be globally unique at the DB
            # level (see the model's hard-backstop comment), so this suffixes
            # the shared base token rather than issuing an unrelated one;
            # reception/patient still see one visit, one token family.
            suffix_n = len(additional_tokens_out) + 2
            extra_token = f"{token}-{suffix_n}"
            for attempt in range(max_token_attempts):
                extra_checkin = Checkin(
                    hospital_id=current_doctor.hospital_id,
                    patient_id=patient.id,
                    token_number=extra_token,
                    issue_category=payload.issue_category,
                    doctor_id=extra_doctor.id,
                    created_by=current_doctor.id,
                    visit_date=ist_today(),
                    nurse_id=extra_nurse.id if extra_nurse else None,
                    vitals_status="pending" if extra_nurse else "none",
                    consultation_fee=extra_fee,
                    visit_group_id=checkin.id,
                    doctor_room=get_doctor_current_room(db, extra_doctor.id, current_doctor.hospital_id) or "",
                )
                db.add(extra_checkin)
                try:
                    db.commit()
                    break
                except IntegrityError:
                    db.rollback()
                    if attempt == max_token_attempts - 1:
                        raise HTTPException(status_code=500, detail="Could not issue the additional doctor's token - please try again")
                    suffix_n += 100  # collision on the suffixed token — jump the suffix rather than issuing an unrelated token number
                    extra_token = f"{token}-{suffix_n}"
            db.refresh(extra_checkin)
            extra_reused_vitals = _apply_recent_vitals_if_available(db, extra_checkin, patient.id, current_doctor.hospital_id)
            if extra_reused_vitals:
                db.commit()
                db.refresh(extra_checkin)
            log_action(
                db, current_doctor, action="patient_checked_in", target_type="patient", target_id=patient.id,
                target_label=f"{patient.name} ({patient.patient_uid})",
                details=f"Token {extra_token} → {extra_doctor.title} {extra_doctor.name} (same visit as {token})" + (" · vitals reused from within the last 4 hours" if extra_reused_vitals else "")
            )
            queue_visit_token_message(db, checkin=extra_checkin, patient=patient, doctor=extra_doctor, hospital=hospital, created_by=current_doctor.id)
            additional_tokens_out.append({
                "checkin_id": extra_checkin.id,
                "token_number": extra_token,
                "doctor_name": f"{extra_doctor.title} {extra_doctor.name}",
                "specialization": extra_doctor.specialization,
                "room_number": get_doctor_current_room(db, extra_doctor.id, current_doctor.hospital_id),
                "consultation_fee": extra_fee,
            })
        db.commit()

    combined_fee = (consultation_fee or 0) + (payload.test_fee or 0) + sum(t["consultation_fee"] or 0 for t in additional_tokens_out)

    return CheckinOut(
        checkin_id=checkin.id,
        token_number=token,
        patient_name=patient.name,
        patient_uid=patient.patient_uid,
        doctor_name=f"{doctor.title} {doctor.name}",
        doctor_specialization=doctor.specialization,
        doctor_room_number=get_doctor_current_room(db, doctor.id, current_doctor.hospital_id),
        issue_category=payload.issue_category,
        visit_date=ist_today(),
        checked_in_at=checkin.created_at,
        nurse_name=f"{nurse.title} {nurse.name}" if nurse else None,
        consultation_fee=consultation_fee,
        test_fee=payload.test_fee,
        total_fee=combined_fee,
        is_paid=False,
        visit_group_id=checkin.visit_group_id,
        additional_tokens=additional_tokens_out or None,
    )

@router.patch("/visit-group/{visit_group_id}/mark-paid")
def mark_visit_group_paid(
    visit_group_id: int,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    """Pay for every checkin in a multi-doctor visit in one action (item 7) —
    reception collects one combined amount instead of paying each doctor's
    checkin separately."""
    members = db.query(Checkin).filter(
        Checkin.hospital_id == current_doctor.hospital_id,
        Checkin.visit_group_id == visit_group_id,
    ).all()
    if not members:
        raise HTTPException(status_code=404, detail="Visit group not found")

    total = 0.0
    newly_paid = 0
    for c in members:
        if not c.is_paid:
            c.is_paid = True
            c.paid_at = now_ist_naive()
            c.payment_method = body.payment_method
            newly_paid += 1
            total += (c.consultation_fee or 0)
    if newly_paid == 0:
        raise HTTPException(status_code=400, detail="This visit is already paid")
    db.commit()
    log_action(
        db, current_doctor,
        action="visit_group_payment_collected",
        target_type="visit_group",
        target_id=visit_group_id,
        details=f"{newly_paid} check-in(s) paid via {body.payment_method}, Rs.{total:.2f}",
    )
    return {"paid_checkins": newly_paid, "total_collected": total}


@router.patch("/checkin/{checkin_id}/mark-paid")
def mark_checkin_paid(
    checkin_id: int,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    checkin = db.query(Checkin).filter(
        Checkin.id == checkin_id,
        Checkin.hospital_id == current_doctor.hospital_id
    ).first()
    if not checkin:
        raise HTTPException(status_code=404, detail="Check-in not found")
    if checkin.is_paid:
        raise HTTPException(status_code=400, detail="This check-in is already marked paid")

    checkin.is_paid = True
    checkin.paid_at = now_ist_naive()
    checkin.payment_method = body.payment_method
    db.commit()

    patient = db.query(Patient).filter(Patient.id == checkin.patient_id).first()
    log_action(
        db, current_doctor,
        action="payment_collected",
        target_type="patient",
        target_id=checkin.patient_id,
        target_label=f"{patient.name} ({patient.patient_uid})" if patient else str(checkin.patient_id),
        details=f"Token {checkin.token_number} · Rs.{(checkin.consultation_fee or 0):.2f}"
    )
    return {"is_paid": True, "paid_at": checkin.paid_at.isoformat()}


@router.patch("/checkin/{checkin_id}/mark-unpaid")
def mark_checkin_unpaid(
    checkin_id: int,
    body: ReasonIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    checkin = db.query(Checkin).filter(
        Checkin.id == checkin_id,
        Checkin.hospital_id == current_doctor.hospital_id
    ).first()
    if not checkin:
        raise HTTPException(status_code=404, detail="Check-in not found")

    if not checkin.is_paid:
        raise HTTPException(status_code=400, detail="This check-in is not marked paid")
    if checkin.is_finalized:
        raise HTTPException(status_code=400, detail="An invoice was already generated for this visit. Issue a credit note / refund instead of marking it unpaid.")
    _tok = checkin.token_number
    _started = db.query(Consultation).filter(
        Consultation.patient_id == checkin.patient_id,
        or_(Consultation.token_number == _tok, Consultation.token_number.like(f"{_tok}-%")),
        or_(Consultation.is_voided == False, Consultation.is_voided.is_(None)),  # noqa: E712
    ).first()
    if _started:
        raise HTTPException(status_code=400, detail="The consultation has already started for this visit. Use the refund flow instead of marking it unpaid.")

    _old_method = checkin.payment_method
    _old_paid_at = checkin.paid_at
    checkin.is_paid = False
    checkin.paid_at = None
    checkin.payment_method = None
    db.commit()

    patient = db.query(Patient).filter(Patient.id == checkin.patient_id).first()
    log_action(
        db, current_doctor,
        action="payment_reverted",
        target_type="patient",
        target_id=checkin.patient_id,
        target_label=f"{patient.name} ({patient.patient_uid})" if patient else str(checkin.patient_id),
        details=f"Token {checkin.token_number} — consultation fee Rs.{(checkin.consultation_fee or 0):.2f} marked unpaid (was {_old_method}, paid {_old_paid_at}). Reason: {body.reason}"
    )
    return {"is_paid": False}


@router.post("/{patient_id}/revert-test-payment")
def revert_test_payment(
    patient_id: int,
    body: ReasonIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    todays_checkin = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.hospital_id == current_doctor.hospital_id,
        Checkin.visit_date == ist_today()
    ).order_by(desc(Checkin.created_at)).first()
    if not todays_checkin:
        raise HTTPException(status_code=404, detail="No visit found for today")

    consultation_ids = [
        c.id for c in db.query(Consultation).filter(
            Consultation.patient_id == patient_id,
            or_(
                Consultation.token_number == todays_checkin.token_number,
                Consultation.token_number.like(f"{todays_checkin.token_number}-%")
            )
        ).all()
    ]

    orders = db.query(TestOrder).filter(
        TestOrder.patient_id == patient_id,
        TestOrder.hospital_id == current_doctor.hospital_id,
        TestOrder.consultation_id.in_(consultation_ids),
        TestOrder.status == "paid"
    ).all()

    if not orders:
        raise HTTPException(status_code=400, detail="No paid tests to revert for today's visit — they may already be in progress at the lab")

    if todays_checkin.is_finalized:
        raise HTTPException(status_code=400, detail="An invoice was already generated for this visit. Cancel the test and refund it instead of reverting payment.")

    # paid_at is cleared below, so the money drops out of "collected" on its own;
    # a Refund row here would be subtracted a second time at day-end. The audit
    # entry (who, why, amount, original method) is the reversal record.
    _amount = sum((o.price or 0) for o in orders)
    _methods = ",".join(sorted({o.payment_method or "?" for o in orders}))
    for o in orders:
        o.status = "payment_pending"
        o.paid_at = None
        o.queued_at = None
        o.payment_method = None

    db.commit()

    log_action(
        db, current_doctor,
        action="test_payment_reverted",
        target_type="patient",
        target_id=patient_id,
        target_label=f"{len(orders)} test(s) reverted to unpaid",
        details=f"Rs.{_amount:.2f} (was {_methods}). Reason: {body.reason}"
    )
    return {"reverted": len(orders)}


@router.post("/{patient_id}/revert-radiology-payment")
def revert_radiology_payment(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Mirrors revert_test_payment — only paid, not-yet-imaged radiology
    orders for today's visit can be reverted."""
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    todays_checkin = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.hospital_id == current_doctor.hospital_id,
        Checkin.visit_date == ist_today()
    ).order_by(desc(Checkin.created_at)).first()
    if not todays_checkin:
        raise HTTPException(status_code=404, detail="No visit found for today")

    consultation_ids = [
        c.id for c in db.query(Consultation).filter(
            Consultation.patient_id == patient_id,
            or_(
                Consultation.token_number == todays_checkin.token_number,
                Consultation.token_number.like(f"{todays_checkin.token_number}-%")
            )
        ).all()
    ]

    orders = db.query(RadiologyOrder).filter(
        RadiologyOrder.patient_id == patient_id,
        RadiologyOrder.hospital_id == current_doctor.hospital_id,
        RadiologyOrder.consultation_id.in_(consultation_ids),
        RadiologyOrder.status == "paid"
    ).all()

    if not orders:
        raise HTTPException(status_code=400, detail="No paid radiology orders to revert for today's visit — they may already be imaged")

    _reverted = [
        {"order_id": o.id, "study": o.study_name, "price": o.price, "before": o.status, "after": "payment_pending"}
        for o in orders
    ]
    _was_finalized = bool(todays_checkin.is_finalized)
    for o in orders:
        o.status = "payment_pending"
        o.paid_at = None
        o.queued_at = None

    if todays_checkin.is_finalized:
        todays_checkin.is_finalized = False
        todays_checkin.invoice_id = None

    db.commit()

    log_action(
        db, current_doctor,
        action="radiology_payment_reverted",
        target_type="patient",
        target_id=patient_id,
        target_label=f"{len(orders)} radiology order(s) reverted to unpaid",
        details=json.dumps({"token": todays_checkin.token_number, "orders": _reverted, "visit_was_finalized": _was_finalized}),
    )
    return {"reverted": len(orders)}


@router.get("/queue/today")
def todays_queue(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES))
):
    try:
        from app.utils.portal_checkin import sweep_todays_online_checkins
        sweep_todays_online_checkins(db, current_doctor.hospital_id)
    except Exception:
        db.rollback()

    try:
        from app.routers.lab import _escalate_unacknowledged_critical_results
        _escalate_unacknowledged_critical_results(db, current_doctor.hospital_id)
    except Exception:
        db.rollback()

    checkins = db.query(Checkin).filter(
        Checkin.hospital_id == current_doctor.hospital_id,
        Checkin.doctor_id == current_doctor.id,
        Checkin.visit_date == ist_today(),
        Checkin.is_paid == True
    ).order_by(func.coalesce(Checkin.queue_priority_time, Checkin.created_at).asc()).all()

    patient_ids = [c.patient_id for c in checkins]
    patients = {p.id: p for p in db.query(Patient).filter(Patient.id.in_(patient_ids)).all()}

    token_numbers = [c.token_number for c in checkins]
    confirmed_tokens = set(
        t[0] for t in db.query(Consultation.token_number)
        .filter(Consultation.token_number.in_(token_numbers)).all()
    )

    referrals_by_checkin = {
        r.checkin_id: r for r in db.query(OpdReferral).filter(
            OpdReferral.checkin_id.in_([c.id for c in checkins])
        ).all()
    }
    referring_doctors = {
        d.id: d for d in db.query(Doctor).filter(
            Doctor.id.in_([r.referring_doctor_id for r in referrals_by_checkin.values()])
        ).all()
    }
    # A patient sent for admission has effectively been seen by the doctor
    # even though no Consultation row exists for this visit — without this,
    # they'd sit in the queue as "waiting" forever after Send Admit.
    _ref_day_start, _ref_day_end = ist_day_bounds()
    admitted_referral_patient_ids = set(
        pid for (pid,) in db.query(AdmissionReferral.patient_id).filter(
            AdmissionReferral.patient_id.in_(patient_ids),
            AdmissionReferral.referred_by == current_doctor.id,
            AdmissionReferral.created_at >= _ref_day_start,
            AdmissionReferral.created_at < _ref_day_end,
        ).all()
    )

    result = []
    for c in checkins:
        p = patients.get(c.patient_id)
        if not p:
            continue
        ref = referrals_by_checkin.get(c.id)
        ref_doctor = referring_doctors.get(ref.referring_doctor_id) if ref else None
        result.append({
            "checkin_id": c.id,
            "patient_id": p.id,
            "patient_name": p.name,
            "patient_phone": p.phone,
            "patient_uid": p.patient_uid,
            "url_token": p.url_token,
            "token_number": c.token_number,
            "issue_category": c.issue_category,
            "created_at": c.created_at.isoformat(),
            "estimated_time": c.booked_time.isoformat() if c.booked_time else None,
            "status": "returned" if c.is_returned else ("done" if (c.token_number in confirmed_tokens or c.patient_id in admitted_referral_patient_ids) else "waiting"),
            "is_emergency": c.is_emergency,
            "is_referral": ref is not None,
            "referral_note": ref.note if ref else None,
            "referred_by_name": f"{ref_doctor.title} {ref_doctor.name}" if ref_doctor else None,
            "source": c.source,
            "booked_time": c.booked_time.isoformat() if c.booked_time else None,
            "vitals_status": c.vitals_status,
            "up_next_skip": c.up_next_skip,
        })

    # Merge in paid portal appointments for today that haven't been checked
    # in yet, so the doctor sees who's expected and roughly when.
    from app.models.portal import Appointment, AppointmentStatus
    today_start = datetime.combine(ist_today(), datetime.min.time())
    today_end = today_start + timedelta(days=1)

    expected = db.query(Appointment).filter(
        Appointment.hospital_id == current_doctor.hospital_id,
        Appointment.doctor_id == current_doctor.id,
        Appointment.payment_status == "paid",
        Appointment.status.in_([AppointmentStatus.booked, AppointmentStatus.confirmed]),
        Appointment.requested_time >= today_start, Appointment.requested_time < today_end,
    ).all()

    # An appointment whose patient already has a check-in is shown by that check-in
    # (with its token). Listing it again here as "expected" duplicated the patient.
    _checked_in_appt_ids = set()
    if expected:
        _checked_in_appt_ids = {
            r[0] for r in db.query(Checkin.portal_appointment_id).filter(
                Checkin.portal_appointment_id.in_([x.id for x in expected])
            ).all()
        }

    for a in expected:
        if a.id in _checked_in_appt_ids:
            continue
        patient_name = a.profile_link.patient.name if a.profile_link and a.profile_link.patient else "Portal Patient"
        result.append({
            "checkin_id": None,
            "patient_id": None,
            "patient_name": patient_name,
            "patient_phone": a.profile_link.patient.phone if a.profile_link and a.profile_link.patient else None,
            "patient_uid": None,
            "url_token": None,
            "token_number": None,
            "issue_category": a.notes or "Booked appointment",
            "created_at": a.requested_time.isoformat(),
            "estimated_time": a.requested_time.isoformat(),
            "status": "expected",
            "is_emergency": False,
            "is_referral": False,
            "source": "online",
            "vitals_status": None,
            "up_next_skip": False,
        })

    result.sort(key=lambda r: r.get("estimated_time") or r["created_at"])
    return result


@router.post("/queue/{checkin_id}/skip-next")
def skip_next_patient(
    checkin_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Manually advance past this patient in the "up next" highlight — they
    weren't present when called. Callable by the doctor or the assistant
    covering them; either way it's the same flag on the same checkin, so
    both views update together."""
    if effective_role(current_doctor) not in ("doctor", "nurse", "assistant"):
        raise HTTPException(status_code=403, detail="Not authorized")

    checkin = db.query(Checkin).filter(
        Checkin.id == checkin_id,
        Checkin.hospital_id == current_doctor.hospital_id
    ).first()
    if not checkin:
        raise HTTPException(status_code=404, detail="Checkin not found")

    checkin.up_next_skip = True
    db.commit()
    return {"ok": True}

@router.get("/reception/pending-payments")
def reception_pending_payments(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in ["receptionist", "pharmacy", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")

    today = ist_today()
    day_start, day_end = ist_day_bounds(today)

    checkins = db.query(Checkin).filter(
        Checkin.hospital_id == current_doctor.hospital_id,
        Checkin.visit_date == today
    ).order_by(Checkin.created_at.asc()).all()

    from app.utils.batch import by_id, group_rows
    from app.utils.plan_gate import hospital_has_feature
    patients_by_id = by_id(db, Patient, [c.patient_id for c in checkins])
    doctors_by_id = by_id(db, Doctor, [c.doctor_id for c in checkins])
    day_consults = group_rows(db.query(Consultation).filter(
        Consultation.patient_id.in_([c.patient_id for c in checkins]),
        Consultation.created_at >= day_start,
        Consultation.created_at <= day_end
    ).all(), "patient_id")
    all_consult_ids = [cc.id for rows in day_consults.values() for cc in rows]
    tests_by_consult = group_rows(db.query(TestOrder).filter(
        TestOrder.consultation_id.in_(all_consult_ids), TestOrder.included == True).all(), "consultation_id")
    meds_by_consult = group_rows(db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id.in_(all_consult_ids), MedicineOrder.included == True).all(), "consultation_id")
    rad_by_consult = group_rows(db.query(RadiologyOrder).filter(
        RadiologyOrder.consultation_id.in_(all_consult_ids), RadiologyOrder.included == True).all(), "consultation_id")
    charges_by_checkin = group_rows(db.query(OpdCharge).filter(
        OpdCharge.checkin_id.in_([c.id for c in checkins])).all(), "checkin_id")
    has_pharmacy = hospital_has_feature(db, current_doctor.hospital_id, "pharmacy")

    result = []
    for c in checkins:
        patient = patients_by_id.get(c.patient_id)
        if not patient:
            continue

        # Scoped to THIS checkin's own doctor, not just the patient — on a
        # multi-doctor visit day (see Checkin.visit_group_id), each doctor
        # gets their own sibling checkin, and without the doctor_id filter
        # here, one doctor's line item could silently pick up another
        # doctor's tests/medicines for the same patient on the same day.
        consultation_ids = [cc.id for cc in day_consults.get(c.patient_id, []) if cc.doctor_id == c.doctor_id]

        buckets = {}

        if c.consultation_fee is not None:
            buckets["consultation"] = {"status": "paid" if c.is_paid else "unpaid"}

        if consultation_ids:
            test_orders = [t for i in consultation_ids for t in tests_by_consult.get(i, [])]
            if test_orders:
                pending = [t for t in test_orders if t.status == "payment_pending"]
                buckets["tests"] = {
                    "status": "unpaid" if pending else "paid",
                    "pending_count": len(pending),
                    "pending_total": sum(t.price for t in pending)
                }

            medicine_orders = [m for i in consultation_ids for m in meds_by_consult.get(i, [])]
            if medicine_orders and has_pharmacy:
                statuses = set(m.status for m in medicine_orders)
                if "advised" in statuses:
                    pharm_status = "pending"
                elif "paid" in statuses:
                    pharm_status = "paid_not_dispensed"
                else:
                    pharm_status = "dispensed"
                buckets["pharmacy"] = {"status": pharm_status}

            radiology_orders = [r for i in consultation_ids for r in rad_by_consult.get(i, [])]
            if radiology_orders:
                pending_rad = [r for r in radiology_orders if r.status == "payment_pending"]
                buckets["radiology"] = {
                    "status": "unpaid" if pending_rad else "paid",
                    "pending_count": len(pending_rad),
                    "pending_total": sum(r.price for r in pending_rad)
                }

        opd_charges = charges_by_checkin.get(c.id, [])
        if opd_charges:
            pending_charges = [ch for ch in opd_charges if ch.status == "payment_pending"]
            buckets["charges"] = {
                "status": "unpaid" if pending_charges else "paid",
                "pending_count": len(pending_charges),
                "pending_total": sum(ch.amount * ch.quantity for ch in pending_charges)
            }

        if not buckets:
            continue

        doctor = doctors_by_id.get(c.doctor_id)

        # is_finalized stays true forever once a bill's ever been generated
        # (finalize-invoice regenerates in place rather than resetting it) —
        # so it can't tell reception whether there's anything NEW since the
        # last generation. Compare against what's actually billable right
        # now, using the exact same gather used at generation time, so
        # "Generate Bill" only re-enables when there's genuinely something
        # to add, not on every render.
        needs_regenerate = not c.is_finalized
        invoice_generated_at = None
        if c.is_finalized and c.invoice_id:
            from app.routers.billing import gather_invoice_items
            current_items = gather_invoice_items(db, c)
            invoice = db.query(Invoice).filter(Invoice.id == c.invoice_id).first()
            billed_count = len(json.loads(invoice.items_json)) if invoice and invoice.items_json else 0
            needs_regenerate = len(current_items) > billed_count
            invoice_generated_at = invoice.generated_at.isoformat() if invoice and invoice.generated_at else None

        # Walk-ins: check-in time. Online-booked: their consultation slot
        # time is more useful to reception than when the checkin row itself
        # was created (which for an auto-queued online patient is roughly
        # "whenever the appointment day started", not the actual visit time).
        visit_time = (c.booked_time or c.created_at) if c.source == "online" else c.created_at

        result.append({
            "checkin_id": c.id,
            "patient_id": patient.id,
            "patient_name": patient.name,
            "patient_uid": patient.patient_uid,
            "patient_phone": patient.phone,
            "token_number": c.token_number,
            "doctor_name": f"{doctor.title} {doctor.name}" if doctor else None,
            "buckets": buckets,
            "is_finalized": c.is_finalized,
            "needs_regenerate": needs_regenerate,
            "invoice_generated_at": invoice_generated_at,
            "visit_time": visit_time.isoformat() if visit_time else None,
            "is_online": c.source == "online",
            "visit_group_id": c.visit_group_id,
        })

    # Multi-doctor visits (see Checkin.visit_group_id) currently produce one
    # row per doctor above — group those back into a single patient entry
    # with a doctors[] breakdown, so reception sees one visit, not several
    # "patients", while still being able to pay/check each doctor's own
    # consultation line independently.
    grouped = {}
    order = []
    for row in result:
        key = row["visit_group_id"] or row["checkin_id"]
        if key not in grouped:
            grouped[key] = {
                "patient_id": row["patient_id"],
                "patient_name": row["patient_name"],
                "patient_uid": row["patient_uid"],
                "patient_phone": row["patient_phone"],
                "token_number": row["token_number"],
                "is_finalized": row["is_finalized"],
                "doctors": [],
            }
            order.append(key)
        grouped[key]["is_finalized"] = grouped[key]["is_finalized"] and row["is_finalized"]
        grouped[key]["doctors"].append({
            "checkin_id": row["checkin_id"],
            "doctor_name": row["doctor_name"],
            "buckets": row["buckets"],
            "needs_regenerate": row["needs_regenerate"],
            "invoice_generated_at": row["invoice_generated_at"],
            "visit_time": row["visit_time"],
            "is_online": row["is_online"],
        })

    return [grouped[k] for k in order]


@router.get("/{patient_id}/pending-tasks")
def get_patient_pending_tasks(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*FRONT_DESK_ROLES))
):
    """Search-based modal (not the same-day ambient box) — for a patient who
    never paid on consultation day. Shows lab tests still payable (any day,
    within window) and pharmacy status read-only (pharmacy always collects
    its own money)."""
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    test_orders = db.query(TestOrder).filter(
        TestOrder.patient_id == patient_id,
        TestOrder.hospital_id == current_doctor.hospital_id,
        TestOrder.status == "payment_pending",
        TestOrder.included == True
    ).all()
    lab_pending = [
        t for t in test_orders
        if not is_order_expired(db, patient_id, t.consultation_id, t.created_at)
    ]

    radiology_orders = db.query(RadiologyOrder).filter(
        RadiologyOrder.patient_id == patient_id,
        RadiologyOrder.hospital_id == current_doctor.hospital_id,
        RadiologyOrder.status == "payment_pending",
        RadiologyOrder.included == True
    ).all()
    radiology_pending = [
        r for r in radiology_orders
        if not is_order_expired(db, patient_id, r.consultation_id, r.created_at)
    ]

    medicine_orders = db.query(MedicineOrder).filter(
        MedicineOrder.patient_id == patient_id,
        MedicineOrder.hospital_id == current_doctor.hospital_id
    ).order_by(MedicineOrder.created_at.desc()).limit(15).all()

    opd_charges = db.query(OpdCharge).filter(
        OpdCharge.patient_id == patient_id,
        OpdCharge.hospital_id == current_doctor.hospital_id,
        OpdCharge.status == "payment_pending"
    ).order_by(OpdCharge.charged_at).all()

    return {
        "lab": [
            {"id": t.id, "test_name": t.test_name, "price": t.price, "created_at": t.created_at.isoformat()}
            for t in lab_pending
        ],
        "radiology": [
            {"id": r.id, "study_name": r.study_name, "price": r.price, "created_at": r.created_at.isoformat()}
            for r in radiology_pending
        ],
        "charges": [
            {"id": c.id, "description": c.description, "amount": c.amount, "quantity": c.quantity, "created_at": c.charged_at.isoformat()}
            for c in opd_charges
        ],
        "pharmacy": [
            {"medicine_name": m.medicine_name, "status": m.status}
            for m in medicine_orders
        ]
    }


@router.post("/{patient_id}/collect-radiology-payment-anyday")
def collect_radiology_payment_anyday(
    patient_id: int,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*FRONT_DESK_ROLES))
):
    """Used from the search-based pending-tasks modal — collects payment for
    included, non-expired payment_pending radiology orders regardless of
    what day they were ordered on. Mirrors collect_test_payment_anyday."""
    orders = db.query(RadiologyOrder).filter(
        RadiologyOrder.patient_id == patient_id,
        RadiologyOrder.hospital_id == current_doctor.hospital_id,
        RadiologyOrder.status == "payment_pending",
        RadiologyOrder.included == True
    ).all()

    payable = [o for o in orders if not is_order_expired(db, patient_id, o.consultation_id, o.created_at)]
    if not payable:
        raise HTTPException(status_code=400, detail="No payable radiology orders pending — window may have closed")

    total = 0
    now = now_ist_naive()
    for o in payable:
        o.status = "paid"
        o.paid_at = now
        o.payment_method = body.payment_method
        o.queued_at = now
        total += o.price
    db.commit()

    log_action(
        db, current_doctor,
        action="radiology_fees_collected_anyday",
        target_type="patient",
        target_id=patient_id,
        target_label=f"Rs.{total:.2f} for {len(payable)} radiology order(s) (late collection)",
        hospital_id=current_doctor.hospital_id
    )
    return {"charged": total, "count": len(payable)}


@router.post("/{patient_id}/collect-test-payment-anyday")
def collect_test_payment_anyday(
    patient_id: int,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    """Used from the search-based pending-tasks modal — collects payment for
    included, non-expired payment_pending tests regardless of what day they
    were ordered on."""
    orders = db.query(TestOrder).filter(
        TestOrder.patient_id == patient_id,
        TestOrder.hospital_id == current_doctor.hospital_id,
        TestOrder.status == "payment_pending",
        TestOrder.included == True
    ).all()

    payable = [o for o in orders if not is_order_expired(db, patient_id, o.consultation_id, o.created_at)]
    if not payable:
        raise HTTPException(status_code=400, detail="No payable tests pending — window may have closed")

    total = 0
    now = now_ist_naive()
    for o in payable:
        o.status = "paid"
        o.paid_at = now
        o.payment_method = body.payment_method
        o.queued_at = now
        total += o.price
    db.commit()

    log_action(
        db, current_doctor,
        action="test_fees_collected_anyday",
        target_type="patient",
        target_id=patient_id,
        target_label=f"Rs.{total:.2f} for {len(payable)} tests (late collection)",
        hospital_id=current_doctor.hospital_id
    )
    return {"charged": total, "count": len(payable)}

@router.get("/{patient_id}/pending-opd-charges")
def get_pending_opd_charges(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES))
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    today_start, today_end = ist_day_bounds()

    charges = db.query(OpdCharge).filter(
        OpdCharge.patient_id == patient_id,
        OpdCharge.hospital_id == current_doctor.hospital_id,
        OpdCharge.status == "payment_pending",
        OpdCharge.charged_at >= today_start,
        OpdCharge.charged_at <= today_end
    ).order_by(OpdCharge.charged_at).all()

    return [
        {"id": c.id, "description": c.description, "amount": c.amount, "quantity": c.quantity}
        for c in charges
    ]


@router.post("/{patient_id}/collect-opd-charges")
def collect_opd_charges(
    patient_id: int,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    today_start, today_end = ist_day_bounds()

    charges = db.query(OpdCharge).filter(
        OpdCharge.patient_id == patient_id,
        OpdCharge.hospital_id == current_doctor.hospital_id,
        OpdCharge.status == "payment_pending",
        OpdCharge.charged_at >= today_start,
        OpdCharge.charged_at <= today_end
    ).all()
    if not charges:
        raise HTTPException(status_code=400, detail="No ad-hoc charges pending payment")

    total = 0
    now = now_ist_naive()
    for c in charges:
        c.status = "paid"
        c.paid_at = now
        c.payment_method = body.payment_method
        total += c.amount * c.quantity
    db.commit()

    log_action(
        db, current_doctor,
        action="opd_charges_collected",
        target_type="patient",
        target_id=patient_id,
        target_label=f"Rs.{total:.2f} for {len(charges)} charge(s)",
        hospital_id=current_doctor.hospital_id
    )
    return {"charged": total, "count": len(charges)}


@router.post("/{patient_id}/collect-opd-charges-anyday")
def collect_opd_charges_anyday(
    patient_id: int,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    charges = db.query(OpdCharge).filter(
        OpdCharge.patient_id == patient_id,
        OpdCharge.hospital_id == current_doctor.hospital_id,
        OpdCharge.status == "payment_pending"
    ).all()
    if not charges:
        raise HTTPException(status_code=400, detail="No ad-hoc charges pending payment")

    total = 0
    now = now_ist_naive()
    for c in charges:
        c.status = "paid"
        c.paid_at = now
        c.payment_method = body.payment_method
        total += c.amount * c.quantity
    db.commit()

    log_action(
        db, current_doctor,
        action="opd_charges_collected_anyday",
        target_type="patient",
        target_id=patient_id,
        target_label=f"Rs.{total:.2f} for {len(charges)} charge(s) (late collection)",
        hospital_id=current_doctor.hospital_id
    )
    return {"charged": total, "count": len(charges)}


@router.get("/{patient_id}/pending-test-fees")
def get_pending_test_fees(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*FRONT_DESK_ROLES))
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    today_start, today_end = ist_day_bounds()

    orders = db.query(TestOrder).filter(
        TestOrder.patient_id == patient_id,
        TestOrder.hospital_id == current_doctor.hospital_id,
        TestOrder.status == "payment_pending",
        TestOrder.created_at >= today_start,
        TestOrder.created_at <= today_end
    ).order_by(TestOrder.created_at).all()

    return [
        {"id": o.id, "test_name": o.test_name, "price": o.price, "status": o.status, "included": o.included}
        for o in orders
    ]


@router.get("/{patient_id}/pending-radiology-fees")
def get_pending_radiology_fees(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*FRONT_DESK_ROLES))
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    today_start, today_end = ist_day_bounds()

    orders = db.query(RadiologyOrder).filter(
        RadiologyOrder.patient_id == patient_id,
        RadiologyOrder.hospital_id == current_doctor.hospital_id,
        RadiologyOrder.status == "payment_pending",
        RadiologyOrder.created_at >= today_start,
        RadiologyOrder.created_at <= today_end
    ).order_by(RadiologyOrder.created_at).all()

    return [
        {"id": o.id, "study_name": o.study_name, "price": o.price, "status": o.status, "included": o.included}
        for o in orders
    ]


@router.patch("/radiology-orders/{order_id}/toggle-include")
def toggle_radiology_order_include(
    order_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*FRONT_DESK_ROLES))
):
    order = db.query(RadiologyOrder).filter(
        RadiologyOrder.id == order_id,
        RadiologyOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Radiology order not found")
    if order.status != "payment_pending":
        raise HTTPException(status_code=400, detail="Cannot change inclusion after payment")

    order.included = not order.included
    db.commit()
    return {"id": order.id, "included": order.included}


@router.post("/{patient_id}/collect-radiology-payment")
def collect_radiology_payment(
    patient_id: int,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*FRONT_DESK_ROLES))
):
    today_start, today_end = ist_day_bounds()

    voided_consultation_ids = [
        c.id for c in db.query(Consultation).filter(
            Consultation.patient_id == patient_id,
            Consultation.is_voided == True
        ).all()
    ]

    orders = db.query(RadiologyOrder).filter(
        RadiologyOrder.patient_id == patient_id,
        RadiologyOrder.hospital_id == current_doctor.hospital_id,
        RadiologyOrder.status == "payment_pending",
        RadiologyOrder.included == True,
        RadiologyOrder.created_at >= today_start,
        RadiologyOrder.created_at <= today_end,
        ~RadiologyOrder.consultation_id.in_(voided_consultation_ids) if voided_consultation_ids else True
    ).all()

    if not orders:
        raise HTTPException(status_code=400, detail="No included radiology orders pending payment")

    total = 0
    now = now_ist_naive()
    for o in orders:
        o.status = "paid"
        o.paid_at = now
        o.payment_method = body.payment_method
        o.queued_at = now
        total += o.price

    db.commit()

    log_action(
        db, current_doctor,
        action="radiology_fees_collected",
        target_type="patient",
        target_id=patient_id,
        target_label=f"Rs.{total:.2f} for {len(orders)} radiology order(s)",
        hospital_id=current_doctor.hospital_id
    )
    return {"charged": total, "count": len(orders)}


@router.patch("/test-orders/{order_id}/toggle-include")
def toggle_test_order_include(
    order_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    order = db.query(TestOrder).filter(
        TestOrder.id == order_id,
        TestOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Test order not found")
    if order.status != "payment_pending":
        raise HTTPException(status_code=400, detail="Cannot change inclusion after payment")

    order.included = not order.included
    db.commit()
    return {"id": order.id, "included": order.included}


@router.post("/{patient_id}/collect-test-payment")
def collect_test_payment(
    patient_id: int,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    today_start, today_end = ist_day_bounds()

    voided_consultation_ids = [
        c.id for c in db.query(Consultation).filter(
            Consultation.patient_id == patient_id,
            Consultation.is_voided == True
        ).all()
    ]

    orders = db.query(TestOrder).filter(
        TestOrder.patient_id == patient_id,
        TestOrder.hospital_id == current_doctor.hospital_id,
        TestOrder.status == "payment_pending",
        TestOrder.included == True,
        TestOrder.created_at >= today_start,
        TestOrder.created_at <= today_end,
        ~TestOrder.consultation_id.in_(voided_consultation_ids) if voided_consultation_ids else True
    ).all()

    if not orders:
        raise HTTPException(status_code=400, detail="No included tests pending payment")

    total = 0
    now = now_ist_naive()
    for o in orders:
        o.status = "paid"
        o.paid_at = now
        o.payment_method = body.payment_method
        o.queued_at = now
        total += o.price

    db.commit()

    log_action(
        db, current_doctor,
        action="test_fees_collected",
        target_type="patient",
        target_id=patient_id,
        target_label=f"Rs.{total:.2f} for {len(orders)} tests",
        hospital_id=current_doctor.hospital_id
    )
    return {"charged": total, "count": len(orders)}


@router.post("/test-orders/{order_id}/mark-paid")
def mark_test_order_paid(
    order_id: int,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    order = db.query(TestOrder).filter(
        TestOrder.id == order_id,
        TestOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Test order not found")

    if order.status != "payment_pending":
        raise HTTPException(status_code=400, detail="Test order is not pending payment")

    if is_order_expired(db, order.patient_id, order.consultation_id, order.created_at):
        raise HTTPException(status_code=400, detail="This test order has expired and can no longer be paid for")

    order.status = "paid"
    order.paid_at = now_ist_naive()
    order.payment_method = body.payment_method
    order.queued_at = order.paid_at
    db.commit()

    log_action(
        db, current_doctor,
        action="test_fee_paid",
        target_type="test_order",
        target_id=order.id,
        target_label=order.test_name,
        hospital_id=current_doctor.hospital_id
    )

    return {"id": order.id, "status": order.status, "paid_at": order.paid_at.isoformat()}

@router.post("/test-orders/{order_id}/cancel")
def cancel_test_order(
    order_id: int,
    body: ReasonIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Cancel ONE test that has not reached the lab yet. If it was paid, a
    completed refund record (source_type 'test') is created."""
    _require_roles(current_doctor, FRONT_DESK_ROLES)
    order = db.query(TestOrder).filter(
        TestOrder.id == order_id,
        TestOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Test order not found")
    if order.status not in ("payment_pending", "paid"):
        raise HTTPException(status_code=400, detail="Only tests that have not reached the lab yet can be cancelled")

    refunded = 0.0
    if order.status == "paid" and (order.price or 0) > 0:
        _channel = order.payment_method if order.payment_method in ("cash", "card", "upi") else "cash"
        db.add(Refund(
            patient_id=order.patient_id, hospital_id=order.hospital_id,
            source_type="test", source_id=order.id, amount=order.price,
            channel=_channel, status="pending",
            reason=f"Test cancelled: {order.test_name}. {body.reason}"[:250],
            processed_by=current_doctor.id,
        ))
        refunded = order.price

    order.status = "cancelled"
    order.queued_at = None
    db.commit()

    log_action(
        db, current_doctor,
        action="test_order_cancelled",
        target_type="patient",
        target_id=order.patient_id,
        target_label=order.test_name,
        details=f"Refund Rs.{refunded:.2f}. Reason: {body.reason}"
    )
    return {"cancelled": True, "refunded": refunded}


@router.get("/{patient_id}/test-orders")
def get_patient_test_orders(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES))
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    orders = db.query(TestOrder).filter(
        TestOrder.patient_id == patient_id,
        TestOrder.hospital_id == current_doctor.hospital_id
    ).all()

    return [
        {
            "id": o.id,
            "consultation_id": o.consultation_id,
            "test_name": o.test_name,
            "status": o.status
        }
        for o in orders
    ]

@router.get("/checkin-by-token/{token_number}")
def get_checkin_by_token(
    token_number: str,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES, "pharmacy"))
):
    checkin = db.query(Checkin).filter(
        Checkin.token_number == token_number,
        Checkin.hospital_id == current_doctor.hospital_id
    ).first()
    if not checkin:
        raise HTTPException(status_code=404, detail="Visit not found for this token")
    return {"checkin_id": checkin.id}

@router.get("/{patient_id}/documents")
def get_patient_documents(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES, "pharmacy"))
):
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    log_record_access(db, current_doctor, "patient_documents_viewed", "patient", patient.id, f"Patient {patient.id}")

    documents = []

    checkins = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.hospital_id == current_doctor.hospital_id
    ).order_by(Checkin.created_at.desc()).all()

    for c in checkins:
        # One visit, one token slip: in a multi-doctor visit only the primary
        # check-in (visit_group_id == its own id) is listed. Its slip already
        # covers every doctor in the visit; the extra doctors' sibling
        # check-ins (THB1-XXXX-2, ...) exist only for queue/billing purposes.
        is_group_sibling = c.visit_group_id is not None and c.visit_group_id != c.id
        if not is_group_sibling:
            documents.append({
                "type": "token_slip",
                "label": f"Token Slip — {c.token_number}",
                "ref_id": c.id,
                "extra": c.token_number,
                "date": c.created_at.isoformat() if c.created_at else None,
                "checkin_id": c.id,
                "has_invoice": bool(c.invoice_id)
            })
        if c.invoice_id:
            invoice = db.query(Invoice).filter(Invoice.id == c.invoice_id).first()
            documents.append({
                "type": "invoice",
                "label": f"Invoice — Token {c.token_number}",
                "ref_id": c.invoice_id,
                "extra": None,
                "date": (invoice.generated_at.isoformat() if invoice and invoice.generated_at else c.created_at.isoformat() if c.created_at else None)
            })

    consultations = db.query(Consultation).filter(
        Consultation.patient_id == patient_id,
        Consultation.token_number != None,
        Consultation.is_voided == False
    ).order_by(Consultation.created_at.desc()).all()

    for c in consultations:
        documents.append({
            "type": "prescription",
            "label": f"Prescription — {c.token_number or 'Draft'}",
            "ref_id": c.id,
            "extra": None,
            "date": c.created_at.isoformat() if c.created_at else None
        })

    test_orders = db.query(TestOrder).filter(
        TestOrder.patient_id == patient_id,
        TestOrder.hospital_id == current_doctor.hospital_id,
        TestOrder.status == "verified_released"
    ).order_by(TestOrder.verified_at.desc()).all()

    grouped_by_consultation = {}
    for t in test_orders:
        if t.admission_id:
            _group_key = ("adm", t.admission_id, t.order_batch_id or f"o{t.id}")
        else:
            _group_key = ("opd", t.consultation_id)
        grouped_by_consultation.setdefault(_group_key, []).append(t)

    for consultation_id, orders in grouped_by_consultation.items():
        orders_sorted = sorted(orders, key=lambda o: o.id)
        latest_date = max((o.completed_at or o.verified_at for o in orders if o.completed_at or o.verified_at), default=None)
        test_names = ", ".join(o.test_name for o in orders_sorted)
        documents.append({
            "type": "test_report",
            "label": f"Test Report — {test_names}",
            "is_admission": bool(orders_sorted[0].admission_id),
            "ref_id": orders_sorted[0].id,
            "order_ids": [o.id for o in orders_sorted],
            "extra": None,
            "date": latest_date.isoformat() if latest_date else None
        })

    documents.sort(key=lambda d: d["date"] or "", reverse=True)
    return documents


@router.get("/prescriptions/{consultation_id}/download")
def download_prescription_staff(
    consultation_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value == "lab":
        raise HTTPException(status_code=403, detail="Not authorized to view prescriptions")
    consultation = db.query(Consultation).filter(Consultation.id == consultation_id).first()
    if not consultation:
        raise HTTPException(status_code=404, detail="Prescription not found")

    patient = db.query(Patient).filter(
        Patient.id == consultation.patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Prescription not found")

    doctor = db.query(Doctor).filter(Doctor.id == consultation.doctor_id).first()

    from app.services.pdf_service import generate_prescription_pdf
    pdf_path = generate_prescription_pdf(
        doctor, patient, consultation,
        consultation.token_number or f"consult-{consultation.id}",
        consultation.verify_hash or ""
    )
    from app.utils.audit import stage_action
    stage_action(db, current_doctor, "prescription_pdf_downloaded", "consultation", consultation.id,
                 f"{patient.name} · {consultation.token_number or consultation.id}")
    db.commit()

    from app.utils.pdf_response import pdf_response
    return pdf_response(pdf_path, f"{consultation.token_number or consultation.id}.pdf")


# ---------- Manual duplicate-patient merge tool (interim stopgap) ----------

def _require_reception_staff(current_doctor: Doctor):
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")


def _serialize_merge_request(db: Session, r: PatientMergeRequest):
    primary = db.query(Patient).filter(Patient.id == r.primary_patient_id).first()
    duplicate = db.query(Patient).filter(Patient.id == r.duplicate_patient_id).first()
    return {
        "id": r.id, "status": r.status, "reason": r.reason,
        "primary_patient": {"id": primary.id, "name": primary.name, "phone": primary.phone, "patient_uid": primary.patient_uid} if primary else None,
        "duplicate_patient": {"id": duplicate.id, "name": duplicate.name, "phone": duplicate.phone, "patient_uid": duplicate.patient_uid} if duplicate else None,
        "flagged_at": r.flagged_at.isoformat() if r.flagged_at else None,
        "confirmation_note": r.confirmation_note,
        "confirmed_at": r.confirmed_at.isoformat() if r.confirmed_at else None,
        "merged_at": r.merged_at.isoformat() if r.merged_at else None,
        "unmerged_profile_link_note": r.unmerged_profile_link_note,
    }


@router.post("/merge-requests")
def create_merge_request(body: MergeRequestIn, db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    """Flags two patient records as a suspected duplicate. This is just the
    flag — nothing is merged yet. A phone-confirmed identity check
    (confirm_merge_request) and, separately, an admin's explicit execution
    (execute_merge_request) both have to happen first."""
    _require_reception_staff(current_doctor)
    if body.primary_patient_id == body.duplicate_patient_id:
        raise HTTPException(status_code=400, detail="Cannot merge a patient with themselves")
    primary = db.query(Patient).filter(Patient.id == body.primary_patient_id, Patient.hospital_id == current_doctor.hospital_id, Patient.is_active == True).first()
    duplicate = db.query(Patient).filter(Patient.id == body.duplicate_patient_id, Patient.hospital_id == current_doctor.hospital_id, Patient.is_active == True).first()
    if not primary or not duplicate:
        raise HTTPException(status_code=404, detail="One or both patients not found")
    if db.query(Admission).filter(Admission.patient_id.in_([primary.id, duplicate.id]), Admission.status == "admitted").first():
        raise HTTPException(status_code=400, detail="Cannot flag a merge while either patient has an active admission — complete/discharge first")

    req = PatientMergeRequest(
        hospital_id=current_doctor.hospital_id, primary_patient_id=primary.id, duplicate_patient_id=duplicate.id,
        reason=(body.reason or "").strip() or None, flagged_by=current_doctor.id,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    log_action(db, current_doctor, action="patient_merge_flagged", target_type="patient", target_id=primary.id,
               target_label=f"{primary.name} <- {duplicate.name}", details=req.reason or "")
    return _serialize_merge_request(db, req)


@router.get("/merge-requests")
def list_merge_requests(status: Optional[str] = None, db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    _require_reception_staff(current_doctor)
    query = db.query(PatientMergeRequest).filter(PatientMergeRequest.hospital_id == current_doctor.hospital_id)
    if status:
        query = query.filter(PatientMergeRequest.status == status)
    reqs = query.order_by(PatientMergeRequest.flagged_at.desc()).all()
    return [_serialize_merge_request(db, r) for r in reqs]


@router.post("/merge-requests/{request_id}/confirm")
def confirm_merge_request(request_id: int, body: MergeConfirmIn, db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    """Logs the phone-based confirmation with the patient — required before
    an admin can execute the actual merge."""
    _require_reception_staff(current_doctor)
    if not body.confirmation_note.strip():
        raise HTTPException(status_code=400, detail="A confirmation note is required — describe what was confirmed with the patient by phone")
    req = db.query(PatientMergeRequest).filter(PatientMergeRequest.id == request_id, PatientMergeRequest.hospital_id == current_doctor.hospital_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Merge request not found")
    if req.status != "pending_confirmation":
        raise HTTPException(status_code=400, detail="This request is not awaiting confirmation")
    req.status = "confirmed"
    req.confirmation_note = body.confirmation_note.strip()
    req.confirmed_by = current_doctor.id
    req.confirmed_at = now_ist_naive()
    db.commit()
    return _serialize_merge_request(db, req)


@router.post("/merge-requests/{request_id}/cancel")
def cancel_merge_request(request_id: int, db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    _require_reception_staff(current_doctor)
    req = db.query(PatientMergeRequest).filter(PatientMergeRequest.id == request_id, PatientMergeRequest.hospital_id == current_doctor.hospital_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Merge request not found")
    if req.status in ("merged", "cancelled"):
        raise HTTPException(status_code=400, detail="This request is already closed")
    req.status = "cancelled"
    db.commit()
    return _serialize_merge_request(db, req)


@router.post("/merge-requests/{request_id}/execute")
def execute_merge_request(request_id: int, db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    """The actual, irreversible merge — restricted to admin even
    though flagging/confirming is open to reception, since this repoints
    history across the whole record. The duplicate is never hard-deleted:
    every table below gets its patient_id repointed to the primary, then
    the duplicate row itself is soft-marked is_active=False with
    merged_into_id set, so it stays in the DB for audit history."""
    if current_doctor.role.value not in ["admin"]:
        raise HTTPException(status_code=403, detail="Only an admin can execute a patient merge")
    req = db.query(PatientMergeRequest).filter(PatientMergeRequest.id == request_id, PatientMergeRequest.hospital_id == current_doctor.hospital_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Merge request not found")
    if req.status != "confirmed":
        raise HTTPException(status_code=400, detail="This request must be phone-confirmed before it can be executed")

    primary_id, duplicate_id = req.primary_patient_id, req.duplicate_patient_id
    primary = db.query(Patient).filter(Patient.id == primary_id).first()
    duplicate = db.query(Patient).filter(Patient.id == duplicate_id).first()
    if not primary or not duplicate or not primary.is_active or not duplicate.is_active:
        raise HTTPException(status_code=400, detail="One or both patient records are no longer available to merge")
    if db.query(Admission).filter(Admission.patient_id.in_([primary_id, duplicate_id]), Admission.status == "admitted").first():
        raise HTTPException(status_code=400, detail="Cannot execute a merge while either patient has an active admission")

    # Straightforward repoints — no uniqueness constraints on patient_id in any of these.
    for model in (Admission, AdmissionReferral, Checkin, Consultation, VisitFeedback, Invoice, MedicineOrder, OpdCharge, OpdReferral, Refund, TestOrder, InviteStatus, PatientAllergy, CreditDebitNote):
        db.query(model).filter(model.patient_id == duplicate_id).update({model.patient_id: primary_id}, synchronize_session=False)
    db.query(CrossHospitalReferral).filter(CrossHospitalReferral.origin_patient_id == duplicate_id).update(
        {CrossHospitalReferral.origin_patient_id: primary_id}, synchronize_session=False
    )

    # patient_profile_links has a unique constraint on patient_id — only
    # repoint if the primary doesn't already have its own portal link;
    # otherwise leave it on the now-inactive duplicate and flag it for
    # manual follow-up rather than risk a constraint violation.
    unmerged_note = None
    dup_link = db.query(PatientProfileLink).filter(PatientProfileLink.patient_id == duplicate_id).first()
    if dup_link:
        primary_has_link = db.query(PatientProfileLink).filter(PatientProfileLink.patient_id == primary_id).first()
        if not primary_has_link:
            dup_link.patient_id = primary_id
        else:
            unmerged_note = "Duplicate record had its own linked portal account, which was not carried over since the primary already has one — review manually if needed."

    for _field in ("past_history", "current_medicines"):
        _both = [v for v in (getattr(primary, _field), getattr(duplicate, _field)) if v]
        setattr(primary, _field, "\n".join(dict.fromkeys(_both)) or None)

    duplicate.is_active = False
    duplicate.merged_into_id = primary_id
    req.status = "merged"
    req.merged_by = current_doctor.id
    req.merged_at = now_ist_naive()
    req.unmerged_profile_link_note = unmerged_note
    db.commit()

    log_action(db, current_doctor, action="patient_merge_executed", target_type="patient", target_id=primary_id,
               target_label=f"{primary.name} <- {duplicate.name}", details=unmerged_note or "")
    return _serialize_merge_request(db, req)


VALID_ALLERGY_SEVERITIES = {"mild", "moderate", "severe"}


@router.get("/{patient_id}/allergies")
def list_patient_allergies(patient_id: int, current_doctor: Doctor = Depends(require_roles(*CLINICAL_FRONT_ROLES)), db: Session = Depends(get_db)):
    patient = db.query(Patient).filter(Patient.id == patient_id, Patient.hospital_id == current_doctor.hospital_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    rows = db.query(PatientAllergy).filter(PatientAllergy.patient_id == patient_id).order_by(PatientAllergy.noted_at.desc()).all()
    out = []
    for r in rows:
        noter = db.query(Doctor).filter(Doctor.id == r.noted_by).first()
        out.append({
            "id": r.id, "allergen": r.allergen, "reaction": r.reaction, "severity": r.severity,
            "is_active": r.is_active, "noted_by_name": f"{noter.title} {noter.name}" if noter else None,
            "noted_at": r.noted_at.isoformat() if r.noted_at else None,
        })
    return out


@router.post("/{patient_id}/allergies")
def add_patient_allergy(patient_id: int, body: PatientAllergyIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized to record an allergy")
    patient = db.query(Patient).filter(Patient.id == patient_id, Patient.hospital_id == current_doctor.hospital_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    if not (body.allergen or "").strip():
        raise HTTPException(status_code=400, detail="Allergen is required")
    severity = body.severity if body.severity in VALID_ALLERGY_SEVERITIES else "moderate"
    allergy = PatientAllergy(
        patient_id=patient_id, hospital_id=current_doctor.hospital_id,
        allergen=body.allergen.strip(), reaction=(body.reaction or "").strip() or None,
        severity=severity, noted_by=current_doctor.id,
    )
    db.add(allergy)
    db.commit()
    db.refresh(allergy)
    return {"id": allergy.id, "message": "Allergy recorded"}


@router.patch("/{patient_id}/allergies/{allergy_id}/retract")
def retract_patient_allergy(patient_id: int, allergy_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    allergy = db.query(PatientAllergy).filter(
        PatientAllergy.id == allergy_id, PatientAllergy.patient_id == patient_id,
        PatientAllergy.hospital_id == current_doctor.hospital_id,
    ).first()
    if not allergy:
        raise HTTPException(status_code=404, detail="Allergy record not found")
    allergy.is_active = False
    db.commit()
    log_action(db, current_doctor, action="allergy_retracted", target_type="patient", target_id=patient_id)
    return {"message": "Allergy retracted"}