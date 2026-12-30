import secrets
import re
from datetime import datetime, date as date_cls, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from app.utils.pdf_response import pdf_response
from sqlalchemy.orm import Session
from sqlalchemy import func as sa_func

from app.database import get_db
from app.models.admission import Admission, AdmissionMedicationOrder, AdmissionMedicationAdministration, AdmissionCharge, AdmissionMedicationReturn
from app.models.admission_ward_type import AdmissionWardType
from app.models.admission_room import AdmissionRoom
from app.models.admission_ward_stay import AdmissionWardStay
from app.models.admission_referral import AdmissionReferral
from app.models.patient import Patient
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.hospital_medicine import HospitalMedicine
from app.models.test_order import TestOrder
from app.models.test_catalog import TestCatalogItem
from app.models.radiology_order import RadiologyOrder
from app.models.radiology_form_f import RadiologyFormF
from app.models.invoice import Invoice
from app.models.notification import Notification
from app.models.admission_deposit import AdmissionDeposit, AdmissionDepositTopupRequest
from app.models.admission_consent import AdmissionConsent
from app.models.admission_progress_note import AdmissionProgressNote
from app.models.admission_vitals import AdmissionVitals
from app.models.patient_allergy import PatientAllergy
from app.models.credit_debit_note import CreditDebitNote
from app.models.refund import Refund
from app.schemas.admission import (
    AdmitPatientIn, AddMedicationOrderIn, AddChargeIn, AddAdmissionTestIn, DischargeIn, CollectBalanceIn,
    WardTypeCreateIn, WardTypeOut, UpdateDiagnosisIn, RequestWardChangeIn, ChangeWardIn, SendToAdmissionIn,
    TopupRequestIn, CollectTopupIn, ReturnMedicationIn, AdministerMedicationIn, EmergencyAlertIn,
    ProfessionalFeeIn, VALID_ADMISSION_TYPES, AdmissionConsentIn, VALID_CONSENT_TYPES, VALID_DISCHARGE_TYPES,
    VALID_WARD_CATEGORIES, ProgressNoteIn, EmergencyAdmitIn, RoomCreateIn, RoomOut,
    AdmissionVitalsIn, AddAdmissionRadiologyOrderIn,
)
from app.models.consultation import Consultation
from app.models.doctor import UserRole
from app.utils.auth import get_current_doctor, ist_today
from app.utils.plan_gate import require_feature, hospital_has_feature
from app.utils.timezone import now_ist_naive, ist_day_bounds, IST, parse_to_ist_naive
from app.utils.audit import log_action, stage_action, log_record_access
from app.utils.roles import require_roles, effective_role, ADMISSION_ROLES
from app.utils import scoped
from app.routers.patients import generate_patient_uid, generate_url_token
from sqlalchemy.exc import IntegrityError
from app.utils.inventory import deduct_stock_fefo, sellable_stock, restock_to_batches
from app.utils.notify import notify_ward_change_request, notify_emergency_alert, notify_admission_medicines_ordered, notify_admission_tests_ordered, notify_discharge_order_placed, notify_critical_vitals, notify_critical_vitals_escalation, resolve_notification, resolve_notifications_for_link
from app.config import settings
from app.utils.receipts import next_receipt_number, next_note_number, generate_verify_hash
from app.utils.gst import apply_gst
from app.services.pdf_service import generate_invoice_pdf
import json
import os

# Growth+ only. Applies to EVERY endpoint in this router (wards, admit, emergency,
# meds, vitals, charges, discharge, TPA...). Foundation hospitals get a 403.
router = APIRouter(
    prefix="/admissions",
    tags=["admissions"],
    dependencies=[Depends(require_feature("ipd", "IPD / Admissions"))],
)


def _days_admitted(admission: Admission) -> int:
    end = admission.discharge_date or now_ist_naive()
    days = (end.date() - admission.admission_date.date()).days + 1
    return max(days, 1)


def _current_daily_rate(db: Session, admission: Admission) -> float:
    """The rate to actually bill at — uses the ward type's CURRENT daily_charge if it
    still exists (so an admin's mid-stay rate change is honored at billing time),
    falling back to the snapshot taken at admit time otherwise."""
    if admission.ward_type_id:
        wt = db.query(AdmissionWardType).filter(AdmissionWardType.id == admission.ward_type_id).first()
        if wt:
            return wt.daily_charge
    return admission.daily_room_charge


def _room_charge_breakdown(db: Session, admission: Admission):
    """Returns (breakdown_list, total). Sums each ward-stay segment's own
    (days * daily_charge) rather than applying the current ward's rate to the
    whole admission — so a mid-stay move to/from ICU only re-rates the days
    actually spent there."""
    if admission.admission_type == "day_care":
        # Day-care/short-stay never accrues overnight bed-night charges —
        # everything else (medicine, tests, procedures, professional fee)
        # still bills normally.
        return [], 0.0

    stays = db.query(AdmissionWardStay).filter(
        AdmissionWardStay.admission_id == admission.id
    ).order_by(AdmissionWardStay.start_date.asc()).all()

    if not stays:
        # Admissions created before this feature existed have no segments — fall back
        # to the old single-rate calculation so their bills don't break.
        days = _days_admitted(admission)
        rate = _current_daily_rate(db, admission)
        return [{"ward": admission.ward, "bed_number": admission.bed_number, "days": days,
                 "daily_charge": rate, "amount": days * rate, "start_date": admission.admission_date.isoformat(),
                 "end_date": admission.discharge_date.isoformat() if admission.discharge_date else None,
                 "ward_type_id": admission.ward_type_id}], days * rate

    # Emergency Ward is never billed by the day — a patient there has NO
    # room charge at all until they're actually moved into a real ward
    # (see change_ward). Resolved from each segment's ward type at billing
    # time (not just admission.ward_type_id) so this is correct per-segment
    # even across several ward changes in one stay.
    ward_type_ids = {s.ward_type_id for s in stays if s.ward_type_id}
    emergency_ward_type_ids = {
        wt.id for wt in db.query(AdmissionWardType).filter(AdmissionWardType.id.in_(ward_type_ids)).all()
        if wt.is_emergency_ward
    } if ward_type_ids else set()

    breakdown = []
    total = 0.0
    last_index = len(stays) - 1
    for i, s in enumerate(stays):
        seg_end = s.end_date or admission.discharge_date or now_ist_naive()
        days = (seg_end.date() - s.start_date.date()).days
        if i == last_index:
            days += 1  # the current/last segment's start day counts as a full day, same convention as before
        days = max(days, 0)
        is_emergency_segment = s.ward_type_id in emergency_ward_type_ids
        amount = s.daily_charge if is_emergency_segment else days * s.daily_charge
        breakdown.append({
            "ward": s.ward_name, "bed_number": s.bed_number, "days": days,
            "daily_charge": s.daily_charge,
            "amount": amount, "start_date": s.start_date.isoformat(), "end_date": s.end_date.isoformat() if s.end_date else None,
            "ward_type_id": s.ward_type_id, "is_emergency": is_emergency_segment,
        })
        total += amount
    return breakdown, total


def _room_total(db: Session, admission: Admission) -> float:
    _, total = _room_charge_breakdown(db, admission)
    return total


def _ward_type_initials(name: str) -> str:
    import re
    words = [w for w in re.split(r"\s+", name.strip()) if w]
    if len(words) > 1:
        return "".join(w[0] for w in words).upper()[:4]
    return re.sub(r"[^A-Za-z]", "", name)[:3].upper() or "WD"


def _bed_labels_for_ward_type(db: Session, wt: AdmissionWardType) -> list[str]:
    # Beds are generated per-room now ("101-1", "101-2", "102-1"...), not as
    # one flat sequential range under the ward — a room's own number prefixes
    # its beds, so two rooms in the same ward can never collide. Rooms are
    # ordered by id (creation order) so labels stay stable as more get added.
    rooms = db.query(AdmissionRoom).filter(AdmissionRoom.ward_type_id == wt.id).order_by(AdmissionRoom.id).all()
    labels = []
    for room in rooms:
        labels.extend(f"{room.room_number}-{i}" for i in range(1, room.beds_count + 1))
    return labels


def _recompute_total_beds(db: Session, wt: AdmissionWardType):
    """Keeps admission_ward_types.total_beds in sync with the sum of its
    rooms' beds_count. Called after every room add/edit/delete."""
    total = db.query(AdmissionRoom).filter(AdmissionRoom.ward_type_id == wt.id).with_entities(
        sa_func.coalesce(sa_func.sum(AdmissionRoom.beds_count), 0)
    ).scalar()
    wt.total_beds = total or 0


def _room_out(db: Session, room: AdmissionRoom) -> RoomOut:
    """Per-room occupied/vacant, computed from bed labels ("{room_number}-{n}")
    on currently-admitted patients in this room's ward type — each room needs
    its own vacancy count so the Ward Vacancy overview can show one card per
    room instead of one merged card per ward type."""
    occupied = db.query(Admission).filter(
        Admission.ward_type_id == room.ward_type_id, Admission.status == "admitted",
        Admission.bed_number.like(f"{room.room_number}-%"),
    ).count()
    return RoomOut(
        id=room.id, ward_type_id=room.ward_type_id, room_number=room.room_number,
        room_name=room.room_name, room_type=room.room_type, daily_charge=room.daily_charge,
        beds_count=room.beds_count, occupied=occupied, vacant=max(room.beds_count - occupied, 0),
    )


def _get_admission_or_404(db: Session, admission_token: str, hospital_id: int) -> Admission:
    a = db.query(Admission).filter(Admission.public_token == admission_token, Admission.hospital_id == hospital_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Admission not found")
    return a


def _pending_outbound_referral_summary(db: Session, a: Admission):
    if not a.pending_outbound_referral_id:
        return None
    from app.models.cross_hospital_referral import CrossHospitalReferral
    r = db.query(CrossHospitalReferral).filter(CrossHospitalReferral.id == a.pending_outbound_referral_id).first()
    if not r or r.status not in ["pending", "departed"]:
        return None
    to_h = db.query(Hospital).filter(Hospital.id == r.to_hospital_id).first()
    return {"id": r.id, "to_hospital_name": to_h.name if to_h else "Unknown", "status": r.status}


def _received_via_referral_summary(db: Session, a: Admission):
    if not a.received_via_referral_id:
        return None
    from app.models.cross_hospital_referral import CrossHospitalReferral
    r = db.query(CrossHospitalReferral).filter(CrossHospitalReferral.id == a.received_via_referral_id).first()
    if not r:
        return None
    from_h = db.query(Hospital).filter(Hospital.id == r.from_hospital_id).first()
    return {"id": r.id, "from_hospital_name": from_h.name if from_h else "Unknown", "clinical_note": r.clinical_note, "chain_id": r.chain_id}


@router.get("/last-diagnosis/{patient_id}")
def last_diagnosis(patient_id: int, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    """Suggests a starting diagnosis from the patient's most recent consultation.
    Purely a convenience prefill — diagnosis is still required and freely editable on admit."""
    last = db.query(Consultation).join(Patient, Consultation.patient_id == Patient.id).filter(
        Consultation.patient_id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id,
    ).order_by(Consultation.created_at.desc()).first()
    return {"diagnosis": last.diagnosis if last and last.diagnosis else None}

@router.patch("/{admission_id}/diagnosis")
def update_diagnosis(admission_id: str, body: UpdateDiagnosisIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    require_roles("doctor", "nurse", "receptionist", "assistant", "admin")(current_doctor)
    if not body.diagnosis.strip():
        raise HTTPException(status_code=400, detail="Diagnosis cannot be empty")
    admission = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    old_diagnosis = admission.diagnosis
    admission.diagnosis = body.diagnosis.strip()
    stage_action(
        db, current_doctor, action="admission_diagnosis_updated", target_type="admission", target_id=admission.id,
        target_label=f"Admission {admission.public_token}",
        details=json.dumps({"before": (old_diagnosis or "")[:300], "after": admission.diagnosis[:300]}),
    )
    db.commit()
    return {"message": "Diagnosis updated", "diagnosis": admission.diagnosis}


@router.post("")
def admit_patient(body: AdmitPatientIn, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    patient = db.query(Patient).filter(Patient.id == body.patient_id, Patient.hospital_id == current_doctor.hospital_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    already_admitted = db.query(Admission).filter(Admission.patient_id == patient.id, Admission.status == "admitted").first()
    if already_admitted:
        raise HTTPException(status_code=400, detail="This patient is already admitted")

    from app.models.checkin import Checkin
    checked_in_today = db.query(Checkin).filter(
        Checkin.patient_id == patient.id, Checkin.visit_date == ist_today()
    ).first()
    if not checked_in_today:
        raise HTTPException(status_code=400, detail="This patient must be physically checked in today (an active token) before they can be admitted")

    referral = db.query(AdmissionReferral).filter(
        AdmissionReferral.patient_id == patient.id, AdmissionReferral.status == "pending"
    ).first()
    if not referral:
        raise HTTPException(status_code=400, detail="A doctor must send this patient for admission before reception can process it")

    ward_name = body.ward
    daily_charge = body.daily_room_charge
    ward_type_id = None

    if not (body.diagnosis or "").strip():
        raise HTTPException(status_code=400, detail="Diagnosis is required")

    admission_type = (body.admission_type or "planned").strip().lower()
    if admission_type not in VALID_ADMISSION_TYPES:
        raise HTTPException(status_code=400, detail="Invalid admission type")

    if body.admitting_doctor_id:
        admitting_doctor = db.query(Doctor).filter(
            Doctor.id == body.admitting_doctor_id, Doctor.hospital_id == current_doctor.hospital_id
        ).first()
        if not admitting_doctor:
            raise HTTPException(status_code=404, detail="Admitting doctor not found")
        admitting_doctor_id = admitting_doctor.id
    else:
        last_consultation = db.query(Consultation).filter(
            Consultation.patient_id == patient.id
        ).order_by(Consultation.created_at.desc()).first()
        if not last_consultation:
            raise HTTPException(status_code=400, detail="No consultation history found for this patient — please select the admitting doctor manually")
        admitting_doctor_id = last_consultation.doctor_id

    if body.ward_type_id:
        ward_type = db.query(AdmissionWardType).filter(
            AdmissionWardType.id == body.ward_type_id, AdmissionWardType.hospital_id == current_doctor.hospital_id
        ).first()
        if not ward_type:
            raise HTTPException(status_code=404, detail="Ward type not found")
        occupied_labels = {
            a.bed_number for a in db.query(Admission).filter(
                Admission.ward_type_id == ward_type.id, Admission.status == "admitted"
            ).all()
        }
        if len(occupied_labels) >= ward_type.total_beds:
            raise HTTPException(status_code=400, detail=f"No beds available in {ward_type.name}")
        valid_labels = set(_bed_labels_for_ward_type(db, ward_type))
        if not body.bed_number or body.bed_number not in valid_labels:
            raise HTTPException(status_code=400, detail="Please select a valid bed")
        if body.bed_number in occupied_labels:
            raise HTTPException(status_code=400, detail=f"Bed {body.bed_number} is already occupied — pick another")
        ward_name = ward_type.name
        daily_charge = ward_type.daily_charge
        ward_type_id = ward_type.id
    elif not ward_name:
        raise HTTPException(status_code=400, detail="Ward is required")

    if body.deposit_amount < 0:
        raise HTTPException(status_code=400, detail="Deposit cannot be negative")
    if body.deposit_amount > 0 and not body.deposit_payment_method:
        raise HTTPException(status_code=400, detail="Please select how the deposit was collected")

    admission_dt = now_ist_naive()
    if body.admission_date:
        try:
            admission_dt = datetime.fromisoformat(body.admission_date)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid admission date/time")
        if admission_dt.tzinfo is not None:
            # Frontend sends an offset-aware ISO string (e.g. from a datetime-local
            # input) — strip the tzinfo so it compares cleanly against the naive
            # IST timestamps used everywhere else in this codebase, since the offset
            # is expected to already represent IST, not UTC.
            admission_dt = admission_dt.astimezone(IST).replace(tzinfo=None)
        if admission_dt > now_ist_naive():
            raise HTTPException(status_code=400, detail="Admission date/time can't be in the future")

    admission = Admission(
        patient_id=patient.id, hospital_id=current_doctor.hospital_id,
        admitting_doctor_id=admitting_doctor_id, ward=ward_name, ward_type_id=ward_type_id, bed_number=body.bed_number,
        diagnosis=body.diagnosis, daily_room_charge=daily_charge,
        status="admitted", admission_date=admission_dt,
        public_token=secrets.token_urlsafe(16),
        admission_type=admission_type,
    )
    db.add(admission)
    referral.status = "admitted"
    db.query(Notification).filter(
        Notification.hospital_id == current_doctor.hospital_id,
        Notification.link_type == "admission_referral",
        Notification.link_id == patient.id,
    ).update({"is_read": True})
    db.commit()
    db.refresh(admission)

    db.add(AdmissionWardStay(
        admission_id=admission.id, ward_type_id=ward_type_id, ward_name=ward_name,
        bed_number=body.bed_number, daily_charge=daily_charge, start_date=admission.admission_date,
    ))

    if body.deposit_amount > 0:
        db.add(AdmissionDeposit(
            admission_id=admission.id, amount=body.deposit_amount, payment_method=body.deposit_payment_method,
            note="Initial deposit at admission", collected_by=current_doctor.id,
        ))
    db.commit()
    return {"id": admission.public_token, "message": "Patient admitted"}


@router.get("/emergency-ward-status")
def emergency_ward_status(current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Gate check reception must call on every page load — Emergency Intake
    only appears if a ward type is currently flagged as the Emergency Ward.
    Checked against live data on purpose, never assumed/cached client-side."""
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    wt = db.query(AdmissionWardType).filter(
        AdmissionWardType.hospital_id == current_doctor.hospital_id,
        AdmissionWardType.is_emergency_ward == True,
    ).first()
    if not wt:
        return {"available": False}
    occupied = db.query(Admission).filter(Admission.ward_type_id == wt.id, Admission.status == "admitted").count()
    return {
        "available": True,
        "ward_type_id": wt.id,
        "ward_name": wt.name,
        "total_beds": wt.total_beds,
        "occupied": occupied,
        "vacant": max(wt.total_beds - occupied, 0),
    }


@router.post("/emergency", status_code=201)
def admit_emergency(body: EmergencyAdmitIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Fast front door into real IPD Admissions for emergency patients —
    deliberately its own code path, skipping the same-day-checkin and
    prior-referral gates that admit_patient enforces for planned admissions.
    Bed assignment is re-checked at the moment of commit (not earlier in the
    request) so two emergencies arriving seconds apart can never collide on
    the same bed — see the retry loop below."""
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")

    if not (body.reason or "").strip():
        raise HTTPException(status_code=400, detail="Reason is required")

    ward_type = db.query(AdmissionWardType).filter(
        AdmissionWardType.hospital_id == current_doctor.hospital_id,
        AdmissionWardType.is_emergency_ward == True,
    ).first()
    if not ward_type:
        raise HTTPException(status_code=400, detail="No Emergency Ward is configured for this hospital — set one up under Admin first")

    doctor = None
    if body.doctor_id:
        doctor = db.query(Doctor).filter(
            Doctor.id == body.doctor_id,
            Doctor.hospital_id == current_doctor.hospital_id,
            Doctor.role.in_([UserRole.doctor, UserRole.admin]),
            Doctor.is_active == True,
        ).first()
        if not doctor:
            raise HTTPException(status_code=404, detail="Doctor not found")
    # No doctor selected at all is allowed — reception can complete the
    # admission and assign/reassign a doctor once someone's actually
    # present (very common overnight). Falls back to any active doctor at
    # the hospital as a real, reassignable placeholder rather than leaving
    # admitting_doctor_id null, since the column is non-nullable.
    if not doctor:
        doctor = db.query(Doctor).filter(
            Doctor.hospital_id == current_doctor.hospital_id,
            Doctor.role.in_([UserRole.doctor, UserRole.admin]),
            Doctor.is_active == True,
        ).order_by(Doctor.id.asc()).first()
        if not doctor:
            raise HTTPException(status_code=400, detail="No doctor exists at this hospital to assign — add one before using Emergency Intake")

    if body.deposit_amount < 0:
        raise HTTPException(status_code=400, detail="Deposit cannot be negative")
    if body.deposit_amount > 0 and not body.deposit_payment_method:
        raise HTTPException(status_code=400, detail="Please select how the deposit was collected")

    inbound_referral = None
    if body.referral_id:
        from app.models.cross_hospital_referral import CrossHospitalReferral
        inbound_referral = db.query(CrossHospitalReferral).filter(
            CrossHospitalReferral.id == body.referral_id,
            CrossHospitalReferral.to_hospital_id == current_doctor.hospital_id,
        ).first()
        if not inbound_referral:
            raise HTTPException(status_code=404, detail="Referral not found")
        if inbound_referral.status != "departed":
            raise HTTPException(status_code=400, detail="This referral isn't ready for intake yet")
        this_hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
        if this_hospital and not hospital_has_feature(db, this_hospital.id, "ipd"):
            raise HTTPException(status_code=403, detail="Admissions are not part of your hospital's plan. Coordinate with the referring hospital offline.")

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    hospital_code = hospital.hospital_code if hospital else "GEN"

    label = (body.name or "").strip() or f"Unidentified — approx {body.approx_age or '?'}y, {body.approx_gender or 'unknown'}"
    gender = (body.approx_gender or "Other").capitalize()
    if gender not in ["Male", "Female", "Other"]:
        gender = "Other"

    patient = Patient(
        patient_uid=generate_patient_uid(db, current_doctor.hospital_id, hospital_code),
        url_token=generate_url_token(db),
        name=label,
        phone=f"EMRG-{int(now_ist_naive().timestamp())}",
        age=body.approx_age or 0,
        gender=gender,
        hospital_id=current_doctor.hospital_id,
        created_by=current_doctor.id,
        is_emergency_unverified=True,
    )
    db.add(patient)
    db.flush()  # get patient.id without committing yet — a half-failed request must never leave an orphan patient with no admission (see retry loop: patient row only truly commits alongside the admission below)

    valid_labels = _bed_labels_for_ward_type(db, ward_type)
    admission = None
    is_overflow = False
    max_attempts = 8
    for attempt in range(max_attempts):
        occupied_labels = {
            a.bed_number for a in db.query(Admission).filter(
                Admission.ward_type_id == ward_type.id, Admission.status == "admitted"
            ).all()
        }
        free_bed = next((b for b in valid_labels if b not in occupied_labels), None)
        if free_bed:
            bed_number = free_bed
            is_overflow = False
        else:
            # At capacity — assign a clearly labeled, never-reused overflow
            # bed instead of turning the patient away. Suffix by count of
            # overflow beds already used today so labels can't collide or
            # get silently reused later the same day.
            overflow_count_today = db.query(Admission).filter(
                Admission.ward_type_id == ward_type.id,
                Admission.bed_number.like(f"{ward_type.name}-OF-%"),
                Admission.admission_date >= ist_day_bounds(ist_today())[0],
            ).count()
            bed_number = f"{ward_type.name}-OF-{overflow_count_today + 1}"
            is_overflow = True

        candidate = Admission(
            patient_id=patient.id, hospital_id=current_doctor.hospital_id,
            admitting_doctor_id=doctor.id, ward=ward_type.name, ward_type_id=ward_type.id,
            bed_number=bed_number, diagnosis=body.reason.strip(),
            daily_room_charge=ward_type.daily_charge,
            status="admitted", admission_date=now_ist_naive(),
            public_token=secrets.token_urlsafe(16),
            admission_type="transfer_in" if inbound_referral else "emergency",
            received_via_referral_id=inbound_referral.id if inbound_referral else None,
        )
        db.add(candidate)
        try:
            db.commit()
            admission = candidate
            break
        except IntegrityError:
            db.rollback()
            db.add(patient)  # patient row was rolled back with the failed attempt — re-stage it for the next try
            db.flush()
            continue

    if not admission:
        raise HTTPException(status_code=409, detail="Couldn't assign a bed right now — please try again")

    db.refresh(admission)

    db.add(AdmissionWardStay(
        admission_id=admission.id, ward_type_id=ward_type.id, ward_name=ward_type.name,
        bed_number=admission.bed_number, daily_charge=ward_type.daily_charge, start_date=admission.admission_date,
        changed_by=current_doctor.id,
    ))

    if body.deposit_amount > 0:
        db.add(AdmissionDeposit(
            admission_id=admission.id, amount=body.deposit_amount, payment_method=body.deposit_payment_method,
            note="Initial deposit at emergency intake", collected_by=current_doctor.id,
        ))

    log_action(
        db, current_doctor,
        action="emergency_admission",
        target_type="patient",
        target_id=patient.id,
        target_label=f"{patient.name} ({patient.patient_uid})",
        details=f"Admitted to {ward_type.name} bed {admission.bed_number}, assigned to {doctor.title} {doctor.name}" + (" [OVERFLOW]" if is_overflow else "") + f" — {body.reason.strip()}"
    )

    from app.utils.notify import notify_emergency_admission, notify_emergency_assistant_hold
    notify_emergency_admission(
        db, current_doctor.hospital_id, admission.id, patient.name, doctor.id, admission.bed_number,
        is_overflow=is_overflow, reason=body.reason,
        referral_note=inbound_referral.clinical_note if inbound_referral else None,
    )

    from app.models.attendance_coverage import AttendanceCoverage
    from app.models.attendance import AttendanceRecord
    covering_assistant_ids = [
        r[0] for r in db.query(AttendanceRecord.doctor_id).join(
            AttendanceCoverage, AttendanceCoverage.attendance_record_id == AttendanceRecord.id
        ).filter(
            AttendanceRecord.hospital_id == current_doctor.hospital_id,
            AttendanceRecord.date == ist_today(),
            AttendanceRecord.status.in_(["present", "on_break"]),
            AttendanceCoverage.doctor_id == doctor.id
        ).distinct().all()
    ]
    for assistant_id in covering_assistant_ids:
        notify_emergency_assistant_hold(db, current_doctor.hospital_id, admission.id, patient.name, doctor.id, assistant_id, admission.bed_number)

    if inbound_referral:
        inbound_referral.status = "admitted"
        inbound_referral.admitted_at = now_ist_naive()
        inbound_referral.admitted_admission_id = admission.id

        from app.utils.notify import notify_referral_admitted
        initiator = db.query(Doctor).filter(Doctor.id == inbound_referral.initiated_by).first() if inbound_referral.initiated_by else None
        referring_nurse_id = initiator.id if initiator and initiator.role.value == "nurse" else None
        referring_doctor_id = initiator.id if initiator and initiator.role.value == "doctor" else None
        if not referring_doctor_id and inbound_referral.source_admission_id:
            original_admission = db.query(Admission).filter(Admission.id == inbound_referral.source_admission_id).first()
            if original_admission:
                referring_doctor_id = original_admission.admitting_doctor_id
        notify_referral_admitted(
            db, inbound_referral.from_hospital_id, admission.id, patient.name, hospital.name,
            nurse_id=referring_nurse_id, doctor_id=referring_doctor_id,
        )

    db.commit()

    return {
        "admission_id": admission.public_token,
        "patient_id": patient.id,
        "patient_uid": patient.patient_uid,
        "ward_name": ward_type.name,
        "bed_number": admission.bed_number,
        "doctor_name": f"{doctor.title} {doctor.name}",
        "is_overflow": is_overflow,
    }


@router.post("/referrals")
def send_to_admission(body: SendToAdmissionIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor can send a patient for admission")

    patient = db.query(Patient).filter(Patient.id == body.patient_id, Patient.hospital_id == current_doctor.hospital_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    already_admitted = db.query(Admission).filter(Admission.patient_id == patient.id, Admission.status == "admitted").first()
    if already_admitted:
        raise HTTPException(status_code=400, detail="This patient is already admitted")

    existing = db.query(AdmissionReferral).filter(
        AdmissionReferral.patient_id == patient.id, AdmissionReferral.status == "pending"
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="This patient has already been sent for admission")

    from app.models.checkin import Checkin as _CheckinToday
    if not db.query(_CheckinToday.id).filter(
        _CheckinToday.patient_id == patient.id, _CheckinToday.visit_date == ist_today()
    ).first():
        raise HTTPException(status_code=400, detail="This patient must be physically checked in today (an active token) before they can be admitted")

    referral = AdmissionReferral(
        hospital_id=current_doctor.hospital_id, patient_id=patient.id,
        referred_by=current_doctor.id, reason=body.reason,
    )
    db.add(referral)

    # Sending straight to admission is a completed consultation outcome too —
    # same OpdReferral status flip confirm_prescription does, so the patient
    # doesn't sit stuck as "pending" in reception's queue just because the
    # doctor admitted them instead of writing a prescription.
    from app.models.checkin import Checkin
    from app.models.opd_referral import OpdReferral
    todays_checkin = db.query(Checkin).filter(
        Checkin.patient_id == patient.id, Checkin.doctor_id == current_doctor.id, Checkin.visit_date == ist_today()
    ).order_by(Checkin.created_at.desc()).first()
    if todays_checkin:
        opd_referral = db.query(OpdReferral).filter(
            OpdReferral.checkin_id == todays_checkin.id, OpdReferral.status == "pending"
        ).first()
        if opd_referral:
            opd_referral.status = "consulted"

    from app.utils.notify import notify_admission_referral
    notify_admission_referral(
        db, current_doctor.hospital_id, patient.id, patient.name,
        f"{current_doctor.title} {current_doctor.name}", body.reason
    )

    db.commit()
    return {"message": f"{patient.name} sent to reception for admission"}


def _expire_stale_admission_referrals(db: Session, hospital_id: int) -> None:
    """No background scheduler in this codebase — same lazy-sweep pattern as
    _expire_stale_pending_reviews in portal_appointments_staff.py. Runs
    whenever reception loads the referral list: a referral reception never
    acted on within 24 hours auto-expires, since by then the patient either
    came in through some other route or isn't coming — reception shouldn't
    have to keep seeing a stale entry, and the doctor can always re-refer
    the patient fresh if it's still needed."""
    cutoff = now_ist_naive() - timedelta(hours=24)
    stale = db.query(AdmissionReferral).filter(
        AdmissionReferral.hospital_id == hospital_id,
        AdmissionReferral.status == "pending",
        AdmissionReferral.created_at < cutoff,
    ).all()
    for r in stale:
        r.status = "expired"


@router.get("/referrals")
def list_referrals(current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    """Reception's '+ Admit' list — ONLY patients a doctor has actually sent."""
    _expire_stale_admission_referrals(db, current_doctor.hospital_id)
    db.commit()
    referrals = db.query(AdmissionReferral).filter(
        AdmissionReferral.hospital_id == current_doctor.hospital_id, AdmissionReferral.status == "pending"
    ).order_by(AdmissionReferral.created_at.desc()).all()

    out = []
    for r in referrals:
        patient = db.query(Patient).filter(Patient.id == r.patient_id).first()
        doctor = db.query(Doctor).filter(Doctor.id == r.referred_by).first()
        if not patient:
            continue
        out.append({
            "referral_id": r.id, "patient_id": patient.id, "patient_name": patient.name,
            "patient_uid": patient.patient_uid, "phone": patient.phone,
            "referred_by": r.referred_by,
            "referred_by_name": f"{doctor.title} {doctor.name}" if doctor else "Unknown",
            "reason": r.reason, "created_at": r.created_at.isoformat(),
        })
    return out


@router.delete("/referrals/{referral_id}")
def cancel_referral(referral_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    require_roles("doctor", "receptionist", "admin")(current_doctor)
    r = db.query(AdmissionReferral).filter(
        AdmissionReferral.id == referral_id, AdmissionReferral.hospital_id == current_doctor.hospital_id
    ).first()
    if not r:
        raise HTTPException(status_code=404, detail="Referral not found")
    old_status = r.status
    r.status = "cancelled"
    stage_action(
        db, current_doctor, action="admission_referral_cancelled", target_type="admission_referral", target_id=r.id,
        target_label=f"Referral {r.id}",
        details=json.dumps({"before": old_status, "after": "cancelled", "patient_id": r.patient_id}),
    )
    db.commit()
    return {"message": "Referral cancelled"}


@router.post("/{admission_id}/refer")
def refer_to_hospital(admission_id: str, body: dict, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Cross-hospital outbound referral — Scale/Enterprise only, nurse
    (primary) or doctor (fallback). Unrelated to the AdmissionReferral
    table above (that's the same-hospital doctor-to-reception referral).
    Delegates the actual work to referrals.py to avoid duplicating the
    clinical-snapshot/chain logic in two places. Addressed by public_token,
    same convention as every other admission-scoped endpoint on this router."""
    from app.schemas.cross_hospital_referral import InitiateReferralIn
    from app.routers.referrals import (
        _require_scale_or_above, _hospital_or_404, _snapshot_admission_clinical_data,
    )
    from app.models.cross_hospital_referral import CrossHospitalReferral
    from app.utils.notify import notify_referral_incoming

    payload = InitiateReferralIn(**body)

    if effective_role(current_doctor) not in ["nurse", "doctor"]:
        raise HTTPException(status_code=403, detail="Only a nurse or doctor can initiate a referral")

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    _require_scale_or_above(hospital)

    if not (payload.clinical_note or "").strip():
        raise HTTPException(status_code=400, detail="A clinical note (diagnosis, reason, urgency) is required")

    admission = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if not admission:
        raise HTTPException(status_code=404, detail="Admission not found")
    if admission.status != "admitted":
        raise HTTPException(status_code=400, detail="Patient is not currently admitted")
    if admission.pending_outbound_referral_id:
        existing = db.query(CrossHospitalReferral).filter(CrossHospitalReferral.id == admission.pending_outbound_referral_id).first()
        if existing and existing.status in ["pending", "departed"]:
            raise HTTPException(status_code=400, detail="This patient already has an active referral in progress")

    _hospital_or_404(db, payload.to_hospital_id)
    if payload.to_hospital_id == current_doctor.hospital_id:
        raise HTTPException(status_code=400, detail="Cannot refer a patient to your own hospital")

    patient = db.query(Patient).filter(Patient.id == admission.patient_id).first()
    snapshot = _snapshot_admission_clinical_data(db, admission)

    chain_id_source = None
    if admission.received_via_referral_id:
        prior = db.query(CrossHospitalReferral).filter(CrossHospitalReferral.id == admission.received_via_referral_id).first()
        if prior:
            chain_id_source = prior.chain_id

    referral = CrossHospitalReferral(
        chain_id=0,
        from_hospital_id=current_doctor.hospital_id, to_hospital_id=payload.to_hospital_id,
        source_admission_id=admission.id, origin_patient_id=admission.patient_id,
        initiation_type="referral", initiated_by=current_doctor.id,
        patient_name=patient.name if patient else "Unknown", patient_age=patient.age if patient else None,
        patient_gender=patient.gender if patient else None,
        clinical_note=payload.clinical_note.strip(), diagnosis_snapshot=admission.diagnosis,
        vitals_snapshot_json=json.dumps(snapshot["vitals"]),
        medicines_snapshot_json=json.dumps(snapshot["medicines"]),
        tests_snapshot_json=json.dumps(snapshot["visits"]),
        radiology_snapshot_json=json.dumps(snapshot["radiology"]),
        progress_notes_snapshot_json=json.dumps(snapshot["progress_notes"]),
        status="pending", expires_at=now_ist_naive() + timedelta(hours=24),
    )
    db.add(referral)
    db.flush()
    referral.chain_id = chain_id_source or referral.id

    admission.pending_outbound_referral_id = referral.id
    if effective_role(current_doctor) in ("nurse", "doctor"):
        admission.referral_discharge_authorized = True

    to_hospital = db.query(Hospital).filter(Hospital.id == payload.to_hospital_id).first()
    notify_referral_incoming(db, payload.to_hospital_id, referral.id, referral.patient_name, hospital.name)

    from app.utils.notify import notify_referral_sent
    notify_referral_sent(
        db, current_doctor.hospital_id, admission.id, referral.patient_name,
        to_hospital.name if to_hospital else "the receiving hospital",
        f"{current_doctor.title} {current_doctor.name}",
    )

    log_action(
        db, current_doctor, action="referral_initiated", target_type="cross_hospital_referral",
        target_id=referral.id, target_label=f"{referral.patient_name} -> {to_hospital.name if to_hospital else payload.to_hospital_id}",
        details=payload.clinical_note.strip(),
    )

    db.commit()
    return {"referral_id": referral.id, "message": f"Referred to {to_hospital.name if to_hospital else 'hospital'}"}


@router.get("/test-catalog")
def test_catalog_for_ward(current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "assistant", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    from app.models.test_catalog import TestCatalogItem
    items = db.query(TestCatalogItem).filter(
        TestCatalogItem.hospital_id == current_doctor.hospital_id, TestCatalogItem.is_active == True
    ).order_by(TestCatalogItem.name).all()
    return [{"id": t.id, "name": t.name, "fee": t.fee, "category": t.category} for t in items]


@router.get("/radiology-catalog")
def radiology_catalog_for_ward(current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "assistant", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    from app.models.radiology_template import RadiologyTemplate
    if not settings.RADIOLOGY_ENABLED:
        return []
    items = db.query(RadiologyTemplate).filter(
        RadiologyTemplate.hospital_id == current_doctor.hospital_id, RadiologyTemplate.is_active == True
    ).order_by(RadiologyTemplate.name).all()
    return [{"id": t.id, "name": t.name, "study_type": t.study_type, "fee": t.fee} for t in items]

@router.get("/medicine-catalog")
def medicine_catalog_for_ward(dosage_form: str = "", current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "assistant", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    query = db.query(HospitalMedicine).filter(
        HospitalMedicine.hospital_id == current_doctor.hospital_id,
        HospitalMedicine.is_active == True,
    )
    if dosage_form:
        query = query.filter(HospitalMedicine.dosage_forms == dosage_form)
    items = query.order_by(HospitalMedicine.generic_name).all()
    return [
        {
            "id": m.id,
            "display_name": f"{m.brand_name or m.generic_name}" + (f" {m.strength}" if m.strength else ""),
            "generic_name": m.generic_name,
            "strength": m.strength,
            "price": (m.price_per_pack or 0) / m.pack_size if m.billing_mode == "per_pack" and m.pack_size else (m.price or m.price_per_pack or 0),
            "dosage_forms": m.dosage_forms,
            "pack_size": m.pack_size or 1,
        }
        for m in items
    ]


@router.get("/ward-types/{ward_type_id}/beds")
def list_ward_type_beds(ward_type_id: int, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    """Auto-generated bed labels (e.g. GEN-1, GEN-2...) — admin only sets the bed COUNT,
    labels/numbering are computed, never manually entered."""
    wt = db.query(AdmissionWardType).filter(
        AdmissionWardType.id == ward_type_id, AdmissionWardType.hospital_id == current_doctor.hospital_id
    ).first()
    if not wt:
        raise HTTPException(status_code=404, detail="Ward type not found")

    occupied_labels = {
        a.bed_number for a in db.query(Admission).filter(
            Admission.ward_type_id == wt.id, Admission.status == "admitted"
        ).all()
    }
    labels = _bed_labels_for_ward_type(db, wt)
    return [{"label": l, "occupied": l in occupied_labels} for l in labels]


@router.get("/ward-types", response_model=list[WardTypeOut])
def list_ward_types(current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    types = db.query(AdmissionWardType).filter(AdmissionWardType.hospital_id == current_doctor.hospital_id).order_by(AdmissionWardType.name).all()
    out = []
    for t in types:
        occupied = db.query(Admission).filter(Admission.ward_type_id == t.id, Admission.status == "admitted").count()
        room_rows = db.query(AdmissionRoom).filter(AdmissionRoom.ward_type_id == t.id).order_by(AdmissionRoom.id).all()
        rooms = [_room_out(db, r) for r in room_rows]
        out.append(WardTypeOut(id=t.id, name=t.name, total_beds=t.total_beds, daily_charge=t.daily_charge, default_deposit=t.default_deposit, is_icu=t.is_icu, is_ot=t.is_ot, ot_charge=t.ot_charge, category=t.category, is_emergency_ward=t.is_emergency_ward, occupied=occupied, vacant=max(t.total_beds - occupied, 0), rooms=rooms))
    return out


def _clear_other_emergency_ward_flags(db: Session, hospital_id: int, keep_id: int = None):
    """Only one ward type per hospital can be the Emergency Ward — clear the
    flag everywhere else before/when setting it on a new one."""
    q = db.query(AdmissionWardType).filter(
        AdmissionWardType.hospital_id == hospital_id,
        AdmissionWardType.is_emergency_ward == True,
    )
    if keep_id is not None:
        q = q.filter(AdmissionWardType.id != keep_id)
    q.update({"is_emergency_ward": False})


@router.post("/ward-types", response_model=WardTypeOut)
def create_ward_type(body: WardTypeCreateIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    if body.daily_charge < 0 or body.default_deposit < 0:
        raise HTTPException(status_code=400, detail="Values cannot be negative")
    category = (body.category or "general").strip().lower()
    if category not in VALID_WARD_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid ward category")
    # total_beds starts at 0 — it's derived from rooms added afterwards via
    # POST /ward-types/{id}/rooms, not set directly here.
    wt = AdmissionWardType(hospital_id=current_doctor.hospital_id, name=body.name.strip(), total_beds=0, daily_charge=body.daily_charge, default_deposit=body.default_deposit, is_icu=body.is_icu, is_ot=body.is_ot, ot_charge=body.ot_charge, category=category, is_emergency_ward=body.is_emergency_ward, bed_prefix=_ward_type_initials(body.name.strip()))
    db.add(wt)
    db.flush()
    if body.is_emergency_ward:
        _clear_other_emergency_ward_flags(db, current_doctor.hospital_id, keep_id=wt.id)
    db.commit()
    db.refresh(wt)
    return WardTypeOut(id=wt.id, name=wt.name, total_beds=wt.total_beds, daily_charge=wt.daily_charge, default_deposit=wt.default_deposit, is_icu=wt.is_icu, is_ot=wt.is_ot, ot_charge=wt.ot_charge, category=wt.category, is_emergency_ward=wt.is_emergency_ward, occupied=0, vacant=wt.total_beds, rooms=[])

@router.put("/ward-types/{ward_type_id}", response_model=WardTypeOut)
def update_ward_type(ward_type_id: int, body: WardTypeCreateIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    wt = db.query(AdmissionWardType).filter(AdmissionWardType.id == ward_type_id, AdmissionWardType.hospital_id == current_doctor.hospital_id).first()
    if not wt:
        raise HTTPException(status_code=404, detail="Ward type not found")
    if body.daily_charge < 0 or body.default_deposit < 0:
        raise HTTPException(status_code=400, detail="Values cannot be negative")
    occupied = db.query(Admission).filter(Admission.ward_type_id == wt.id, Admission.status == "admitted").count()
    category = (body.category or "general").strip().lower()
    if category not in VALID_WARD_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid ward category")
    # bed_prefix is intentionally NOT updated when the name changes — it stays
    # frozen at whatever it was set to on creation, so renaming a ward never
    # reshuffles or orphans its already-assigned bed numbers. total_beds is
    # untouched here too — it's only ever changed via the rooms endpoints.
    wt.name = body.name.strip()
    wt.daily_charge = body.daily_charge
    wt.default_deposit = body.default_deposit
    wt.is_icu = body.is_icu
    wt.is_ot = body.is_ot
    wt.ot_charge = body.ot_charge
    wt.category = category
    wt.is_emergency_ward = body.is_emergency_ward
    if body.is_emergency_ward:
        _clear_other_emergency_ward_flags(db, current_doctor.hospital_id, keep_id=wt.id)
    db.commit()
    room_rows = db.query(AdmissionRoom).filter(AdmissionRoom.ward_type_id == wt.id).order_by(AdmissionRoom.id).all()
    rooms = [_room_out(db, r) for r in room_rows]
    return WardTypeOut(id=wt.id, name=wt.name, total_beds=wt.total_beds, daily_charge=wt.daily_charge, default_deposit=wt.default_deposit, is_icu=wt.is_icu, is_ot=wt.is_ot, ot_charge=wt.ot_charge, category=wt.category, is_emergency_ward=wt.is_emergency_ward, occupied=occupied, vacant=max(wt.total_beds - occupied, 0), rooms=rooms)


@router.delete("/ward-types/{ward_type_id}")
def delete_ward_type(ward_type_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    wt = db.query(AdmissionWardType).filter(AdmissionWardType.id == ward_type_id, AdmissionWardType.hospital_id == current_doctor.hospital_id).first()
    if not wt:
        raise HTTPException(status_code=404, detail="Ward type not found")
    in_use = db.query(Admission).filter(Admission.ward_type_id == wt.id, Admission.status == "admitted").count()
    if in_use > 0:
        raise HTTPException(status_code=400, detail=f"Cannot delete — {in_use} patient(s) currently admitted under this ward type")
    from app.models.attendance_coverage import AttendanceCoverage
    db.query(AdmissionWardStay).filter(AdmissionWardStay.ward_type_id == wt.id).update({"ward_type_id": None}, synchronize_session=False)
    db.query(Admission).filter(Admission.ward_type_id == wt.id).update({"ward_type_id": None}, synchronize_session=False)
    db.query(AttendanceCoverage).filter(AttendanceCoverage.ward_type_id == wt.id).update({"ward_type_id": None}, synchronize_session=False)
    db.flush()
    db.query(AdmissionRoom).filter(AdmissionRoom.ward_type_id == wt.id).delete()
    db.delete(wt)
    db.commit()
    return {"message": "Ward type deleted"}


def _next_auto_room_number(db: Session, ward_type_id: int) -> str:
    """Room number is left blank on the form in the common case — it's still
    the key bed labels are built from ("{room_number}-{n}"), so one gets
    generated here rather than leaving it empty. Picks the next unused small
    integer so auto-numbered rooms read as plain "1", "2", "3"..."""
    existing = {
        r.room_number for r in db.query(AdmissionRoom.room_number).filter(AdmissionRoom.ward_type_id == ward_type_id).all()
    }
    n = 1
    while str(n) in existing:
        n += 1
    return str(n)


VALID_ROOM_TYPES = {"general", "private"}


@router.post("/ward-types/{ward_type_id}/rooms", response_model=RoomOut, status_code=201)
def add_room(ward_type_id: int, body: RoomCreateIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    wt = db.query(AdmissionWardType).filter(AdmissionWardType.id == ward_type_id, AdmissionWardType.hospital_id == current_doctor.hospital_id).first()
    if not wt:
        raise HTTPException(status_code=404, detail="Ward type not found")

    room_type = (body.room_type or "general").strip().lower()
    if room_type not in VALID_ROOM_TYPES:
        raise HTTPException(status_code=400, detail="Room type must be 'general' or 'private'")

    room_number = (body.room_number or "").strip()
    room_name = (body.room_name or "").strip() or None
    if not room_number:
        room_number = _next_auto_room_number(db, ward_type_id)

    if body.beds_count < 1:
        raise HTTPException(status_code=400, detail="A room needs at least 1 bed")

    dup_number = db.query(AdmissionRoom).filter(
        AdmissionRoom.ward_type_id == ward_type_id, AdmissionRoom.room_number == room_number
    ).first()
    if dup_number:
        raise HTTPException(status_code=400, detail=f"Room number {room_number} already exists in this ward")
    if room_name:
        dup_name = db.query(AdmissionRoom).filter(
            AdmissionRoom.ward_type_id == ward_type_id, AdmissionRoom.room_name == room_name
        ).first()
        if dup_name:
            raise HTTPException(status_code=400, detail=f"Room name '{room_name}' already exists in this ward")

    from app.utils.plan_gate import check_beds
    check_beds(db, current_doctor.hospital_id, body.beds_count)
    daily_charge = body.daily_charge
    if room_type == "private":
        if daily_charge is None or daily_charge < 0:
            raise HTTPException(status_code=400, detail="Private rooms need their own daily charge")
    else:
        if daily_charge is not None and daily_charge < 0:
            raise HTTPException(status_code=400, detail="Daily charge cannot be negative")

    room = AdmissionRoom(
        hospital_id=current_doctor.hospital_id, ward_type_id=ward_type_id,
        room_number=room_number, room_name=room_name, room_type=room_type,
        daily_charge=daily_charge, beds_count=body.beds_count,
    )
    db.add(room)
    db.flush()
    _recompute_total_beds(db, wt)
    db.commit()
    db.refresh(room)
    return _room_out(db, room)


@router.put("/ward-types/{ward_type_id}/rooms/{room_id}", response_model=RoomOut)
def update_room(ward_type_id: int, room_id: int, body: RoomCreateIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    wt = db.query(AdmissionWardType).filter(AdmissionWardType.id == ward_type_id, AdmissionWardType.hospital_id == current_doctor.hospital_id).first()
    if not wt:
        raise HTTPException(status_code=404, detail="Ward type not found")
    room = db.query(AdmissionRoom).filter(AdmissionRoom.id == room_id, AdmissionRoom.ward_type_id == ward_type_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    # room_type/room_name/daily_charge are None when the caller didn't send
    # them (e.g. the older quick-add panel inside Manage Rooms only ever
    # sends room_number/beds_count) — fall back to the room's existing
    # values rather than clobbering them with a schema default.
    room_type = (body.room_type if body.room_type is not None else room.room_type) or "general"
    room_type = room_type.strip().lower()
    if room_type not in VALID_ROOM_TYPES:
        raise HTTPException(status_code=400, detail="Room type must be 'general' or 'private'")

    room_number = (body.room_number or "").strip()
    if not room_number:
        room_number = room.room_number
    room_name = (body.room_name or "").strip() or None if "room_name" in body.model_fields_set else room.room_name

    if body.beds_count < 1:
        raise HTTPException(status_code=400, detail="A room needs at least 1 bed")
    dup_number = db.query(AdmissionRoom).filter(
        AdmissionRoom.ward_type_id == ward_type_id, AdmissionRoom.room_number == room_number, AdmissionRoom.id != room_id
    ).first()
    if dup_number:
        raise HTTPException(status_code=400, detail=f"Room number {room_number} already exists in this ward")
    if room_name:
        dup_name = db.query(AdmissionRoom).filter(
            AdmissionRoom.ward_type_id == ward_type_id, AdmissionRoom.room_name == room_name, AdmissionRoom.id != room_id
        ).first()
        if dup_name:
            raise HTTPException(status_code=400, detail=f"Room name '{room_name}' already exists in this ward")

    daily_charge = body.daily_charge if "daily_charge" in body.model_fields_set else room.daily_charge
    if room_type == "private":
        if daily_charge is None or daily_charge < 0:
            raise HTTPException(status_code=400, detail="Private rooms need their own daily charge")
    else:
        if daily_charge is not None and daily_charge < 0:
            raise HTTPException(status_code=400, detail="Daily charge cannot be negative")

    # A shrink can't cut below beds that are currently occupied *in this specific room*
    occupied_in_room = db.query(Admission).filter(
        Admission.ward_type_id == ward_type_id, Admission.status == "admitted",
        Admission.bed_number.like(f"{room.room_number}-%"),
    ).count()
    if body.beds_count < occupied_in_room:
        raise HTTPException(status_code=400, detail=f"Cannot set beds below {occupied_in_room} — that many are currently occupied in this room")
    if room_number != room.room_number and occupied_in_room > 0:
        raise HTTPException(status_code=400, detail="Cannot rename a room with patients currently in it — discharge/move them first")
    from app.utils.plan_gate import check_beds
    check_beds(db, current_doctor.hospital_id, body.beds_count - room.beds_count)
    room.room_number = room_number
    room.room_name = room_name
    room.room_type = room_type
    room.daily_charge = daily_charge
    room.beds_count = body.beds_count
    _recompute_total_beds(db, wt)
    db.commit()
    db.refresh(room)
    return _room_out(db, room)


@router.delete("/ward-types/{ward_type_id}/rooms/{room_id}")
def delete_room(ward_type_id: int, room_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    wt = db.query(AdmissionWardType).filter(AdmissionWardType.id == ward_type_id, AdmissionWardType.hospital_id == current_doctor.hospital_id).first()
    if not wt:
        raise HTTPException(status_code=404, detail="Ward type not found")
    room = db.query(AdmissionRoom).filter(AdmissionRoom.id == room_id, AdmissionRoom.ward_type_id == ward_type_id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    occupied_in_room = db.query(Admission).filter(
        Admission.ward_type_id == ward_type_id, Admission.status == "admitted",
        Admission.bed_number.like(f"{room.room_number}-%"),
    ).count()
    if occupied_in_room > 0:
        raise HTTPException(status_code=400, detail=f"Cannot delete — {occupied_in_room} patient(s) currently in this room")
    db.delete(room)
    db.flush()
    _recompute_total_beds(db, wt)
    db.commit()
    return {"message": "Room deleted"}


@router.get("/active")
def list_active_admissions(search: str = "", ward_type_id: int = None, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    query = db.query(Admission).filter(
        Admission.hospital_id == current_doctor.hospital_id, Admission.status == "admitted"
    )
    if ward_type_id:
        query = query.filter(Admission.ward_type_id == ward_type_id)
    admissions = query.order_by(Admission.admission_date.desc()).all()
    from app.utils.batch import by_id
    patients_by_id = by_id(db, Patient, [a.patient_id for a in admissions])
    ward_types = by_id(db, AdmissionWardType, [a.ward_type_id for a in admissions])

    out = []
    for a in admissions:
        p = patients_by_id.get(a.patient_id)
        if search:
            q = search.lower()
            haystack = " ".join(filter(None, [p.name if p else "", p.phone if p else "", p.patient_uid if p else "", a.diagnosis or ""])).lower()
            if q not in haystack:
                continue
        ward_type = ward_types.get(a.ward_type_id)
        out.append({
            "id": a.public_token, "patient_id": a.patient_id, "patient_name": p.name if p else "Unknown",
            "patient_uid": p.patient_uid if p else None, "phone": p.phone if p else None,
            "ward": a.ward, "bed_number": a.bed_number, "diagnosis": a.diagnosis,
            "status": a.status, "admission_date": a.admission_date.isoformat(), "days_admitted": _days_admitted(a),
            "is_emergency_ward": bool(ward_type and ward_type.is_emergency_ward),
        })
    if out:
        log_record_access(db, current_doctor, "admission_list_viewed", "admission_list", current_doctor.hospital_id, "Active admissions")
    return out


@router.get("/history")
def list_admission_history(search: str = "", ward_type_id: int = None, limit: int = 50, offset: int = 0, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    """Discharged admissions — the counterpart to /active. Newest discharge
    first, capped at `limit` (default 50) since this list only grows."""
    query = db.query(Admission).filter(
        Admission.hospital_id == current_doctor.hospital_id, Admission.status == "discharged"
    )
    if ward_type_id:
        query = query.filter(Admission.ward_type_id == ward_type_id)
    admissions = query.order_by(Admission.discharge_date.desc()).offset(offset).limit(limit * 3 if search else limit).all()

    out = []
    for a in admissions:
        p = db.query(Patient).filter(Patient.id == a.patient_id).first()
        if search:
            q = search.lower()
            haystack = " ".join(filter(None, [p.name if p else "", p.phone if p else "", p.patient_uid if p else "", a.diagnosis or "", a.discharge_diagnosis or ""])).lower()
            if q not in haystack:
                continue
        out.append({
            "id": a.public_token, "patient_id": a.patient_id, "patient_name": p.name if p else "Unknown",
            "patient_uid": p.patient_uid if p else None, "phone": p.phone if p else None,
            "ward": a.ward, "bed_number": a.bed_number, "diagnosis": a.diagnosis,
            "discharge_diagnosis": a.discharge_diagnosis, "discharge_type": a.discharge_type,
            "admission_date": a.admission_date.isoformat(), "discharge_date": a.discharge_date.isoformat() if a.discharge_date else None,
            "days_admitted": _days_admitted(a),
        })
        if search and len(out) >= limit:
            break
    return out

@router.get("/{admission_id}")
def get_admission(admission_id: str, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    log_record_access(db, current_doctor, "admission_viewed", "admission", a.id, f"Admission {a.id}")
    try:
        _escalate_unacknowledged_critical_vitals(db, current_doctor.hospital_id)
    except Exception:
        db.rollback()
    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    doctor = db.query(Doctor).filter(Doctor.id == a.admitting_doctor_id).first()
    current_ward_type = db.query(AdmissionWardType).filter(AdmissionWardType.id == a.ward_type_id).first() if a.ward_type_id else None

    meds = db.query(AdmissionMedicationOrder).filter(AdmissionMedicationOrder.admission_id == a.id).order_by(AdmissionMedicationOrder.created_at.desc()).all()
    med_out = []
    for m in meds:
        doses = db.query(AdmissionMedicationAdministration).filter(AdmissionMedicationAdministration.order_id == m.id).order_by(AdmissionMedicationAdministration.administered_at.desc()).all()
        returned_qty = sum(r.quantity for r in db.query(AdmissionMedicationReturn).filter(AdmissionMedicationReturn.order_id == m.id).all())
        med_out.append({
            "id": m.id, "medicine_id": m.medicine_id, "medicine_name": m.medicine_name, "quantity": m.quantity, "dosage": m.dosage, "route": m.route,
            "frequency_note": m.frequency_note, "is_active": m.is_active, "sourced_outside": m.sourced_outside,
            "repeat_auth_status": m.repeat_auth_status,
            "substitution_status": m.substitution_status, "substitute_for_id": m.substitute_for_id,
            "doses": [{
                "id": d.id, "administered_at": d.administered_at.isoformat(), "notes": d.notes,
                "administered_by_name": (lambda doc: f"{doc.title} {doc.name}" if doc else None)(db.query(Doctor).filter(Doctor.id == d.administered_by).first()),
            } for d in doses],
            "returned_quantity": returned_qty,
        })

    charges = db.query(AdmissionCharge).filter(AdmissionCharge.admission_id == a.id).order_by(AdmissionCharge.charged_at.desc()).all()
    charges_out = [{"id": c.id, "charge_type": c.charge_type, "description": c.description, "amount": c.amount, "quantity": c.quantity, "charged_at": c.charged_at.isoformat()} for c in charges]

    tests = db.query(TestOrder).filter(TestOrder.admission_id == a.id).order_by(TestOrder.created_at.desc()).all()
    tests_out = [{
        "id": t.id, "test_name": t.test_name, "status": t.status, "price": t.price,
        "queued_at": t.queued_at.isoformat() if t.queued_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        "verified_at": t.verified_at.isoformat() if t.verified_at else None,
    } for t in tests]

    radiology_orders = db.query(RadiologyOrder).filter(RadiologyOrder.admission_id == a.id).order_by(RadiologyOrder.created_at.desc()).all()
    radiology_orders_out = [{
        "id": r.id, "study_name": r.study_name, "study_type": r.study_type, "status": r.status, "price": r.price,
        "queued_at": r.queued_at.isoformat() if r.queued_at else None,
        "reported_at": r.reported_at.isoformat() if r.reported_at else None,
        "verified_at": r.verified_at.isoformat() if r.verified_at else None,
    } for r in radiology_orders]

    charge_total = sum(c.amount * c.quantity for c in charges)
    room_breakdown, room_total = _room_charge_breakdown(db, a)
    # grand_total below is computed off the actual billable (payable_here) items via the
    # same _build_discharge_bill/apply_gst path used at real discharge, so this running
    # total always matches what the discharge invoice will actually charge, tax included.
    billable_items, _pretax_payable_total = _build_discharge_bill(db, a)
    hospital_for_gst = db.query(Hospital).filter(Hospital.id == a.hospital_id).first()
    _, gst_subtotal, gst_amount, gst_grand_total = apply_gst(billable_items, hospital_for_gst, is_ipd=True)

    return {
        "id": a.public_token, "status": a.status, "ward": a.ward, "bed_number": a.bed_number,
        "diagnosis": a.diagnosis, "daily_room_charge": _current_daily_rate(db, a),
        "ward_is_emergency": bool(current_ward_type and current_ward_type.is_emergency_ward),
        "admission_date": a.admission_date.isoformat(), "discharge_date": a.discharge_date.isoformat() if a.discharge_date else None,
        "days_admitted": _days_admitted(a), "discharge_summary": a.discharge_summary,
        "discharge_type": a.discharge_type, "capacity_evaluation_note": a.capacity_evaluation_note,
        "time_of_death": a.time_of_death.isoformat() if a.time_of_death else None,
        "certifying_doctor_id": a.certifying_doctor_id, "cause_of_death": a.cause_of_death, "is_mlc": a.is_mlc,
        "discharge_order_at": a.discharge_order_at.isoformat() if a.discharge_order_at else None,
        "discharge_ordered_by_name": (lambda d: f"{d.title} {d.name}" if d else None)(db.query(Doctor).filter(Doctor.id == a.discharge_ordered_by).first()) if a.discharge_ordered_by else None,
        "discharging_doctor_id": a.discharging_doctor_id,
        "course_in_hospital": a.course_in_hospital, "procedures_performed": a.procedures_performed,
        "discharge_diagnosis": a.discharge_diagnosis, "condition_at_discharge": a.condition_at_discharge,
        "medications_on_discharge": a.medications_on_discharge, "follow_up_instructions": a.follow_up_instructions,
        "discharge_invoice_id": a.discharge_invoice_id,
        "patient": {"id": patient.id, "name": patient.name, "age": patient.age, "gender": patient.gender, "phone": patient.phone, "patient_uid": patient.patient_uid,
                    "is_emergency_unverified": patient.is_emergency_unverified,
                    "allergies": [{"id": al.id, "allergen": al.allergen, "reaction": al.reaction, "severity": al.severity}
                                  for al in db.query(PatientAllergy).filter(PatientAllergy.patient_id == patient.id, PatientAllergy.is_active == True).all()]} if patient else None,
        "admitting_doctor_name": f"{doctor.title} {doctor.name}" if doctor else None,
        "admission_type": a.admission_type,
        "referral_discharge_authorized": a.referral_discharge_authorized,
        "pending_outbound_referral": _pending_outbound_referral_summary(db, a),
        "received_via_referral": _received_via_referral_summary(db, a),
        "medications": med_out,
        "charges": charges_out,
        "tests": tests_out,
        "radiology_orders": radiology_orders_out,
        "bill": {
            "room_total": room_total, "room_breakdown": room_breakdown, "charges_total": charge_total,
            "subtotal": gst_subtotal, "gst_total": gst_amount, "grand_total": gst_grand_total,
        }
    }


@router.get("/token-for/{admission_id}")
def token_for_admission(admission_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Used by the notification bell to deep-link a ward_change_request into admission-detail.html,
    which is addressed by public_token rather than the internal id carried on the notification."""
    a = db.query(Admission).filter(Admission.id == admission_id, Admission.hospital_id == current_doctor.hospital_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Admission not found")
    return {"token": a.public_token}


@router.post("/{admission_id}/request-ward-change")
def request_ward_change(admission_id: str, body: RequestWardChangeIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Doctor or nurse flags that a patient should be moved to a different ward — this only
    notifies reception, it does not move anyone. Reception makes the actual change via /change-ward."""
    if current_doctor.role.value not in ["doctor", "nurse", "assistant", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Patient is not currently admitted")
    ward_type = db.query(AdmissionWardType).filter(
        AdmissionWardType.id == body.requested_ward_type_id, AdmissionWardType.hospital_id == current_doctor.hospital_id
    ).first()
    if not ward_type:
        raise HTTPException(status_code=404, detail="Ward type not found")
    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    notify_ward_change_request(
        db, hospital_id=current_doctor.hospital_id, admission_id=a.id,
        patient_name=patient.name if patient else "Unknown patient",
        requested_ward_name=ward_type.name,
        requested_by_name=f"{current_doctor.title} {current_doctor.name}",
        note=body.note,
    )
    db.commit()
    return {"message": "Reception has been notified"}


@router.post("/{admission_id}/change-ward")
def change_ward(admission_id: str, body: ChangeWardIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Reception/admin actually moves the patient: closes the current ward-stay segment and
    opens a new one at the new ward's rate. Vacancy counts update automatically since they're
    computed live from Admission.ward_type_id, which this also updates."""
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Patient is not currently admitted")

    new_ward_type = db.query(AdmissionWardType).filter(
        AdmissionWardType.id == body.ward_type_id, AdmissionWardType.hospital_id == current_doctor.hospital_id
    ).first()
    if not new_ward_type:
        raise HTTPException(status_code=404, detail="Ward type not found")
    if new_ward_type.id == a.ward_type_id:
        raise HTTPException(status_code=400, detail="Patient is already in this ward")

    occupied_labels = {
        a.bed_number for a in db.query(Admission).filter(
            Admission.ward_type_id == new_ward_type.id, Admission.status == "admitted"
        ).all()
    }
    if len(occupied_labels) >= new_ward_type.total_beds:
        raise HTTPException(status_code=400, detail=f"No beds available in {new_ward_type.name}")
    valid_labels = set(_bed_labels_for_ward_type(db, new_ward_type))
    if not body.bed_number or body.bed_number not in valid_labels:
        raise HTTPException(status_code=400, detail="Please select a valid bed")
    if body.bed_number in occupied_labels:
        raise HTTPException(status_code=400, detail=f"Bed {body.bed_number} is already occupied — pick another")

    # Moving OUT of Emergency Ward with a still-unverified patient is the
    # one moment their real identity has to be captured — this is where
    # daily billing starts too, so it can't be skipped or done later.
    current_ward_type = db.query(AdmissionWardType).filter(AdmissionWardType.id == a.ward_type_id).first() if a.ward_type_id else None
    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    if current_ward_type and current_ward_type.is_emergency_ward and patient and patient.is_emergency_unverified:
        if not (body.patient_name or "").strip():
            raise HTTPException(status_code=400, detail="Patient's actual name is required to move them out of Emergency")
        if not (body.patient_phone or "").strip():
            raise HTTPException(status_code=400, detail="Patient's actual phone number is required to move them out of Emergency")
        if not body.patient_age or body.patient_age <= 0:
            raise HTTPException(status_code=400, detail="Patient's actual age is required to move them out of Emergency")
        if (body.patient_gender or "").strip().capitalize() not in ["Male", "Female", "Other"]:
            raise HTTPException(status_code=400, detail="Please select the patient's actual gender")
        patient.name = body.patient_name.strip()
        patient.phone = body.patient_phone.strip()
        patient.age = body.patient_age
        patient.gender = body.patient_gender.strip().capitalize()
        patient.is_emergency_unverified = False

    now = now_ist_naive()
    current_stay = db.query(AdmissionWardStay).filter(
        AdmissionWardStay.admission_id == a.id, AdmissionWardStay.end_date.is_(None)
    ).order_by(AdmissionWardStay.start_date.desc()).first()
    if current_stay:
        current_stay.end_date = now
    else:
        # Legacy admission with no segments yet — close out its implied first segment now.
        db.add(AdmissionWardStay(
            admission_id=a.id, ward_type_id=a.ward_type_id, ward_name=a.ward, bed_number=a.bed_number,
            daily_charge=_current_daily_rate(db, a), start_date=a.admission_date, end_date=now,
        ))

    db.add(AdmissionWardStay(
        admission_id=a.id, ward_type_id=new_ward_type.id, ward_name=new_ward_type.name,
        bed_number=body.bed_number, daily_charge=new_ward_type.daily_charge, start_date=now,
        changed_by=current_doctor.id,
    ))

    a.ward_type_id = new_ward_type.id
    a.ward = new_ward_type.name
    a.bed_number = body.bed_number
    a.daily_room_charge = new_ward_type.daily_charge

    if new_ward_type.is_ot and new_ward_type.ot_charge:
        # Same "someone has to remember" gap as doctor-visit charges, closed
        # the same way — OT usage bills itself the moment the patient
        # actually moves into an OT-tagged segment.
        db.add(AdmissionCharge(
            admission_id=a.id, charge_type="other",
            description=f"OT Charge — {new_ward_type.name}",
            amount=new_ward_type.ot_charge, quantity=1, added_by=current_doctor.id, charged_at=now,
        ))

    db.commit()
    return {"message": f"Moved to {new_ward_type.name}"}


# ---------- Medications (MAR) ----------

def _ipd_schedule_x_needs_authorization(db: Session, a: Admission, medicine) -> bool:
    """Same rule as OPD: a Schedule X drug already dispensed to this patient
    (same generic, any brand, OPD or IPD) needs a doctor's authorization again."""
    if not medicine or medicine.schedule != "x":
        return False
    from app.models.medicine_order import MedicineOrder

    def _identity(med):
        if med.parent_medicine_id:
            parent = db.query(HospitalMedicine).filter(HospitalMedicine.id == med.parent_medicine_id).first()
            if parent:
                return (parent.generic_name or "").strip().lower()
        return (med.generic_name or "").strip().lower()

    target = _identity(medicine)
    if not target:
        return False

    prior_opd = db.query(HospitalMedicine).join(
        MedicineOrder, MedicineOrder.catalog_medicine_id == HospitalMedicine.id
    ).filter(
        MedicineOrder.patient_id == a.patient_id, MedicineOrder.hospital_id == a.hospital_id,
        MedicineOrder.status == "dispensed", HospitalMedicine.schedule == "x",
    ).all()
    prior_ipd = db.query(HospitalMedicine).join(
        AdmissionMedicationOrder, AdmissionMedicationOrder.medicine_id == HospitalMedicine.id
    ).join(Admission, AdmissionMedicationOrder.admission_id == Admission.id).filter(
        Admission.patient_id == a.patient_id, Admission.hospital_id == a.hospital_id,
        AdmissionMedicationOrder.dispensed_at.isnot(None), HospitalMedicine.schedule == "x",
    ).all()
    return any(_identity(m) == target for m in prior_opd + prior_ipd)


def _request_schedule_x_authorization(db: Session, a: Admission, order: AdmissionMedicationOrder, actor: Doctor):
    """Holds the order and asks the admitting doctor in-app. Never auto-approves."""
    order.repeat_auth_status = "pending"
    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    db.add(Notification(
        hospital_id=a.hospital_id, target_doctor_id=(a.admitting_doctor_id or order.prescribed_by),
        source_key=f"admission_x_auth:{order.id}",
        type="admission_schedule_x_authorization", severity="warning",
        title=f"Authorization needed: Schedule X repeat for {patient.name if patient else 'patient'}",
        message=f"{order.medicine_name} was already dispensed to this patient before. It cannot be sent until you authorize it in the medication list.",
        link_type="admission_medicine_order", link_id=a.id, is_read=False,
    ))
    log_action(
        db, actor, action="admission_schedule_x_authorization_requested",
        target_type="admission_medication_order", target_id=order.id,
        target_label=order.medicine_name, details="Schedule X repeat for this patient, held for doctor authorization",
        hospital_id=a.hospital_id,
    )


@router.post("/{admission_id}/medications")
def add_medication_order(admission_id: str, body: AddMedicationOrderIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor or nurse can order medications")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Cannot add medications to a discharged admission")

    units = body.units if body.units and body.units > 0 else 1

    medicine = None
    if body.medicine_id:
        medicine = db.query(HospitalMedicine).filter(
            HospitalMedicine.id == body.medicine_id, HospitalMedicine.hospital_id == current_doctor.hospital_id
        ).first()
        if not medicine:
            raise HTTPException(status_code=404, detail="Medicine not found in catalog")

    existing = None
    if body.medicine_id:
        existing = db.query(AdmissionMedicationOrder).filter(
            AdmissionMedicationOrder.admission_id == a.id,
            AdmissionMedicationOrder.medicine_id == body.medicine_id,
            AdmissionMedicationOrder.is_active == True,  # noqa: E712
            AdmissionMedicationOrder.dispensed_at == None,  # noqa: E711
        ).first()
    else:
        existing = db.query(AdmissionMedicationOrder).filter(
            AdmissionMedicationOrder.admission_id == a.id,
            AdmissionMedicationOrder.medicine_id == None,  # noqa: E711
            AdmissionMedicationOrder.is_active == True,  # noqa: E712
            AdmissionMedicationOrder.dispensed_at == None,  # noqa: E711
            sa_func.lower(AdmissionMedicationOrder.medicine_name) == body.medicine_name.strip().lower(),
        ).first()

    if existing:
        existing.quantity += units
        existing.order_batch_id = body.order_batch_id or existing.order_batch_id
        _x_pending = False
        if (not existing.sourced_outside) and existing.repeat_auth_status != "authorized" \
                and _ipd_schedule_x_needs_authorization(db, a, medicine):
            _request_schedule_x_authorization(db, a, existing, current_doctor)
            _x_pending = True
        if not existing.sourced_outside:
            if body.medicine_id:
                # Out-of-stock detection is automatic, not a manual pharmacy
                # action — check what's actually on the shelf for THIS
                # increment before deducting it, so an order that can't
                # really be filled (e.g. 1 strip on hand, 2-3 needed) is
                # flagged the moment it's placed, not discovered later at
                # "Mark Sent".
                # Ordering only CHECKS availability (in-date stock, whole order). It deducts nothing:
                # stock moves when pharmacy presses Mark Sent.
                _sellable = sellable_stock(db, medicine)  # excludes expired batches; None = not tracked
                existing.is_out_of_stock = bool(_sellable is not None and _sellable < existing.quantity * (medicine.pack_size or 1))
            patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
            batch_count = db.query(AdmissionMedicationOrder).filter(
                AdmissionMedicationOrder.admission_id == a.id,
                AdmissionMedicationOrder.order_batch_id == body.order_batch_id,
            ).count() if body.order_batch_id else 1
            notify_admission_medicines_ordered(
                db, a.hospital_id, a.id, body.order_batch_id,
                patient.name if patient else "patient", a.ward, a.bed_number, batch_count,
            )
        db.commit()
        db.refresh(existing)
        return {"id": existing.id, "message": "Existing order updated — units increased",
                "needs_authorization": _x_pending}

    order = AdmissionMedicationOrder(
        admission_id=a.id, medicine_id=body.medicine_id, medicine_name=body.medicine_name,
        quantity=units,
        manual_unit_price=(body.manual_unit_price if not body.medicine_id else None),
        sourced_outside=body.sourced_outside,
        prescribed_by=current_doctor.id,
        order_batch_id=body.order_batch_id,
    )
    db.add(order)
    db.flush()  # order.id is needed for the authorization request
    _x_pending_new = False
    if (not order.sourced_outside) and _ipd_schedule_x_needs_authorization(db, a, medicine):
        _request_schedule_x_authorization(db, a, order, current_doctor)
        _x_pending_new = True

    if not order.sourced_outside:
        if body.medicine_id:
            # Same automatic check as the merge branch above, for a brand-new order.
            # Check only. Nothing is deducted until Mark Sent.
            _sellable = sellable_stock(db, medicine)  # excludes expired batches; None = not tracked
            order.is_out_of_stock = bool(_sellable is not None and _sellable < order.quantity * (medicine.pack_size or 1))
        patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
        db.flush()  # assign order.id before the batch-count query below
        batch_count = db.query(AdmissionMedicationOrder).filter(
            AdmissionMedicationOrder.admission_id == a.id,
            AdmissionMedicationOrder.order_batch_id == body.order_batch_id,
        ).count() if body.order_batch_id else 1
        notify_admission_medicines_ordered(
            db, a.hospital_id, a.id, body.order_batch_id,
            patient.name if patient else "patient", a.ward, a.bed_number, batch_count,
        )

    db.commit()
    db.refresh(order)
    return {"id": order.id, "needs_authorization": _x_pending_new,
            "message": ("Schedule X repeat: sent to the doctor for authorization. Pharmacy cannot send it until approved."
                        if _x_pending_new else "Medication order added")}


@router.patch("/{admission_id}/medications/{order_id}/stop")
def stop_medication(admission_id: str, order_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor or nurse can stop a medication")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    order = db.query(AdmissionMedicationOrder).filter(AdmissionMedicationOrder.id == order_id, AdmissionMedicationOrder.admission_id == a.id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medication order not found")
    order.is_active = False
    db.commit()
    return {"message": "Medication stopped"}


@router.patch("/{admission_id}/medications/{order_id}/resume")
def resume_medication(admission_id: str, order_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor or nurse can resume a medication")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Cannot resume medications on a discharged admission")
    order = db.query(AdmissionMedicationOrder).filter(AdmissionMedicationOrder.id == order_id, AdmissionMedicationOrder.admission_id == a.id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medication order not found")
    if order.substitution_status in ("pending_approval", "rejected"):
        raise HTTPException(status_code=400, detail="This substitute was not approved, so it cannot be resumed")
    order.is_active = True
    db.commit()
    return {"message": "Medication resumed"}


from pydantic import BaseModel as _BM
from typing import Optional as _Opt


class SubstitutionDecisionIn(_BM):
    approve: bool
    reason: _Opt[str] = None


@router.patch("/{admission_id}/medications/{order_id}/substitution")
def decide_medicine_substitution(admission_id: str, order_id: int, body: SubstitutionDecisionIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if effective_role(current_doctor) not in ["doctor"]:
        raise HTTPException(status_code=403, detail="Only a doctor can approve or reject a substitute medicine")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="This patient is no longer admitted")
    new_order = db.query(AdmissionMedicationOrder).filter(
        AdmissionMedicationOrder.id == order_id, AdmissionMedicationOrder.admission_id == a.id
    ).first()
    if not new_order:
        raise HTTPException(status_code=404, detail="Medication order not found")
    if new_order.substitution_status != "pending_approval" or not new_order.substitute_for_id:
        raise HTTPException(status_code=400, detail="There is no substitute waiting for approval on this order")
    if current_doctor.id not in (a.admitting_doctor_id, new_order.prescribed_by):
        raise HTTPException(status_code=403, detail="Only the admitting or prescribing doctor can decide this substitute")

    original = db.query(AdmissionMedicationOrder).filter(
        AdmissionMedicationOrder.id == new_order.substitute_for_id, AdmissionMedicationOrder.admission_id == a.id
    ).first()

    if not body.approve:
        new_order.substitution_status = "rejected"
        new_order.is_active = False
        if original and not original.dispensed_at:
            original.is_out_of_stock = True  # back to "out of stock" so pharmacy can act again
        log_action(
            db, current_doctor, action="admission_med_substitution_rejected",
            target_type="admission_medication_order", target_id=new_order.id,
            target_label=new_order.medicine_name, details=(body.reason or "").strip() or None,
            hospital_id=a.hospital_id,
        )
        db.commit()
        return {"message": "Substitute rejected. The original order is back to out of stock."}

    if not original or original.dispensed_at or not original.is_out_of_stock or not original.is_active:
        raise HTTPException(status_code=400, detail="The original order has changed. Ask pharmacy to raise the substitute again.")
    medicine = db.query(HospitalMedicine).filter(
        HospitalMedicine.id == new_order.medicine_id, HospitalMedicine.hospital_id == a.hospital_id
    ).first()
    if not medicine:
        raise HTTPException(status_code=400, detail="Substitute medicine is no longer in the catalog")
    needed_units = original.quantity * (medicine.pack_size or 1)
    _sellable = sellable_stock(db, medicine)
    if not original.sourced_outside and _sellable is not None and _sellable < needed_units:
        raise HTTPException(status_code=400, detail=f"Not enough in-date stock of {medicine.generic_name} any more")
    # No stock moves here: the substitute is deducted when pharmacy sends it.
    new_order.is_active = True
    new_order.substitution_status = "approved"
    new_order.created_at = now_ist_naive()  # so it shows in today's pharmacy queue
    original.is_active = False
    log_action(
        db, current_doctor, action="admission_med_substitution_approved",
        target_type="admission_medication_order", target_id=new_order.id,
        target_label=f"{original.medicine_name} -> {new_order.medicine_name}",
        hospital_id=a.hospital_id,
    )
    db.commit()
    return {"message": "Substitute approved. Pharmacy can now send it."}


@router.patch("/{admission_id}/medications/{order_id}/authorize-repeat")
def authorize_ipd_schedule_x_repeat(admission_id: str, order_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Doctor sign-off for a Schedule X repeat on an admitted patient. Same people
    as OPD: the admitting or prescribing doctor, or admin as a separately
    audited override. Never automatic."""
    role = current_doctor.role.value
    if role not in ["doctor", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor can authorize a Schedule X repeat")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="This patient is no longer admitted")
    order = db.query(AdmissionMedicationOrder).filter(
        AdmissionMedicationOrder.id == order_id, AdmissionMedicationOrder.admission_id == a.id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medication order not found")
    if order.repeat_auth_status != "pending":
        raise HTTPException(status_code=400, detail="There is no Schedule X authorization waiting on this order")

    is_override = False
    if role in ("doctor",) and current_doctor.id in (a.admitting_doctor_id, order.prescribed_by):
        pass
    elif role in ("admin",):
        is_override = True
    else:
        raise HTTPException(status_code=403, detail="Only the admitting or prescribing doctor can authorize this repeat")

    order.repeat_auth_status = "authorized"
    order.repeat_authorized_by = current_doctor.id
    order.repeat_authorized_at = now_ist_naive()
    db.commit()
    log_action(
        db, current_doctor,
        action="admission_schedule_x_repeat_authorized_by_admin_override" if is_override else "admission_schedule_x_repeat_authorized",
        target_type="admission_medication_order", target_id=order.id, target_label=order.medicine_name,
        hospital_id=a.hospital_id,
    )
    return {"message": "Repeat authorized. Pharmacy can now send it."}


@router.post("/{admission_id}/medications/{order_id}/administer")
def administer_medication(admission_id: str, order_id: int, body: AdministerMedicationIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor or nurse can record a medication administration")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    order = db.query(AdmissionMedicationOrder).filter(AdmissionMedicationOrder.id == order_id, AdmissionMedicationOrder.admission_id == a.id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medication order not found")
    if order.substitution_status in ("pending_approval", "rejected"):
        raise HTTPException(status_code=400, detail="This substitute is not approved by the doctor, so it cannot be given")

    # Deliberately allowed even when the order is currently stopped (is_active
    # == False) — this is a clinical/MAR log of a dose actually given at the
    # bedside, not a dispensing or billing action, so there is no stock/bill
    # reason to block it. A nurse catching up on logging a dose given just
    # before a stop order came through shouldn't be locked out of recording it.
    administration = AdmissionMedicationAdministration(
        order_id=order.id, administered_by=current_doctor.id, administered_at=now_ist_naive(), notes=body.notes,
    )
    db.add(administration)
    db.commit()
    db.refresh(administration)
    return {"id": administration.id, "message": "Dose recorded", "order_stopped": not order.is_active}


@router.post("/{admission_id}/medications/{order_id}/return")
def return_medication(admission_id: str, order_id: int, body: ReturnMedicationIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["assistant"]:
        raise HTTPException(status_code=403, detail="Only an assistant can record a medicine return")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Returns can only be recorded before discharge")
    order = db.query(AdmissionMedicationOrder).filter(AdmissionMedicationOrder.id == order_id, AdmissionMedicationOrder.admission_id == a.id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medication order not found")
    if body.quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be greater than zero")

    if order.sourced_outside:
        raise HTTPException(status_code=400, detail="This medicine was family-sourced — nothing was billed or stocked, so there's nothing to return")
    if not order.dispensed_at:
        raise HTTPException(status_code=400, detail="This medicine was never sent to the ward, so it was never billed and there is nothing to return")

    # Units are billed and stock-deducted upfront, all at once, when the order
    # is placed — so what's actually returnable is the ordered quantity minus
    # whatever's already been credited back, not how many doses were given.
    already_returned = sum(r.quantity for r in db.query(AdmissionMedicationReturn).filter(AdmissionMedicationReturn.order_id == order.id).all())
    available_to_return = order.quantity - already_returned
    if body.quantity > available_to_return:
        raise HTTPException(status_code=400, detail=f"Only {available_to_return} unit(s) from this order are eligible for return")

    if body.disposition not in ("returned_to_supplier", "sent_to_disposal", "restocked_to_shelf"):
        raise HTTPException(status_code=400, detail="disposition must be 'returned_to_supplier', 'sent_to_disposal', or 'restocked_to_shelf'")

    medicine = None
    if order.medicine_id:
        medicine = db.query(HospitalMedicine).filter(HospitalMedicine.id == order.medicine_id).first()

    # Same per-unit price math used at order time (full strip/pack price),
    # not a per-tablet price — otherwise the credit wouldn't match the charge.
    if medicine:
        unit_price = medicine.price_per_pack if medicine.price_per_pack else (medicine.price or 0) * (medicine.pack_size or 1)
        # Stock only ever moves back up on the explicit, deliberate
        # restocked_to_shelf choice — never as a default, never for the
        # other two dispositions. Stock is tracked in raw units (tablets/ml),
        # so a returned strip goes back as pack_size raw units, mirroring the
        # deduction at order time.
        if body.disposition == "restocked_to_shelf":
            # Back into the SAME batches it was taken from when it was sent.
            _pack = medicine.pack_size or 1
            _restocked_before = sum(
                r.quantity for r in db.query(AdmissionMedicationReturn).filter(
                    AdmissionMedicationReturn.order_id == order.id, AdmissionMedicationReturn.restocked == True  # noqa: E712
                ).all()
            ) * _pack
            try:
                _allocs = json.loads(order.stock_allocations or "[]")
            except Exception:
                _allocs = []
            restock_to_batches(db, medicine, _allocs, body.quantity * _pack, _restocked_before)
    else:
        unit_price = order.manual_unit_price or 0.0

    credit_charge = AdmissionCharge(
        admission_id=a.id, charge_type="medicine",
        description=f"{order.medicine_name} — {body.quantity} unit(s) returned ({body.disposition})",
        amount=-unit_price, quantity=body.quantity, added_by=current_doctor.id, charged_at=now_ist_naive(),
    )
    db.add(credit_charge)
    db.flush()

    db.add(AdmissionMedicationReturn(
        admission_id=a.id, order_id=order.id, quantity=body.quantity, restocked=(body.disposition == "restocked_to_shelf"), disposition=body.disposition,
        note=body.note, credit_charge_id=credit_charge.id, returned_by=current_doctor.id, returned_at=now_ist_naive(),
    ))
    db.commit()
    return {"message": "Return recorded", "credited_amount": unit_price * body.quantity}


# ---------- Charges (manual: procedures, misc) ----------

@router.post("/{admission_id}/charges")
def add_charge(admission_id: str, body: AddChargeIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "receptionist", "nurse", "assistant", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized to add charges")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Cannot add charges to a discharged admission")
    charge = AdmissionCharge(
        admission_id=a.id, charge_type=body.charge_type, description=body.description,
        amount=body.amount, quantity=body.quantity, added_by=current_doctor.id, charged_at=now_ist_naive(),
    )
    db.add(charge)
    db.commit()
    return {"message": "Charge added"}



@router.post("/{admission_id}/consents")
def add_admission_consent(admission_id: str, body: AdmissionConsentIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized to record consent")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if body.consent_type not in VALID_CONSENT_TYPES:
        raise HTTPException(status_code=400, detail="Invalid consent type")
    if not (body.signer_name or "").strip():
        raise HTTPException(status_code=400, detail="Signer name is required")
    if body.signed_by_guardian and not (body.relationship or "").strip():
        raise HTTPException(status_code=400, detail="Relationship is required when signed on the patient's behalf")

    consent = AdmissionConsent(
        admission_id=a.id, consent_type=body.consent_type,
        signer_name=body.signer_name.strip(), signed_by_guardian=body.signed_by_guardian,
        relationship=(body.relationship or "").strip() or None,
        witness_name=(body.witness_name or "").strip() or None,
        notes=(body.notes or "").strip() or None,
        recorded_by=current_doctor.id,
    )
    db.add(consent)
    db.commit()
    db.refresh(consent)
    log_action(db, current_doctor, action="consent_recorded", target_type="admission", target_id=a.id,
               target_label=f"{body.consent_type} consent", details=f"Signed by {consent.signer_name}" + (f" ({consent.relationship})" if consent.relationship else ""))
    return {"message": "Consent recorded", "id": consent.id}


@router.get("/{admission_id}/consents")
def list_admission_consents(admission_id: str, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    consents = db.query(AdmissionConsent).filter(AdmissionConsent.admission_id == a.id).order_by(AdmissionConsent.signed_at.desc()).all()
    return [{
        "id": c.id, "consent_type": c.consent_type, "signer_name": c.signer_name,
        "signed_by_guardian": c.signed_by_guardian, "relationship": c.relationship,
        "witness_name": c.witness_name, "notes": c.notes,
        "signed_at": c.signed_at.isoformat() if c.signed_at else None,
    } for c in consents]


@router.post("/{admission_id}/discharge-order")
def place_discharge_order(admission_id: str, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Records when a doctor clinically decides/orders discharge — distinct
    from the actual moment the patient leaves (Admission.discharge_date,
    set by discharge_patient). The gap between the two is the
    discharge-order-to-actual-departure metric; nothing reports on it yet,
    this just makes sure the data exists. Re-callable — a later call just
    updates the timestamp (e.g. if the order needs to be re-confirmed)."""
    if current_doctor.role.value not in ["doctor", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor can place a discharge order")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="This patient is not currently admitted")
    a.discharge_order_at = now_ist_naive()
    a.discharge_ordered_by = current_doctor.id
    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    notify_discharge_order_placed(
        db, hospital_id=current_doctor.hospital_id, admission_id=a.id,
        patient_name=patient.name if patient else "Unknown patient",
        ordered_by_name=f"{current_doctor.title} {current_doctor.name}",
    )
    db.commit()
    return {"message": "Discharge order placed", "discharge_order_at": a.discharge_order_at.isoformat()}


@router.post("/{admission_id}/emergency-alert")
def raise_emergency_alert(admission_id: str, body: EmergencyAlertIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    # Any staff on this hospital can raise it — deliberately no role gate
    # beyond hospital membership, since urgency shouldn't wait on a permissions check.
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="This patient is not currently admitted")
    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    raised_by_role = current_doctor.role.value.replace("_", " ").title()
    notify_emergency_alert(
        db, hospital_id=a.hospital_id, admission_id=a.id,
        patient_name=patient.name if patient else "patient",
        doctor_id=a.admitting_doctor_id,
        raised_by_name=f"{current_doctor.title} {current_doctor.name}",
        raised_by_role=raised_by_role,
        ward=a.ward, bed_number=a.bed_number,
        message=body.message,
    )

    # If the paged doctor is mid-OPD-consultation right now, pull them out of
    # rotation and hold the queue — the exact draft they left is already
    # pinned via active_consultation_id, so nothing to guess on return.
    target_doctor = None
    if a.admitting_doctor_id:
        from app.routers.attendance import set_away_for_emergency
        target_doctor = db.query(Doctor).filter(Doctor.id == a.admitting_doctor_id).first()
        if target_doctor and target_doctor.active_consultation_id:
            set_away_for_emergency(db, target_doctor.id, target_doctor.hospital_id)

    # Covering assistants get their own copy of the alert, labeled with the
    # admitting doctor's name — same lookup pattern as the Emergency Ward
    # intake flow's notify_emergency_assistant_hold.
    if target_doctor:
        from app.utils.notify import notify_emergency_alert_for_assistant
        from app.models.attendance_coverage import AttendanceCoverage
        from app.models.attendance import AttendanceRecord
        covering_assistant_ids = [
            r[0] for r in db.query(AttendanceRecord.doctor_id).join(
                AttendanceCoverage, AttendanceCoverage.attendance_record_id == AttendanceRecord.id
            ).filter(
                AttendanceRecord.hospital_id == current_doctor.hospital_id,
                AttendanceRecord.date == ist_today(),
                AttendanceRecord.status.in_(["present", "on_break"]),
                AttendanceCoverage.doctor_id == target_doctor.id
            ).distinct().all()
        ]
        for assistant_id in covering_assistant_ids:
            notify_emergency_alert_for_assistant(
                db, hospital_id=a.hospital_id, admission_id=a.id,
                patient_name=patient.name if patient else "patient",
                assistant_id=assistant_id,
                admitting_doctor_name=f"{target_doctor.title} {target_doctor.name}",
                raised_by_name=f"{current_doctor.title} {current_doctor.name}",
                raised_by_role=raised_by_role,
                ward=a.ward, bed_number=a.bed_number,
                message=body.message,
            )

    db.commit()
    return {"message": "Emergency alert sent"}


# ---------- Tests during admission ----------

@router.post("/{admission_id}/tests")
def order_admission_test(admission_id: str, body: AddAdmissionTestIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor or nurse can order tests")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Cannot order tests for a discharged admission")

    # Name and price always come from THIS hospital's catalog. Whatever
    # test_name / price the client sends is ignored.
    if not body.test_id:
        raise HTTPException(status_code=400, detail="Pick the test from the catalog list")
    catalog_test = db.query(TestCatalogItem).filter(
        TestCatalogItem.id == body.test_id,
        TestCatalogItem.hospital_id == a.hospital_id,
        TestCatalogItem.is_active == True  # noqa: E712
    ).first()
    if not catalog_test:
        raise HTTPException(status_code=400, detail="This test is not in your hospital's catalog")

    valid_priorities = {"routine", "urgent", "stat"}
    priority = body.priority if body.priority in valid_priorities else "routine"
    test = TestOrder(
        admission_id=a.id, patient_id=a.patient_id, hospital_id=a.hospital_id,
        test_id=catalog_test.id, test_name=catalog_test.name, price=catalog_test.fee or 0,
        included=False, status="paid",  # billed at discharge, so it can go straight to the lab queue
        paid_at=now_ist_naive(), queued_at=now_ist_naive(),
        priority=priority,
        clinical_indication=(body.clinical_indication or "").strip() or None,
        order_batch_id=body.order_batch_id,
    )
    db.add(test)
    # Billed when the sample is actually collected (see lab.py's
    # update_order_status), not here at order time — an order that's
    # never collected (cancelled, patient discharged first, etc.) should
    # never hit the running bill.
    db.flush()  # assign test.id before it's used below — was None, colliding on the notifications unique constraint

    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    batch_count = db.query(TestOrder).filter(
        TestOrder.admission_id == a.id,
        TestOrder.order_batch_id == body.order_batch_id,
    ).count() if body.order_batch_id else 1
    notify_admission_tests_ordered(
        db, a.hospital_id, a.id, body.order_batch_id, test.id,
        patient.name if patient else "patient", a.ward, a.bed_number, batch_count,
    )
    db.commit()
    return {"message": "Test ordered"}


@router.post("/{admission_id}/radiology-orders")
def order_admission_radiology(admission_id: str, body: AddAdmissionRadiologyOrderIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor or nurse can order imaging")
    if not settings.RADIOLOGY_ENABLED:
        raise HTTPException(status_code=404, detail="Radiology is not enabled")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Cannot order imaging for a discharged admission")

    # PCPNDT Form F is a hard legal requirement, not optional, the moment
    # an ultrasound is ordered on a woman of reproductive age (item 7) —
    # reject the order outright rather than silently skipping the record.
    if body.study_type == "ultrasound" and body.is_reproductive_age_woman:
        if not body.form_f:
            raise HTTPException(status_code=400, detail="Form F details are required for an ultrasound on a woman of reproductive age")
        if not body.form_f.non_sex_determination_declared:
            raise HTTPException(status_code=400, detail="The non-sex-determination declaration must be confirmed before this order can be placed")

    valid_priorities = {"routine", "urgent", "stat"}
    priority = body.priority if body.priority in valid_priorities else "routine"
    order = RadiologyOrder(
        admission_id=a.id, patient_id=a.patient_id, hospital_id=a.hospital_id,
        template_id=body.template_id, study_name=body.study_name, study_type=body.study_type,
        price=body.price,
        included=False, status="paid",  # billed at discharge, so it can go straight to the radiology queue — same convention as order_admission_test
        paid_at=now_ist_naive(), queued_at=now_ist_naive(),
        priority=priority,
        clinical_indication=(body.clinical_indication or "").strip() or None,
        order_batch_id=body.order_batch_id,
        is_reproductive_age_woman=body.is_reproductive_age_woman,
    )
    db.add(order)
    db.add(AdmissionCharge(
        admission_id=a.id, charge_type="test", description=body.study_name,
        amount=body.price, quantity=1, added_by=current_doctor.id, charged_at=now_ist_naive(),
    ))
    db.flush()  # assign order.id before it's referenced by the Form F row below

    if body.study_type == "ultrasound" and body.is_reproductive_age_woman and body.form_f:
        ff = body.form_f
        declared_date = None
        if ff.declaration_obtained_date:
            try:
                declared_date = date_cls.fromisoformat(ff.declaration_obtained_date)
            except ValueError:
                declared_date = None
        db.add(RadiologyFormF(
            radiology_order_id=order.id, hospital_id=a.hospital_id,
            patient_age=ff.patient_age, total_living_children=ff.total_living_children,
            living_sons_ages=ff.living_sons_ages, living_daughters_ages=ff.living_daughters_ages,
            guardian_name=ff.guardian_name, patient_address_contact=ff.patient_address_contact,
            referral_type=ff.referral_type, referring_doctor_details=ff.referring_doctor_details,
            lmp_or_gestational_weeks=ff.lmp_or_gestational_weeks, performing_doctor_name=ff.performing_doctor_name,
            indication_checklist=json.dumps(ff.indication_checklist) if ff.indication_checklist else None,
            declaration_obtained_date=declared_date,
            non_sex_determination_declared=ff.non_sex_determination_declared,
            created_by=current_doctor.id,
        ))

    db.commit()
    # No dedicated radiology notification yet — held back deliberately (see item 4 discussion) until
    # the queue/reporting flow defines what's actually worth alerting radiology staff about.
    return {"message": "Imaging ordered"}


# ---------- Discharge ----------

def _build_discharge_bill(db: Session, a: Admission):
    charges = db.query(AdmissionCharge).filter(AdmissionCharge.admission_id == a.id).all()
    items = []
    if a.admission_type != "day_care":
        # Day-care/short-stay never accrues overnight bed-night charges.
        # One line item per ward-stay segment — not a single flattened
        # "Room Charges" row at today's rate — so a mid-stay ward change
        # (e.g. Emergency → General, or General → ICU) bills each period at
        # ITS OWN rate over ITS OWN days, and the actual invoice shows
        # hospital entry time, each ward-shift time, and discharge time
        # instead of silently applying the current ward's rate to the whole stay.
        room_breakdown, _room_total = _room_charge_breakdown(db, a)
        ward_type_cache = {
            wt.id: wt for wt in db.query(AdmissionWardType).filter(
                AdmissionWardType.id.in_({seg["ward_type_id"] for seg in room_breakdown if seg.get("ward_type_id")})
            ).all()
        } if room_breakdown else {}
        for seg in room_breakdown:
            start_str = datetime.fromisoformat(seg["start_date"]).strftime("%d %b, %I:%M %p")
            end_str = datetime.fromisoformat(seg["end_date"]).strftime("%d %b, %I:%M %p") if seg["end_date"] else "discharge"
            seg_ward_type = ward_type_cache.get(seg.get("ward_type_id"))
            is_emergency_seg = seg.get("is_emergency", False)
            items.append({
                "type": "room",
                "name": f"Emergency Ward Charge — {seg['ward']}" if is_emergency_seg else f"Room Charges - {seg['ward']} ({seg['days']} day{'s' if seg['days'] != 1 else ''})",
                "qty": 1 if is_emergency_seg else seg["days"], "unit_price": seg["daily_charge"], "line_total": seg["amount"], "payable_here": True,
                "_is_icu": bool(seg_ward_type and seg_ward_type.is_icu),
            })

    for c in charges:
        payable_here = c.charge_type != "medicine"
        name = c.description
        if c.charge_type == "other" and name and name.startswith("OT Charge —"):
            name = "OT Charge"
        item = {"type": c.charge_type, "name": name, "qty": c.quantity, "unit_price": c.amount, "line_total": c.amount * c.quantity, "payable_here": payable_here}
        if c.charge_type == "medicine":
            item["_dispensed_at_pharmacy"] = True
        items.append(item)
    grand_total = sum(i["line_total"] for i in items if i["payable_here"])
    return items, grand_total


def _deposit_total(db: Session, a: Admission) -> float:
    return sum(d.amount for d in db.query(AdmissionDeposit).filter(AdmissionDeposit.admission_id == a.id).all())


def _tpa_proportionate_deduction_estimate(db: Session, a: Admission, tpa_case, charges_total: float):
    """(ratio, deducted_amount) — many Indian TPA policies cap the eligible
    room category (e.g. 'up to twin-sharing'); occupying a higher category
    commonly triggers a proportionate deduction across the WHOLE claim, not
    just the room-charge difference: ratio = eligible_rate / actual_rate,
    applied to the full bill. Deliberately simple and insurer-agnostic —
    exactly which line items an insurer excludes from this varies by
    policy, so this is surfaced as a clearly-labeled ESTIMATE for staff to
    verify against the insurer's actual approval letter, never silently
    substituted for authorized_amount (which staff enters from that letter
    directly)."""
    if not tpa_case or not tpa_case.eligible_daily_rate:
        return 1.0, 0.0
    actual_rate = _current_daily_rate(db, a)
    if not actual_rate or actual_rate <= tpa_case.eligible_daily_rate:
        return 1.0, 0.0
    ratio = tpa_case.eligible_daily_rate / actual_rate
    deducted = charges_total * (1 - ratio)
    return ratio, deducted


def _settlement_summary(db: Session, a: Admission):
    """(items, subtotal, gst_total, charges_total, deposit_total, balance) —
    charges_total is subtotal + gst_total (tax-inclusive, what's actually payable).
    balance > 0 means the patient still owes; balance < 0 means a refund is due
    against the deposit."""
    items, _pretax_total = _build_discharge_bill(db, a)
    hospital = db.query(Hospital).filter(Hospital.id == a.hospital_id).first()
    items, subtotal, gst_total, charges_total = apply_gst(items, hospital, is_ipd=True)
    deposit_total = _deposit_total(db, a)

    balance = charges_total - deposit_total
    return items, subtotal, gst_total, charges_total, deposit_total, balance


@router.get("/{admission_id}/deposit-summary")
def get_deposit_summary(admission_id: str, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    _, subtotal, gst_total, charges_total, deposit_total, balance = _settlement_summary(db, a)
    deposits = db.query(AdmissionDeposit).filter(AdmissionDeposit.admission_id == a.id).order_by(AdmissionDeposit.collected_at).all()
    topups = db.query(AdmissionDepositTopupRequest).filter(AdmissionDepositTopupRequest.admission_id == a.id).order_by(AdmissionDepositTopupRequest.requested_at.desc()).all()
    return {
        "deposit_total": deposit_total,
        "subtotal": subtotal,
        "gst_total": gst_total,
        "charges_total": charges_total,
        "balance": balance,
        "deposits": [
            {"id": d.id, "amount": d.amount, "payment_method": d.payment_method, "note": d.note, "collected_at": d.collected_at.isoformat() if d.collected_at else None}
            for d in deposits
        ],
        "topup_requests": [
            {"id": t.id, "requested_amount": t.requested_amount, "reason": t.reason, "status": t.status,
             "requested_at": t.requested_at.isoformat() if t.requested_at else None,
             "resolved_at": t.resolved_at.isoformat() if t.resolved_at else None}
            for t in topups
        ],
    }


@router.post("/{admission_id}/topup-requests")
def create_topup_request(admission_id: str, body: TopupRequestIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Only reception can raise a deposit top-up request")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Cannot request a top-up for a discharged admission")
    if body.requested_amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be greater than zero")

    req = AdmissionDepositTopupRequest(
        admission_id=a.id, requested_amount=body.requested_amount, reason=body.reason,
        requested_by=current_doctor.id,
    )
    db.add(req)

    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    db.add(Notification(
        hospital_id=a.hospital_id,
        source_key=f"deposit_topup_request:{req.id}" if req.id else f"deposit_topup_request:{admission_id}:{now_ist_naive().isoformat()}",
        type="deposit_topup_request", severity="info",
        title="Deposit Top-up Requested",
        message=f"Rs.{body.requested_amount:.2f} top-up requested for {patient.name if patient else 'patient'} — {a.ward}, Bed {a.bed_number}.",
        link_type="admission_topup", link_id=a.id,
    ))
    db.commit()
    return {"message": "Top-up request raised", "id": req.id}


@router.post("/{admission_id}/topup-requests/{request_id}/cancel")
def cancel_topup_request(admission_id: str, request_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    req = db.query(AdmissionDepositTopupRequest).filter(AdmissionDepositTopupRequest.id == request_id, AdmissionDepositTopupRequest.admission_id == a.id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Top-up request not found")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="Only a pending request can be cancelled")
    req.status = "cancelled"
    req.resolved_at = now_ist_naive()
    resolve_notification(db, a.hospital_id, f"deposit_topup_request:{req.id}")
    db.commit()
    return {"message": "Top-up request cancelled"}


@router.post("/{admission_id}/topup-requests/{request_id}/collect")
def collect_topup_request(admission_id: str, request_id: int, body: CollectTopupIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized to collect payment")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    # Row lock: two collects at the same moment must not record two deposits.
    req = db.query(AdmissionDepositTopupRequest).filter(AdmissionDepositTopupRequest.id == request_id, AdmissionDepositTopupRequest.admission_id == a.id).with_for_update().first()
    if not req:
        raise HTTPException(status_code=404, detail="Top-up request not found")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="This request has already been resolved")
    if not body.payment_method:
        raise HTTPException(status_code=400, detail="Please select how payment was collected")

    deposit = AdmissionDeposit(
        admission_id=a.id, amount=req.requested_amount, payment_method=body.payment_method,
        note="Top-up collected", collected_by=current_doctor.id,
    )
    db.add(deposit)
    db.flush()
    req.status = "collected"
    req.deposit_id = deposit.id
    req.resolved_at = now_ist_naive()
    resolve_notification(db, a.hospital_id, f"deposit_topup_request:{req.id}")
    db.commit()
    return {"message": "Top-up collected", "amount_collected": req.requested_amount}

@router.get("/{admission_id}/discharge-preview")
def discharge_preview(admission_id: str, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    """Shows what's owed BEFORE committing discharge — reception collects this first."""
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    log_record_access(db, current_doctor, "admission_discharge_preview_viewed", "admission", a.id, f"Admission {a.id}")
    items, subtotal, gst_total, charges_total, deposit_total, balance = _settlement_summary(db, a)
    return {
        "items": items, "subtotal": subtotal, "gst_total": gst_total, "charges_total": charges_total,
        "deposit_total": deposit_total, "balance": balance,
        "amount_due": max(balance, 0), "refund_due": max(-balance, 0),
        "balance_collected": a.balance_collected,
        "balance_payment_method": a.balance_payment_method,
    }

@router.post("/{admission_id}/collect-balance")
def collect_balance(admission_id: str, body: CollectBalanceIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Collecting the running-bill balance is now its own explicit step,
    separate from Discharge Patient — reception collects the money, confirms
    it, and only then does the Discharge Patient action become available.
    Re-collecting is allowed (e.g. a late charge added after the first
    collection) — it just overwrites the recorded method/timestamp."""
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Only reception can collect payment")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Already discharged")
    if body.payment_method not in ("cash", "card", "upi"):
        raise HTTPException(status_code=400, detail="Invalid payment method")

    items, subtotal, gst_total, charges_total, deposit_total, balance = _settlement_summary(db, a)
    amount_due = max(balance, 0)

    a.balance_collected = True
    a.balance_payment_method = body.payment_method
    a.balance_collected_at = now_ist_naive()
    a.balance_collected_by = current_doctor.id
    db.commit()

    log_action(
        db, current_doctor, action="admission_balance_collected", target_type="admission", target_id=a.id,
        target_label=a.public_token, details=f"Rs.{amount_due:.2f} via {body.payment_method}"
    )
    return {"message": "Payment collected", "amount_collected": amount_due}


@router.post("/{admission_id}/discharge")
def discharge_patient(admission_id: str, body: DischargeIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["receptionist", "admin"]:
        raise HTTPException(status_code=403, detail="Only reception can discharge a patient")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if a.status != "admitted":
        raise HTTPException(status_code=400, detail="Already discharged")

    discharge_type = (body.discharge_type or "planned").strip().lower()
    if discharge_type not in VALID_DISCHARGE_TYPES:
        raise HTTPException(status_code=400, detail="Invalid discharge type")

    # A nurse-initiated referral grants reception discharge authority for
    # this admission going forward — skips the usual doctor discharge-order
    # gate, but only for the referral_transfer path itself.
    if discharge_type == "referral_transfer" and a.referral_discharge_authorized:
        pass
    elif not a.discharge_order_at:
        raise HTTPException(status_code=400, detail="A doctor must place the discharge order before this patient can be discharged")

    outbound_referral = None
    if discharge_type == "referral_transfer":
        from app.models.cross_hospital_referral import CrossHospitalReferral
        if not a.pending_outbound_referral_id:
            raise HTTPException(status_code=400, detail="No active outbound referral to transfer this patient against")
        outbound_referral = db.query(CrossHospitalReferral).filter(CrossHospitalReferral.id == a.pending_outbound_referral_id).first()
        if not outbound_referral or outbound_referral.status != "pending":
            raise HTTPException(status_code=400, detail="This referral is no longer awaiting departure — refresh and try again")

    if discharge_type == "lama_dama":
        if not (body.discharge_summary or "").strip():
            raise HTTPException(status_code=400, detail="A discharge summary documenting condition at time of leaving is required for LAMA/DAMA")
        # The consent-on-file requirement was tied to the digital-signature
        # consent feature, which has been removed (too much overhead for
        # staff to scan/upload signatures) — LAMA/DAMA no longer gates on it.
    elif discharge_type == "death":
        if not body.time_of_death:
            raise HTTPException(status_code=400, detail="Time of death is required")
        if not body.certifying_doctor_id:
            raise HTTPException(status_code=400, detail="Certifying doctor is required")
        if not (body.cause_of_death or "").strip():
            raise HTTPException(status_code=400, detail="Cause of death documentation is required")
        if body.is_mlc is None:
            raise HTTPException(status_code=400, detail="Please indicate whether this is a Medico-Legal Case (MLC)")

    # Billing and deposit-refund proceed exactly the same regardless of
    # discharge_type — no charge waiver for LAMA/DAMA, and for a death the
    # refund is simply routed to whichever payout details staff enter below
    # (next of kin) via the existing refund_channel flow.
    items, subtotal, gst_total, charges_total, deposit_total, balance = _settlement_summary(db, a)
    amount_due = max(balance, 0)
    refund_due = max(-balance, 0)

    # Payment is now collected as its own separate step (POST .../collect-balance)
    # before Discharge Patient is even reachable — this just verifies that
    # already happened, rather than accepting a fresh self-attestation here.
    if amount_due > 0 and not a.balance_collected:
        raise HTTPException(status_code=402, detail=f"Payment of Rs.{amount_due:.2f} is still pending (deposit Rs.{deposit_total:.2f} vs charges Rs.{charges_total:.2f}) — collect payment before discharge can proceed")
    if refund_due > 0 and not body.refund_channel:
        raise HTTPException(status_code=400, detail=f"Deposit exceeds charges by Rs.{refund_due:.2f} — select how the refund will be paid out")

    a.status = "discharged"
    a.discharge_date = now_ist_naive()
    a.discharge_summary = body.discharge_summary

    # Tests ordered but never collected die with the admission: they leave the
    # lab queue and can never add a charge to the closed bill (nothing was
    # billed yet, so there is nothing to refund). Samples already collected
    # keep going so the lab can finish and release the result.
    for _pending in db.query(TestOrder).filter(
        TestOrder.admission_id == a.id, TestOrder.status == "paid"
    ).all():
        _pending.status = "cancelled"
        _pending.queued_at = None
    a.discharge_type = discharge_type
    a.discharging_doctor_id = body.discharging_doctor_id or a.admitting_doctor_id
    a.course_in_hospital = (body.course_in_hospital or "").strip() or None
    a.procedures_performed = (body.procedures_performed or "").strip() or None
    a.discharge_diagnosis = (body.discharge_diagnosis or "").strip() or None
    a.condition_at_discharge = (body.condition_at_discharge or "").strip() or None
    a.medications_on_discharge = (body.medications_on_discharge or "").strip() or None
    a.follow_up_instructions = (body.follow_up_instructions or "").strip() or None
    if discharge_type == "lama_dama":
        a.capacity_evaluation_note = (body.capacity_evaluation_note or "").strip() or None
    elif discharge_type == "death":
        a.time_of_death = parse_to_ist_naive(body.time_of_death)
        a.certifying_doctor_id = body.certifying_doctor_id
        a.cause_of_death = body.cause_of_death.strip()
        a.is_mlc = body.is_mlc

    if discharge_type == "referral_transfer" and outbound_referral:
        # This discharge action IS the "mark departed" step — no separate
        # button/state. Closes the pre-departure reject window at the
        # receiving hospital (reject only checks status=="pending", so
        # flipping to "departed" here does that automatically) and fires
        # the departed notification/Emergency-Intake handoff there.
        outbound_referral.status = "departed"
        outbound_referral.departed_at = now_ist_naive()
        to_hospital = db.query(Hospital).filter(Hospital.id == outbound_referral.to_hospital_id).first()
        from app.utils.notify import notify_referral_departed
        notify_referral_departed(db, outbound_referral.to_hospital_id, outbound_referral.id, outbound_referral.patient_name, hospital.name if (hospital := db.query(Hospital).filter(Hospital.id == a.hospital_id).first()) else "the referring hospital")

    db.commit()

    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    hospital = db.query(Hospital).filter(Hospital.id == a.hospital_id).first()

    invoice = Invoice(
        checkin_id=None, admission_id=a.id, patient_id=a.patient_id, hospital_id=a.hospital_id,
        items_json=json.dumps(items), grand_total=charges_total, subtotal=subtotal, gst_total=gst_total,
        amount_collected=amount_due,
        generated_by=current_doctor.id, generated_from="admission_discharge",
        payment_method=a.balance_payment_method,
        receipt_number=next_receipt_number(db, hospital),
        place_of_supply=hospital.state,
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)
    invoice.verify_hash = generate_verify_hash(invoice.id, invoice.hospital_id)

    admitting_doctor = db.query(Doctor).filter(Doctor.id == a.admitting_doctor_id).first()
    pdf_path = generate_invoice_pdf(
        invoice.id, hospital, items, charges_total, patient, admitting_doctor,
        receipt_number=invoice.receipt_number, place_of_supply=invoice.place_of_supply,
        admission_date=a.admission_date, discharge_date=a.discharge_date,
        subtotal=subtotal, gst_total=gst_total, verify_hash=invoice.verify_hash, is_duplicate=False,
        deposit_paid=deposit_total, amount_collected_now=amount_due, refund_due=refund_due,
    )
    a.discharge_invoice_id = invoice.id

    if refund_due > 0:
        # Settled right here at discharge; the Refunds page keeps the record and admin gets the notification.
        _ipd_refund = Refund(
            patient_id=a.patient_id, hospital_id=a.hospital_id, source_type="ipd_deposit", source_id=a.id,
            amount=refund_due, channel=body.refund_channel,
            status="completed",
            reason="Deposit balance refund at discharge", processed_by=current_doctor.id,
            settled_at=now_ist_naive(), settled_by=current_doctor.id,
        )
        db.add(_ipd_refund)
        db.flush()
        from app.utils.refund_notify import notify_admin_refund
        notify_admin_refund(db, _ipd_refund, current_doctor, patient.name if patient else None, kind="paid")
    db.commit()

    return {
        "message": "Patient discharged", "invoice_id": invoice.id,
        "subtotal": subtotal, "gst_total": gst_total, "grand_total": charges_total, "deposit_total": deposit_total,
        "refund_due": refund_due,
        "amount_collected": amount_due,
    }


@router.get("/{admission_id}/invoice/pdf")
def download_discharge_invoice(admission_id: str, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    log_record_access(db, current_doctor, "admission_invoice_downloaded", "admission", a.id, f"Admission {a.id}")
    if not a.discharge_invoice_id:
        raise HTTPException(status_code=404, detail="No discharge invoice yet")
    invoice = db.query(Invoice).filter(Invoice.id == a.discharge_invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")

    if True:  # always rebuild from stored data; Step 5 makes this in-memory
        # Self-heal (item 12): the file was lost (redeploy/disk swap/manual
        # cleanup) — regenerate from the invoice's own stored data instead
        # of permanently 404ing, same as the OPD download path already does.
        patient = db.query(Patient).filter(Patient.id == invoice.patient_id).first()
        hospital = db.query(Hospital).filter(Hospital.id == invoice.hospital_id).first()
        admitting_doctor = db.query(Doctor).filter(Doctor.id == a.admitting_doctor_id).first()
        if not invoice.verify_hash:
            invoice.verify_hash = generate_verify_hash(invoice.id, invoice.hospital_id)
        _items, _subtotal, _gst_total, _charges_total, deposit_total, balance = _settlement_summary(db, a)
        refund_due = max(-balance, 0)
        pdf_path = generate_invoice_pdf(
            invoice.id, hospital, json.loads(invoice.items_json), invoice.grand_total, patient, admitting_doctor,
            receipt_number=invoice.receipt_number, place_of_supply=invoice.place_of_supply,
            admission_date=a.admission_date, discharge_date=a.discharge_date,
            subtotal=invoice.subtotal, gst_total=invoice.gst_total, verify_hash=invoice.verify_hash,
            is_duplicate=True, deposit_paid=deposit_total, amount_collected_now=invoice.amount_collected,
            refund_due=refund_due,
        )
        db.commit()

    return pdf_response(pdf_path, f"discharge_invoice_{invoice.receipt_number or invoice.id}.pdf")


# Ward-level critical thresholds for the standard IPD vitals fields — deliberately
# tighter than IPD_VITALS_RULES' min/max in admission-detail.html, which are only
# client-side "does this look like a typo" sanity bounds (e.g. SpO2 50-100 with no
# warning), not clinical alert thresholds. Weight/Height are excluded — not acute,
# time-sensitive vitals — and so is any freeform "+ Add" field a nurse can add,
# since it has no fixed meaning to threshold-check against.
VITALS_CRITICAL_THRESHOLDS = {
    "Pulse": (50, 130),                 # bpm
    "Temperature": (95, 103),           # °F
    "SpO2": (90, None),                 # % — no clinically meaningful upper bound
    "Respiratory Rate": (10, 30),       # /min
    "Blood Sugar (GRBS)": (70, 400),    # mg/dL
}
BP_CRITICAL_SYSTOLIC = (90, 180)   # mmHg
BP_CRITICAL_DIASTOLIC = (60, 120)  # mmHg


def _parse_leading_number(raw: str):
    """Vitals values are stored with their unit already appended by the
    frontend (e.g. '98 %', '39.5 °F') — pull the leading number off before
    comparing against a threshold."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)", raw or "")
    return float(m.group(1)) if m else None


def _check_vitals_critical_breach(data: dict) -> list:
    """Checks only the standard, structured vitals fields against the
    thresholds above. Returns a list of human-readable breach descriptions,
    empty if nothing crossed a threshold."""
    breaches = []

    bp_raw = data.get("Blood Pressure")
    if bp_raw and "/" in bp_raw:
        sys_part, dia_part = bp_raw.split("/", 1)
        sys_val = _parse_leading_number(sys_part)
        dia_val = _parse_leading_number(dia_part)
        if sys_val is not None:
            if sys_val < BP_CRITICAL_SYSTOLIC[0]:
                breaches.append(f"Blood Pressure {bp_raw} (systolic critical low — threshold <{BP_CRITICAL_SYSTOLIC[0]})")
            elif sys_val > BP_CRITICAL_SYSTOLIC[1]:
                breaches.append(f"Blood Pressure {bp_raw} (systolic critical high — threshold >{BP_CRITICAL_SYSTOLIC[1]})")
        if dia_val is not None:
            if dia_val < BP_CRITICAL_DIASTOLIC[0]:
                breaches.append(f"Blood Pressure {bp_raw} (diastolic critical low — threshold <{BP_CRITICAL_DIASTOLIC[0]})")
            elif dia_val > BP_CRITICAL_DIASTOLIC[1]:
                breaches.append(f"Blood Pressure {bp_raw} (diastolic critical high — threshold >{BP_CRITICAL_DIASTOLIC[1]})")

    for field, (low, high) in VITALS_CRITICAL_THRESHOLDS.items():
        raw = data.get(field)
        if not raw:
            continue
        val = _parse_leading_number(raw)
        if val is None:
            continue
        if low is not None and val < low:
            breaches.append(f"{field} {raw} (critical low — threshold <{low})")
        if high is not None and val > high:
            breaches.append(f"{field} {raw} (critical high — threshold >{high})")

    return breaches


def _escalate_unacknowledged_critical_vitals(db: Session, hospital_id: int) -> None:
    """Same lazy-sweep shape as lab.py's _escalate_unacknowledged_critical_results
    — no background scheduler in this codebase. Escalates to nurse/ward coverage
    if the admitting doctor hasn't acknowledged within VITALS_CRITICAL_ACK_MINUTES,
    then to admin directly if still unacknowledged
    VITALS_CRITICAL_ESCALATION_GRACE_MINUTES after that."""
    now = now_ist_naive()
    rows = db.query(AdmissionVitals).join(Admission, Admission.id == AdmissionVitals.admission_id).filter(
        Admission.hospital_id == hospital_id,
        AdmissionVitals.is_critical == True,  # noqa: E712
        AdmissionVitals.critical_ack_at.is_(None),
        AdmissionVitals.critical_detected_at.isnot(None),
    ).all()

    for v in rows:
        ack_deadline = v.critical_detected_at + timedelta(minutes=settings.VITALS_CRITICAL_ACK_MINUTES)
        if now < ack_deadline:
            continue

        a = db.query(Admission).filter(Admission.id == v.admission_id).first()
        patient = db.query(Patient).filter(Patient.id == a.patient_id).first() if a else None

        if not v.critical_escalated_at:
            notify_critical_vitals_escalation(
                db, hospital_id=hospital_id, vitals_id=v.id,
                patient_name=patient.name if patient else "patient",
                critical_note=v.critical_note, stage="nurse_ward",
                ward=a.ward if a else None, bed_number=a.bed_number if a else None,
            )
            v.critical_escalated_at = now
            db.commit()
            continue

        final_deadline = v.critical_escalated_at + timedelta(minutes=settings.VITALS_CRITICAL_ESCALATION_GRACE_MINUTES)
        if now < final_deadline:
            continue

        notify_critical_vitals_escalation(
            db, hospital_id=hospital_id, vitals_id=v.id,
            patient_name=patient.name if patient else "patient",
            critical_note=v.critical_note, stage="admin",
            ward=a.ward if a else None, bed_number=a.bed_number if a else None,
        )
        db.commit()


@router.get("/{admission_id}/vitals")
def list_admission_vitals(admission_id: str, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    # Visible to everyone with access to admission-detail.html (item 49) —
    # no role check beyond the usual hospital-scoped admission lookup.
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    rows = db.query(AdmissionVitals).filter(AdmissionVitals.admission_id == a.id).order_by(AdmissionVitals.recorded_at.desc()).all()
    out = []
    for v in rows:
        recorder = db.query(Doctor).filter(Doctor.id == v.recorded_by).first()
        try:
            data = json.loads(v.data)
        except (TypeError, ValueError):
            data = {}
        out.append({
            "id": v.id, "data": data,
            "recorded_by_name": f"{recorder.title} {recorder.name}" if recorder else "Unknown",
            "recorded_at": v.recorded_at.isoformat() if v.recorded_at else None,
            "is_critical": v.is_critical, "critical_note": v.critical_note,
            "critical_ack_at": v.critical_ack_at.isoformat() if v.critical_ack_at else None,
        })
    return out


@router.post("/{admission_id}/vitals")
def add_admission_vitals(admission_id: str, body: AdmissionVitalsIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    # Nurse-only, and always allowed — whether or not vitals were already
    # recorded today (item 49: "any time, whether or not already recorded").
    if current_doctor.role.value != "nurse":
        raise HTTPException(status_code=403, detail="Only a nurse can record vitals here")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    cleaned = {k: v for k, v in (body.data or {}).items() if str(k).strip() and str(v).strip()}
    if not cleaned:
        raise HTTPException(status_code=400, detail="At least one vitals value is required")
    row = AdmissionVitals(admission_id=a.id, recorded_by=current_doctor.id, data=json.dumps(cleaned))
    breaches = _check_vitals_critical_breach(cleaned)
    if breaches:
        row.is_critical = True
        row.critical_note = "; ".join(breaches)
        row.critical_detected_at = now_ist_naive()
    db.add(row)
    db.commit()
    db.refresh(row)
    if breaches:
        patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
        notify_critical_vitals(
            db, hospital_id=current_doctor.hospital_id, vitals_id=row.id,
            patient_name=patient.name if patient else "patient",
            doctor_id=a.admitting_doctor_id, critical_note=row.critical_note,
            ward=a.ward, bed_number=a.bed_number,
        )
        db.commit()
    return {"id": row.id, "message": "Vitals recorded", "is_critical": bool(breaches), "critical_note": row.critical_note}


@router.post("/{admission_id}/vitals/{vitals_id}/acknowledge-critical")
def acknowledge_critical_vitals(admission_id: str, vitals_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Same shape as lab.py's acknowledge_critical_result — stops the
    escalation clock and clears both the critical_vitals and
    critical_vitals_escalation bell notifications for this specific reading."""
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    v = db.query(AdmissionVitals).filter(AdmissionVitals.id == vitals_id, AdmissionVitals.admission_id == a.id).first()
    if not v:
        raise HTTPException(status_code=404, detail="Vitals reading not found")
    if not v.is_critical:
        raise HTTPException(status_code=400, detail="This reading has no active critical-vitals alert")
    if current_doctor.role.value not in ("admin",) and current_doctor.id != a.admitting_doctor_id:
        raise HTTPException(status_code=403, detail="Only the admitting doctor or an admin can acknowledge this")

    v.critical_ack_at = now_ist_naive()
    resolve_notifications_for_link(db, current_doctor.hospital_id, "critical_vitals", v.id)
    resolve_notifications_for_link(db, current_doctor.hospital_id, "critical_vitals_escalation", v.id)
    db.commit()
    return {"id": v.id, "critical_ack_at": v.critical_ack_at.isoformat()}

@router.get("/vitals-token-for/{vitals_id}")
def token_for_vitals(vitals_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Used by the notification bell to deep-link a critical_vitals /
    critical_vitals_escalation notification (keyed by the specific vitals
    reading, not the admission) into admission-detail.html — same
    token-for-admission navigation pattern as token_for_admission."""
    v = scoped.get_vitals(db, vitals_id, current_doctor.hospital_id)
    a = scoped.get_admission(db, v.admission_id, current_doctor.hospital_id)
    return {"token": a.public_token}

@router.get("/{admission_id}/progress-notes")
def list_progress_notes(admission_id: str, current_doctor: Doctor = Depends(require_roles(*ADMISSION_ROLES)), db: Session = Depends(get_db)):
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    log_record_access(db, current_doctor, "admission_notes_viewed", "admission", a.id, f"Admission {a.id}")
    notes = db.query(AdmissionProgressNote).filter(AdmissionProgressNote.admission_id == a.id).order_by(AdmissionProgressNote.created_at.desc()).all()
    out = []
    for n in notes:
        author = db.query(Doctor).filter(Doctor.id == n.doctor_id).first()
        out.append({
            "id": n.id, "note": n.note,
            "doctor_name": f"{author.title} {author.name}" if author else "Unknown",
            "created_at": n.created_at.isoformat() if n.created_at else None,
        })
    return out


@router.post("/{admission_id}/progress-notes")
def add_progress_note(admission_id: str, body: ProgressNoteIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    if current_doctor.role.value not in ["doctor", "nurse", "admin"]:
        raise HTTPException(status_code=403, detail="Only a doctor or nurse can add a progress note")
    a = _get_admission_or_404(db, admission_id, current_doctor.hospital_id)
    if not (body.note or "").strip():
        raise HTTPException(status_code=400, detail="Note cannot be empty")
    note = AdmissionProgressNote(admission_id=a.id, doctor_id=current_doctor.id, note=body.note.strip())
    db.add(note)
    db.commit()
    db.refresh(note)
    return {"id": note.id, "message": "Progress note added"}