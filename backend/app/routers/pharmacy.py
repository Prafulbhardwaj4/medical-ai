from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_
from datetime import date, datetime
import json

from pydantic import BaseModel
from datetime import datetime
from typing import Optional
from app.database import get_db
from app.utils.note_fields import active, stopped_names
from app.models.doctor import Doctor
from app.utils.plan_gate import require_feature
from app.models.patient import Patient
from app.models.consultation import Consultation
from app.models.medicine_order import MedicineOrder
from app.models.medicine_order_return import MedicineOrderReturn
from app.models.hospital_medicine import HospitalMedicine
from app.models.refund import Refund
from app.schemas.patient import PaymentMethodIn
from app.utils.auth import get_current_doctor, ist_today, ist_day_bounds
from app.utils.roles import require_roles
from app.utils.timezone import now_ist_naive
from app.utils.audit import log_action
from app.utils.order_lifecycle import is_order_expired, refresh_consultation_dispensed
from app.models.medicine_order_batch import MedicineOrderBatch
from app.utils.inventory import sellable_stock, line_total, ipd_out_of_stock
from app.routers.attendance import require_present
from app.routers.refunds import VALID_CHANNELS

router = APIRouter(prefix="/pharmacy", tags=["pharmacy"], dependencies=[Depends(require_feature("pharmacy", "Pharmacy"))])


def _consultation_for_token(db: Session, token_number: str, current_doctor: Doctor):
    """Consultation by token, scoped to the caller's hospital (via its patient).
    Same 404 whether the token doesn't exist or belongs to another hospital."""
    consultation = (
        db.query(Consultation)
        .join(Patient, Consultation.patient_id == Patient.id)
        .filter(
            Consultation.token_number == token_number,
            Consultation.is_voided == False,
            Patient.hospital_id == current_doctor.hospital_id,
        )
        .first()
    )
    if not consultation:
        raise HTTPException(status_code=404, detail="Prescription not found")
    return consultation


def require_pharmacy(current_doctor: Doctor):
    if current_doctor.role.value not in ["pharmacy", "admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")


def _generic_identity(db: Session, catalog_medicine_id: int):
    """Resolves a catalog row — which may be a brand-specific row — to the
    underlying generic drug identity, so Schedule X repeat checks match
    across different brands of the same controlled substance."""
    med = db.query(HospitalMedicine).filter(HospitalMedicine.id == catalog_medicine_id).first()
    if not med:
        return None
    if med.parent_medicine_id:
        parent = db.query(HospitalMedicine).filter(HospitalMedicine.id == med.parent_medicine_id).first()
        if parent:
            return parent.generic_name
    return med.generic_name


def _schedule_x_repeat_block(db: Session, order: "MedicineOrder"):
    """Returns a blocking error message if this Schedule X order is an
    unauthorized repeat dispense for this patient, else None."""
    if not order.catalog_medicine_id:
        return None
    medicine = db.query(HospitalMedicine).filter(HospitalMedicine.id == order.catalog_medicine_id).first()
    if not medicine or medicine.schedule != "x":
        return None

    generic = _generic_identity(db, order.catalog_medicine_id)
    if not generic:
        return None

    prior = db.query(MedicineOrder).join(
        HospitalMedicine, MedicineOrder.catalog_medicine_id == HospitalMedicine.id
    ).filter(
        MedicineOrder.patient_id == order.patient_id,
        MedicineOrder.hospital_id == order.hospital_id,
        MedicineOrder.status == "dispensed",
        MedicineOrder.id != order.id,
        HospitalMedicine.schedule == "x",
    ).all()
    has_prior = any(_generic_identity(db, p.catalog_medicine_id) == generic for p in prior)

    if has_prior and not order.repeat_authorized:
        return f"{order.medicine_name} is a Schedule X repeat dispense for this patient — needs doctor authorization before it can be dispensed again."
    return None


@router.get("/admission-queue")
def get_pharmacy_admission_queue(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Medicines doctors have ordered for currently-admitted patients — visibility
    only, no payment collected here (billed automatically at order time, in
    admissions.py). Pharmacy just needs to see what to send to the ward and
    mark it sent. Same same-day cutoff as the Waiting Queue: an order only
    shows if it was placed today or dispensed today — it drops off at
    midnight either way, fresh list next day."""
    require_pharmacy(current_doctor)
    from app.models.admission import Admission, AdmissionMedicationOrder

    today_start, today_end = ist_day_bounds()

    orders = (
        db.query(AdmissionMedicationOrder, Admission)
        .join(Admission, AdmissionMedicationOrder.admission_id == Admission.id)
        .filter(
            Admission.hospital_id == current_doctor.hospital_id,
            Admission.status == "admitted",
            AdmissionMedicationOrder.is_active == True,  # noqa: E712
            AdmissionMedicationOrder.sourced_outside == False,  # noqa: E712
            or_(
                AdmissionMedicationOrder.created_at.between(today_start, today_end),
                AdmissionMedicationOrder.dispensed_at.between(today_start, today_end),
            ),
        )
        .order_by(AdmissionMedicationOrder.created_at.desc())
        .all()
    )

    from app.utils.batch import by_id
    patients_by_id = by_id(db, Patient, [a.patient_id for _, a in orders])
    medicines_by_id = by_id(db, HospitalMedicine, [o.medicine_id for o, _ in orders])
    prescribers = by_id(db, Doctor, [o.prescribed_by for o, _ in orders])

    result = []
    for o, a in orders:
        patient = patients_by_id.get(a.patient_id)
        medicine = medicines_by_id.get(o.medicine_id)
        prescriber = prescribers.get(o.prescribed_by)
        result.append({
            "id": o.id,
            "admission_id": a.id,
            "admission_token": a.public_token,
            "patient_id": a.patient_id,
            "patient_name": patient.name if patient else "Unknown",
            "ward": a.ward,
            "bed_number": a.bed_number,
            "medicine_name": o.medicine_name,
            "strength": medicine.strength if medicine else None,
            "quantity": o.quantity,
            "dosage": o.dosage,
            "route": o.route,
            "frequency_note": o.frequency_note,
            "prescriber_name": f"{prescriber.title} {prescriber.name}" if prescriber else None,
            "prescriber_role": prescriber.role.value if prescriber else None,
            "ordered_at": o.created_at.isoformat() if o.created_at else None,
            "dispensed_at": o.dispensed_at.isoformat() if o.dispensed_at else None,
            "is_out_of_stock": bool((not o.dispensed_at) and ipd_out_of_stock(db, o, medicine)),
            "awaiting_authorization": o.repeat_auth_status == "pending",
            "substitution_pending": bool(o.is_out_of_stock and db.query(AdmissionMedicationOrder.id).filter(
                AdmissionMedicationOrder.substitute_for_id == o.id,
                AdmissionMedicationOrder.substitution_status == "pending_approval",
            ).first()),
        })
    return result


def _unresolved_in_list(db: Session, order) -> list:
    """Other medicines ordered together with this one (same order_batch_id) that cannot be
    sent yet. Pharmacy cannot press Mark Sent on any of them until every one is resolved."""
    from app.models.admission import AdmissionMedicationOrder
    if not order.order_batch_id:
        return []
    siblings = db.query(AdmissionMedicationOrder).filter(
        AdmissionMedicationOrder.admission_id == order.admission_id,
        AdmissionMedicationOrder.order_batch_id == order.order_batch_id,
        AdmissionMedicationOrder.id != order.id,
        AdmissionMedicationOrder.is_active == True,  # noqa: E712
        AdmissionMedicationOrder.dispensed_at.is_(None),
        AdmissionMedicationOrder.sourced_outside == False,  # noqa: E712
    ).all()
    issues = []
    for s in siblings:
        if s.repeat_auth_status == "pending":
            issues.append(f"{s.medicine_name} is waiting for the doctor's Schedule X authorization")
        elif ipd_out_of_stock(db, s):
            waiting = db.query(AdmissionMedicationOrder.id).filter(
                AdmissionMedicationOrder.substitute_for_id == s.id,
                AdmissionMedicationOrder.substitution_status == "pending_approval",
            ).first()
            issues.append(
                f"{s.medicine_name}: its substitute is waiting for the doctor's approval" if waiting
                else f"{s.medicine_name} is out of stock, substitute it"
            )
    return issues


@router.post("/admission-orders/{order_id}/dispense")
def dispense_admission_medicine(
    order_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Marks a medicine order as physically handed to the ward. Stock is
    deducted upfront at ORDER time (see add_medication_order in
    admissions.py) — that part is unchanged. Billing, however, now happens
    right here, at the moment pharmacy actually sends it, not when the
    doctor/nurse advised it — advising a medicine that's later stopped or
    never picked up before discharge should never show up on the bill."""
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)
    from app.models.admission import Admission, AdmissionMedicationOrder, AdmissionCharge

    order = (
        db.query(AdmissionMedicationOrder)
        .join(Admission, AdmissionMedicationOrder.admission_id == Admission.id)
        .filter(AdmissionMedicationOrder.id == order_id, Admission.hospital_id == current_doctor.hospital_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.substitution_status in ("pending_approval", "rejected"):
        raise HTTPException(status_code=400, detail="This substitute is not approved by the doctor, so it cannot be sent.")
    if not order.is_active:
        raise HTTPException(status_code=400, detail="The doctor stopped this medicine — it can no longer be sent. Refresh the list.")
    if order.dispensed_at:
        raise HTTPException(status_code=400, detail="Already sent to the ward")
    if order.repeat_auth_status == "pending":
        raise HTTPException(status_code=400, detail="Schedule X repeat: waiting for the doctor's authorization. It cannot be sent until approved.")
    # Stock is checked live here, not from a flag someone set by hand.
    if ipd_out_of_stock(db, order):
        order.is_out_of_stock = True
        db.commit()
        raise HTTPException(status_code=400, detail="Out of stock (or only expired stock is left). Substitute this medicine instead of marking it sent")
    if order.is_out_of_stock:
        order.is_out_of_stock = False  # stock is available again
    _unresolved = _unresolved_in_list(db, order)
    if _unresolved:
        raise HTTPException(status_code=400, detail="Resolve every medicine in this list before sending any of it: " + "; ".join(_unresolved))
    _adm_check = db.query(Admission).filter(Admission.id == order.admission_id).first()
    if not _adm_check or _adm_check.status != "admitted":
        raise HTTPException(status_code=400, detail="This patient is no longer admitted — nothing can be sent or billed")

    if not order.sourced_outside:
        if order.medicine_id:
            from app.utils.inventory import deduct_stock_fefo
            medicine = db.query(HospitalMedicine).filter(HospitalMedicine.id == order.medicine_id).with_for_update().first()
            # The ONLY place admitted-patient stock moves: FEFO, expired batches skipped,
            # in the same step as the bill line. Remember which batches it came from for returns.
            if medicine:
                _units = order.quantity * (medicine.pack_size or 1)
                _res = deduct_stock_fefo(db, medicine.id, _units, round_to_pack=True)
                order.stock_allocations = json.dumps(_res.get("allocations", []))
            unit_price = (medicine.price_per_pack if medicine and medicine.price_per_pack
                          else ((medicine.price or 0) * (medicine.pack_size or 1)) if medicine else 0)
        else:
            unit_price = order.manual_unit_price or 0.0
        a = db.query(Admission).filter(Admission.id == order.admission_id).first()
        db.add(AdmissionCharge(
            admission_id=a.id, charge_type="medicine",
            description=order.medicine_name,
            amount=unit_price, quantity=order.quantity, added_by=current_doctor.id, charged_at=now_ist_naive(),
        ))

    order.dispensed_at = now_ist_naive()
    order.dispensed_by = current_doctor.id
    _sent_med = db.query(HospitalMedicine).filter(HospitalMedicine.id == order.medicine_id).first() if order.medicine_id else None
    if _sent_med and _sent_med.schedule == "x" and not order.sourced_outside:
        _adm_for_log = db.query(Admission).filter(Admission.id == order.admission_id).first()
        log_action(
            db, current_doctor,
            action="schedule_x_dispensed",
            target_type="admission_medication_order",
            target_id=order.id,
            target_label=order.medicine_name,
            details=json.dumps({
                "patient_id": _adm_for_log.patient_id if _adm_for_log else None,
                "quantity": order.quantity,
                "repeat": order.repeat_auth_status == "authorized",
                "repeat_authorized_by": order.repeat_authorized_by,
                "ipd": True,
            }),
            hospital_id=current_doctor.hospital_id
        )
    db.commit()
    return {"message": "Marked as sent to ward"}

class SubstituteAdmissionMedIn(BaseModel):
    medicine_id: Optional[int] = None
    medicine_name: str
    manual_unit_price: Optional[float] = None


@router.post("/admission-orders/{order_id}/mark-out-of-stock")
def mark_admission_medicine_out_of_stock(
    order_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Flags an already-ordered/billed admission medicine as unavailable at
    the pharmacy counter. This never touches billing or stock — those
    already happened upfront at order time — it just hides the normal
    Sent/Dispensed action on this order and opens up the Substitute flow."""
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)
    from app.models.admission import Admission, AdmissionMedicationOrder

    order = (
        db.query(AdmissionMedicationOrder)
        .join(Admission, AdmissionMedicationOrder.admission_id == Admission.id)
        .filter(AdmissionMedicationOrder.id == order_id, Admission.hospital_id == current_doctor.hospital_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.dispensed_at:
        raise HTTPException(status_code=400, detail="Already dispensed")

    if not ipd_out_of_stock(db, order):
        raise HTTPException(status_code=400, detail="In-date stock is available, so this cannot be marked out of stock. Send it as ordered.")
    order.is_out_of_stock = True
    db.commit()
    return {"message": "Marked out of stock"}


@router.post("/admission-orders/{order_id}/substitute")
def substitute_admission_medicine(
    order_id: int,
    body: SubstituteAdmissionMedIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Replaces an out-of-stock admission medicine order with a substitute.
    Billing now happens at dispense time (not order time), and this
    original order was never dispensed — checked below — so it was never
    billed in the first place and there's nothing to reverse. Stock for the
    substitute is still deducted upfront here, same as a normal order. The
    admitting doctor is notified by name, naming both the substitute
    medicine and the staff member who made the call, since they never
    approved this specific swap."""
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)
    from app.models.admission import Admission, AdmissionMedicationOrder, AdmissionCharge
    from app.models.notification import Notification
    from app.utils.inventory import deduct_stock_fefo

    original = (
        db.query(AdmissionMedicationOrder)
        .join(Admission, AdmissionMedicationOrder.admission_id == Admission.id)
        .filter(AdmissionMedicationOrder.id == order_id, Admission.hospital_id == current_doctor.hospital_id)
        .first()
    )
    if not original:
        raise HTTPException(status_code=404, detail="Order not found")
    if not ipd_out_of_stock(db, original):
        raise HTTPException(status_code=400, detail="A substitute is only allowed when the medicine is out of stock (or only expired stock is left). In-date stock is available, so send it as ordered.")
    original.is_out_of_stock = True
    if original.dispensed_at:
        raise HTTPException(status_code=400, detail="Already dispensed")

    a = db.query(Admission).filter(Admission.id == original.admission_id).first()

    # Catalog medicines only. No free-text substitutes.
    if not body.medicine_id:
        raise HTTPException(status_code=400, detail="Pick the substitute from the catalog. Free-text substitutes are not allowed.")
    medicine = db.query(HospitalMedicine).filter(
        HospitalMedicine.id == body.medicine_id, HospitalMedicine.hospital_id == current_doctor.hospital_id
    ).first()
    if not medicine or getattr(medicine, "is_active", True) is False:
        raise HTTPException(status_code=404, detail="Medicine not found in catalog")
    if original.medicine_id == medicine.id:
        raise HTTPException(status_code=400, detail="Pick a different medicine than the one that is out of stock")

    already_pending = db.query(AdmissionMedicationOrder.id).filter(
        AdmissionMedicationOrder.substitute_for_id == original.id,
        AdmissionMedicationOrder.substitution_status == "pending_approval",
    ).first()
    if already_pending:
        raise HTTPException(status_code=400, detail="A substitute for this medicine is already waiting for the doctor's approval")

    # The name is always taken from the catalog, never from the client.
    sub_name = f"{medicine.generic_name}{' ' + medicine.strength if medicine.strength else ''}"
    body.medicine_name = sub_name

    needed_units = original.quantity * (medicine.pack_size or 1)
    _sellable = sellable_stock(db, medicine)
    if not original.sourced_outside and _sellable is not None and _sellable < needed_units:
        raise HTTPException(status_code=400, detail=f"Not enough in-date stock of {sub_name} to substitute")

    # Same generic name AND same strength = automatic. Anything else needs the doctor.
    same_salt_and_strength = False
    orig_med = db.query(HospitalMedicine).filter(
        HospitalMedicine.id == original.medicine_id, HospitalMedicine.hospital_id == current_doctor.hospital_id
    ).first() if original.medicine_id else None
    if orig_med:
        _g1 = (_generic_identity(db, orig_med.id) or "").strip().lower()
        _g2 = (_generic_identity(db, medicine.id) or "").strip().lower()
        same_salt_and_strength = bool(_g1) and _g1 == _g2 and \
            (orig_med.strength or "").strip().lower() == (medicine.strength or "").strip().lower()

    if not same_salt_and_strength:
        pending_order = AdmissionMedicationOrder(
            admission_id=a.id, medicine_id=medicine.id, medicine_name=sub_name,
            quantity=original.quantity, prescribed_by=original.prescribed_by,
            substitute_for_id=original.id, order_batch_id=original.order_batch_id,
            is_active=False, substitution_status="pending_approval",
        )
        db.add(pending_order)
        db.flush()
        patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
        db.add(Notification(
            hospital_id=a.hospital_id, target_doctor_id=(a.admitting_doctor_id or original.prescribed_by),
            source_key=f"admission_med_sub_approval:{pending_order.id}",
            type="admission_medicine_substitution_approval", severity="warning",
            title=f"Approval needed: substitute medicine for {patient.name if patient else 'patient'}",
            message=f"{original.medicine_name} is out of stock. Pharmacy ({current_doctor.title} {current_doctor.name}) asks to use {sub_name} instead. It will not be sent until you approve it in the medication list.",
            link_type="admission_medicine_order", link_id=a.id, is_read=False,
        ))
        log_action(
            db, current_doctor, action="admission_med_substitution_requested",
            target_type="admission_medication_order", target_id=pending_order.id,
            target_label=f"{original.medicine_name} -> {sub_name}",
            details="Different salt or strength, sent to the admitting doctor for approval",
            hospital_id=a.hospital_id,
        )
        db.commit()
        return {"id": pending_order.id, "status": "pending_approval",
                "message": "Sent to the admitting doctor for approval. It will not be sent until approved."}

    new_order = AdmissionMedicationOrder(
        admission_id=a.id, medicine_id=medicine.id, medicine_name=sub_name,
        quantity=original.quantity,
        prescribed_by=original.prescribed_by,
        substitute_for_id=original.id, order_batch_id=original.order_batch_id,
        substitution_status="auto",
    )
    db.add(new_order)

    # Stock for the substitute moves when pharmacy sends it, not now.
    original.is_active = False
    db.flush()

    patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
    db.add(Notification(
        hospital_id=a.hospital_id, target_doctor_id=original.prescribed_by,
        source_key=f"admission_med_substitute:{new_order.id}:{now_ist_naive().isoformat()}",
        type="admission_medicine_substitute", severity="info",
        title=f"Medicine substituted — {patient.name if patient else 'patient'}",
        message=f"{original.medicine_name} was out of stock and substituted with {body.medicine_name} by {current_doctor.title} {current_doctor.name}.",
        link_type="admission_medicine_order", link_id=a.id, is_read=False,
    ))

    db.commit()
    db.refresh(new_order)
    return {"id": new_order.id, "message": "Substituted"}


@router.get("/admission-orders-history/{admission_id}")
def get_admission_medicine_dispense_history(
    admission_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Every medicine actually handed over to this admission's ward, most
    recent first — this data is never purged, so it stays available for the
    rest of the stay and beyond (including after discharge)."""
    require_pharmacy(current_doctor)
    from app.models.admission import Admission, AdmissionMedicationOrder

    a = db.query(Admission).filter(Admission.id == admission_id, Admission.hospital_id == current_doctor.hospital_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Admission not found")

    orders = (
        db.query(AdmissionMedicationOrder)
        .filter(AdmissionMedicationOrder.admission_id == a.id, AdmissionMedicationOrder.dispensed_at.isnot(None))
        .order_by(AdmissionMedicationOrder.dispensed_at.desc())
        .all()
    )
    result = []
    for o in orders:
        dispenser = db.query(Doctor).filter(Doctor.id == o.dispensed_by).first() if o.dispensed_by else None
        result.append({
            "id": o.id,
            "medicine_name": o.medicine_name,
            "quantity": o.quantity,
            "dispensed_at": o.dispensed_at.isoformat() if o.dispensed_at else None,
            "dispensed_by": f"{dispenser.title} {dispenser.name}" if dispenser else None,
        })
    return result

@router.get("/queue")
def get_pharmacy_queue(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_pharmacy(current_doctor)

    today_start, today_end = ist_day_bounds()

    requeued_consultation_ids = [
        row[0] for row in db.query(MedicineOrder.consultation_id).filter(
            MedicineOrder.hospital_id == current_doctor.hospital_id,
            MedicineOrder.queued_at >= today_start,
            MedicineOrder.queued_at <= today_end
        ).distinct().all()
    ]

    rows = (
        db.query(Consultation, Patient)
        .join(Patient, Consultation.patient_id == Patient.id)
        .filter(
            Patient.hospital_id == current_doctor.hospital_id,
            Consultation.token_number != None,
            Consultation.is_voided == False,
            # Tests-only / advice-only visits have nothing to dispense - keep them out of the queue.
            Consultation.id.in_(
                db.query(MedicineOrder.consultation_id).filter(
                    MedicineOrder.hospital_id == current_doctor.hospital_id,
                    MedicineOrder.status != "cancelled",
                )
            ),
            or_(
                Consultation.created_at.between(today_start, today_end),
                Consultation.id.in_(requeued_consultation_ids) if requeued_consultation_ids else False
            )
        )
        .order_by(desc(Consultation.created_at))
        .all()
    )

    return [
        {
            "token_number": c.token_number,
            "patient_name": p.name,
            "confirmed_at": c.created_at.isoformat(),
            "is_dispensed": c.is_dispensed,
            "dispensed_at": c.dispensed_at.isoformat() if c.dispensed_at else None,
            "verify_hash": c.verify_hash
        }
        for c, p in rows
    ]


@router.get("/prescription/{token_number}")
def get_pharmacy_prescription(
    token_number: str,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_pharmacy(current_doctor)

    consultation = _consultation_for_token(db, token_number, current_doctor)

    patient = db.query(Patient).filter(
        Patient.id == consultation.patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Prescription not found")

    doctor = db.query(Doctor).filter(Doctor.id == consultation.doctor_id).first()
    medicines = json.loads(consultation.medicines or "[]")

    medicine_orders = db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id == consultation.id
    ).order_by(MedicineOrder.id).all()

    return {
        "token_number": consultation.token_number,
        "patient_name": patient.name,
        "patient_age": patient.age,
        "patient_gender": patient.gender,
        "doctor_name": f"{doctor.title} {doctor.name}" if doctor else "—",
        "confirmed_at": consultation.created_at.isoformat(),
        "medicines": active(medicines),
        "stop_medicines": stopped_names(medicines),
        "medicine_orders": [serialize_medicine_order(m, db) for m in medicine_orders],
        "is_dispensed": consultation.is_dispensed,
        "dispensed_at": consultation.dispensed_at.isoformat() if consultation.dispensed_at else None,
        "dispensed_outside": bool(consultation.is_dispensed and _outside_dispense_logged(db, consultation.id, current_doctor.hospital_id)),
        "verify_hash": consultation.verify_hash
    }


def _outside_dispense_logged(db: Session, consultation_id: int, hospital_id: int) -> bool:
    from app.models.audit_log import AuditLog
    return db.query(AuditLog.id).filter(
        AuditLog.hospital_id == hospital_id,
        AuditLog.action == "prescription_dispensed",
        AuditLog.target_type == "consultation",
        AuditLog.target_id == consultation_id,
        AuditLog.target_label.like("%dispensed outside%"),
    ).first() is not None


class ReverseOutsideDispenseIn(BaseModel):
    reason: str


@router.post("/prescription/{token_number}/reverse-outside-dispense")
def reverse_outside_dispense(
    token_number: str,
    body: ReverseOutsideDispenseIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Undo a 'dispensed' mark made through the PUBLIC verify link (third-party pharmacy).
    Hospital stock was never touched by that mark, so nothing is restocked here."""
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)
    reason = (body.reason or "").strip()
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="Please give a reason (at least 5 characters)")

    consultation = _consultation_for_token(db, token_number, current_doctor)
    if not consultation.is_dispensed:
        raise HTTPException(status_code=400, detail="This prescription is not marked as dispensed")
    if not _outside_dispense_logged(db, consultation.id, current_doctor.hospital_id):
        raise HTTPException(status_code=400, detail="This was dispensed by the hospital pharmacy, not marked through the public link. It cannot be reversed here.")

    now = now_ist_naive()
    restored = 0
    for mo in db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id == consultation.id,
        MedicineOrder.status == "dispensed",
        MedicineOrder.dispensed_by.is_(None),  # hospital pharmacy sets this; the public mark does not
    ).all():
        mo.status = "paid"
        mo.dispensed_at = None
        mo.queued_at = now  # back in today's pending queue
        restored += 1
    consultation.is_dispensed = False
    consultation.dispensed_at = None
    log_action(
        db, current_doctor,
        action="outside_dispense_reversed",
        target_type="consultation",
        target_id=consultation.id,
        target_label=f"{consultation.token_number} (third-party dispensed mark reversed)",
        details=f"Reason: {reason}. {restored} order(s) restored to pending.",
        hospital_id=current_doctor.hospital_id
    )
    db.commit()
    return {"message": f"Reversed. {restored} order(s) are pending again.", "restored": restored}


def serialize_medicine_order(m: MedicineOrder, db: Session = None):
    stock_quantity = None
    low_stock_threshold = None
    schedule = None
    nppa_ceiling = None
    pack_rule = None
    if db is not None and m.catalog_medicine_id:
        catalog_item = db.query(HospitalMedicine).filter(HospitalMedicine.id == m.catalog_medicine_id).first()
        if catalog_item:
            stock_quantity = sellable_stock(db, catalog_item)  # excludes expired batches
            low_stock_threshold = catalog_item.low_stock_threshold
            schedule = catalog_item.schedule
            nppa_ceiling = catalog_item.nppa_ceiling_price
            if catalog_item.billing_mode == "per_pack" and (catalog_item.pack_size or 1) > 1:
                pack_rule = catalog_item.pack_size  # sold in whole packs of this many units

    already_returned = 0
    if db is not None and m.status == "dispensed":
        from app.models.medicine_order_return import MedicineOrderReturn
        already_returned = sum(r.quantity for r in db.query(MedicineOrderReturn).filter(MedicineOrderReturn.order_id == m.id).all())

    billed = m.billed_quantity if m.billed_quantity is not None else m.quantity
    return {
        "id": m.id,
        "medicine_name": m.medicine_name,
        "brand_name": m.brand_name or "",
        "dosage": m.dosage or "",
        "frequency": m.frequency or "",
        "duration": m.duration or "",
        "catalog_medicine_id": m.catalog_medicine_id,
        "schedule": schedule,
        "unit_price": m.unit_price,
        "quantity": m.quantity,
        "billed_quantity": m.billed_quantity,
        "line_total": line_total(m.unit_price, billed) if (m.unit_price is not None and billed is not None) else None,
        "included": m.included,
        "status": m.status,
        "substitute_for_id": m.substitute_for_id,
        "stock_quantity": stock_quantity,
        "low_stock_threshold": low_stock_threshold,
        "repeat_authorized": m.repeat_authorized,
        "already_returned": already_returned,
        "shortfall_quantity": m.shortfall_quantity or 0,
        "pack_size_rule": pack_rule,
        "over_ceiling": bool(nppa_ceiling is not None and m.unit_price is not None and m.unit_price > nppa_ceiling + 1e-9),
        "nppa_ceiling": nppa_ceiling,
    }


class QuantityIn(BaseModel):
    quantity: int


class LinkCatalogIn(BaseModel):
    catalog_medicine_id: int


@router.patch("/medicine-orders/{order_id}/toggle-include")
def toggle_medicine_order_include(
    order_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    order = db.query(MedicineOrder).filter(
        MedicineOrder.id == order_id,
        MedicineOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medicine order not found")
    if order.status not in ("advised", "unavailable"):
        raise HTTPException(status_code=400, detail="Cannot change inclusion after payment")

    order.included = not order.included
    # Unchecking now behaves exactly like "advised outside" — excluded from
    # payment AND from stock deduction at dispense. Re-checking reverts it
    # to a normal advised line so it can be paid/dispensed again.
    order.status = "unavailable" if not order.included else "advised"
    _c = db.query(Consultation).filter(Consultation.id == order.consultation_id).first()
    if _c:
        refresh_consultation_dispensed(db, _c)
    db.commit()
    return {"id": order.id, "included": order.included, "status": order.status}

@router.patch("/medicine-orders/{order_id}/quantity")
def set_medicine_order_quantity(
    order_id: int,
    payload: QuantityIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    if payload.quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be greater than 0")

    order = db.query(MedicineOrder).filter(
        MedicineOrder.id == order_id,
        MedicineOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medicine order not found")
    if order.status != "advised":
        raise HTTPException(status_code=400, detail="Cannot change quantity after payment")

    # Pack rule: a per-pack medicine is sold in whole packs only. Typing 9 on a 10-per-strip
    # item used to bill 9 units but deduct a full 10 - now it rounds UP to a whole pack so
    # billing and stock always agree.
    quantity = payload.quantity
    rounded_from = None
    if order.catalog_medicine_id:
        item = db.query(HospitalMedicine).filter(HospitalMedicine.id == order.catalog_medicine_id).first()
        if item and item.billing_mode == "per_pack" and (item.pack_size or 1) > 1:
            pack = item.pack_size
            whole = -(-quantity // pack) * pack
            if whole != quantity:
                rounded_from = quantity
                quantity = whole
    order.quantity = quantity
    db.commit()
    result = serialize_medicine_order(order, db)
    if rounded_from is not None:
        result["rounded_from"] = rounded_from
    return result


@router.patch("/medicine-orders/{order_id}/link-catalog")
def link_medicine_order_catalog(
    order_id: int,
    payload: LinkCatalogIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    order = db.query(MedicineOrder).filter(
        MedicineOrder.id == order_id,
        MedicineOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medicine order not found")
    if order.status != "advised":
        raise HTTPException(status_code=400, detail="Cannot relink after payment")

    catalog_item = db.query(HospitalMedicine).filter(
        HospitalMedicine.id == payload.catalog_medicine_id,
        HospitalMedicine.hospital_id == current_doctor.hospital_id,
        HospitalMedicine.is_active == True
    ).first()
    if not catalog_item:
        raise HTTPException(status_code=404, detail="Catalog medicine not found")

    order.catalog_medicine_id = catalog_item.id
    order.unit_price = catalog_item.price
    db.commit()
    return serialize_medicine_order(order, db)


@router.get("/medicines/search")
def search_medicines_for_linking(
    q: str = "",
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_pharmacy(current_doctor)

    query = db.query(HospitalMedicine).filter(
        HospitalMedicine.hospital_id == current_doctor.hospital_id,
        HospitalMedicine.is_active == True
    )
    if q:
        like = f"%{q}%"
        query = query.filter(
            HospitalMedicine.generic_name.ilike(like)
            | HospitalMedicine.brand_names.ilike(like)
            | HospitalMedicine.brand_name.ilike(like)
        )

    items = query.order_by(HospitalMedicine.generic_name).limit(20).all()
    return [
        {"id": m.id, "generic_name": m.generic_name, "brand_names": m.brand_name or m.brand_names or "", "price": round(m.price, 2) if m.price is not None else None, "strength": m.strength or ""}
        for m in items
    ]


@router.post("/prescription/{token_number}/collect-payment")
def collect_medicine_payment(
    token_number: str,
    body: PaymentMethodIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    consultation = _consultation_for_token(db, token_number, current_doctor)

    orders = db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id == consultation.id,
        MedicineOrder.hospital_id == current_doctor.hospital_id,
        MedicineOrder.included == True,
        MedicineOrder.status == "advised"
    ).all()

    if not orders:
        raise HTTPException(status_code=400, detail="No included medicines pending payment")

    missing_price = [o.medicine_name for o in orders if o.unit_price is None or o.quantity is None]
    if missing_price:
        raise HTTPException(
            status_code=400,
            detail=f"Set price and quantity first for: {', '.join(missing_price)}"
        )

    blocking = []
    for o in orders:
        if o.catalog_medicine_id:
            catalog_item = db.query(HospitalMedicine).filter(HospitalMedicine.id == o.catalog_medicine_id).first()
            if catalog_item:
                sellable = sellable_stock(db, catalog_item)
                if sellable is not None and sellable <= 0:
                    blocking.append(o.medicine_name)
    if blocking:
        raise HTTPException(
            status_code=400,
            detail=f"Out of stock (or only expired stock left) — substitute or mark advised-outside before collecting payment: {', '.join(blocking)}"
        )

    total = 0
    charged_count = 0
    skipped = []
    blocked = []
    short = []
    nppa_warnings = []
    now = now_ist_naive()
    for o in orders:
        # Schedule X repeat rule is checked HERE, before any money is taken (it used to fire
        # at dispense, after payment). Only the blocked line is held back - the rest of the
        # prescription is still billed. The rule itself is unchanged: a repeat still needs a
        # doctor's authorization before it can be paid for.
        block_reason = _schedule_x_repeat_block(db, o)
        if block_reason:
            blocked.append({"medicine_name": o.medicine_name, "reason": block_reason})
            continue

        available = None
        catalog_item = None
        pack = 1
        if o.catalog_medicine_id:
            catalog_item = db.query(HospitalMedicine).filter(HospitalMedicine.id == o.catalog_medicine_id).first()
            if catalog_item:
                available = sellable_stock(db, catalog_item)  # None = untracked
                if catalog_item.billing_mode == "per_pack" and (catalog_item.pack_size or 1) > 1:
                    pack = catalog_item.pack_size

        wanted = o.quantity
        if pack > 1:
            wanted = -(-wanted // pack) * pack  # whole packs only
        billable_qty = min(wanted, available) if available is not None else wanted
        if pack > 1:
            billable_qty = (billable_qty // pack) * pack  # can only sell whole packs out of what is left

        if billable_qty <= 0:
            skipped.append(o.medicine_name)
            continue

        o.quantity = wanted
        o.billed_quantity = billable_qty
        shortfall = max(0, wanted - billable_qty)
        o.shortfall_quantity = shortfall or None
        if shortfall:
            short.append({"medicine_name": o.medicine_name, "short_by": shortfall})
        # DPCO/NPPA ceiling is checked at SALE too (it used to be a one-off toast when the
        # catalog entry was saved). Warning, not a block: the ceiling is admin-entered
        # reference data with no live NPPA feed (same reasoning as medicines._ceiling_price_warning).
        if catalog_item and catalog_item.nppa_ceiling_price is not None and o.unit_price is not None \
                and o.unit_price > catalog_item.nppa_ceiling_price + 1e-9:
            nppa_warnings.append(f"{o.medicine_name}: Rs.{o.unit_price:.2f}/unit is above the NPPA ceiling of Rs.{catalog_item.nppa_ceiling_price:.2f}/unit")
        o.status = "paid"
        o.paid_at = now
        o.payment_method = body.payment_method
        o.queued_at = now
        total += line_total(o.unit_price, billable_qty)
        charged_count += 1

    if charged_count == 0 and blocked and not skipped:
        raise HTTPException(status_code=400, detail=blocked[0]["reason"] + (f" (+{len(blocked) - 1} more)" if len(blocked) > 1 else ""))

    refresh_consultation_dispensed(db, consultation)
    db.commit()

    log_action(
        db, current_doctor,
        action="medicine_fees_collected",
        target_type="consultation",
        target_id=consultation.id,
        target_label=f"Rs.{total:.2f} for {charged_count} medicines" + (f" ({len(skipped)} skipped — out of stock)" if skipped else ""),
        details=("; ".join(nppa_warnings) if nppa_warnings else None),
        hospital_id=current_doctor.hospital_id
    )
    return {"charged": round(total, 2), "count": charged_count, "skipped": skipped,
            "blocked": blocked, "short": short, "nppa_warnings": nppa_warnings}

@router.get("/pending-tasks")
def search_pending_pharmacy_tasks(
    q: str = "",
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Paid-but-not-dispensed medicines that fell out of today's queue,
    grouped by patient. With no query, lists everything pending; with a
    query (2+ chars), filters to matching patients. Free, repeatable
    requeue, as long as still inside the order's window."""
    require_pharmacy(current_doctor)

    today = ist_today()

    orders_query = db.query(MedicineOrder).join(
        Patient, MedicineOrder.patient_id == Patient.id
    ).filter(
        MedicineOrder.hospital_id == current_doctor.hospital_id,
        MedicineOrder.status == "paid"
    )
    if q and len(q.strip()) >= 2:
        like = f"%{q.strip()}%"
        orders_query = orders_query.filter(
            (Patient.name.ilike(like)) | (Patient.patient_uid.ilike(like))
        )

    by_patient = {}
    for o in orders_query.all():
        if o.queued_at and o.queued_at.date() == today:
            continue
        if is_order_expired(db, o.patient_id, o.consultation_id, o.created_at):
            continue
        by_patient.setdefault(o.patient_id, []).append(o)

    if not by_patient:
        return []

    patients = db.query(Patient).filter(Patient.id.in_(by_patient.keys())).all()
    patient_map = {p.id: p for p in patients}

    result = []
    for patient_id, orders_list in by_patient.items():
        p = patient_map.get(patient_id)
        if not p:
            continue
        pending = []
        for o in orders_list:
            consultation = db.query(Consultation).filter(Consultation.id == o.consultation_id).first()
            ordering_doctor = db.query(Doctor).filter(Doctor.id == consultation.doctor_id).first() if consultation else None
            pending.append({
                "order_id": o.id,
                "medicine_name": o.medicine_name,
                "quantity": o.quantity,
                "doctor_name": f"{ordering_doctor.title} {ordering_doctor.name}" if ordering_doctor else "—",
                "paid_at": o.paid_at.isoformat() if o.paid_at else None,
                "token_number": consultation.token_number if consultation else None
            })
        result.append({
            "patient_id": p.id,
            "patient_name": p.name,
            "patient_uid": p.patient_uid,
            "pending": pending
        })
    return result


@router.post("/pending-tasks/{patient_id}/requeue-all")
def requeue_all_for_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Requeue every currently-pending (paid, not-yet-dispensed, not expired)
    medicine order for one patient in a single action, rather than one
    order at a time."""
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    today = ist_today()
    orders = db.query(MedicineOrder).filter(
        MedicineOrder.patient_id == patient_id,
        MedicineOrder.hospital_id == current_doctor.hospital_id,
        MedicineOrder.status == "paid"
    ).all()

    requeued_ids = []
    for o in orders:
        if o.queued_at and o.queued_at.date() == today:
            continue
        if is_order_expired(db, o.patient_id, o.consultation_id, o.created_at):
            continue
        o.queued_at = now_ist_naive()
        requeued_ids.append(o.id)

    if not requeued_ids:
        raise HTTPException(status_code=400, detail="Nothing to requeue for this patient")

    db.commit()

    log_action(
        db, current_doctor,
        action="medicine_order_requeued",
        target_type="patient",
        target_id=patient.id,
        target_label=f"{patient.name} — {len(requeued_ids)} medicine(s)",
        hospital_id=current_doctor.hospital_id
    )
    return {"patient_id": patient.id, "count": len(requeued_ids), "order_ids": requeued_ids}


class AddMedicineIn(BaseModel):
    catalog_medicine_id: int
    quantity: int = 1
    substitute_for_id: Optional[int] = None


@router.post("/prescription/{token_number}/add-medicine")
def add_medicine_order(
    token_number: str,
    payload: AddMedicineIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    consultation = _consultation_for_token(db, token_number, current_doctor)

    catalog_item = db.query(HospitalMedicine).filter(
        HospitalMedicine.id == payload.catalog_medicine_id,
        HospitalMedicine.hospital_id == current_doctor.hospital_id,
        HospitalMedicine.is_active == True
    ).first()
    if not catalog_item:
        raise HTTPException(status_code=404, detail="Catalog medicine not found")

    if payload.quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be greater than 0")

    dosage_form_warning = None
    if payload.substitute_for_id:
        original = db.query(MedicineOrder).filter(
            MedicineOrder.id == payload.substitute_for_id,
            MedicineOrder.consultation_id == consultation.id
        ).first()
        if not original:
            raise HTTPException(status_code=404, detail="Original medicine order not found")
        if original.status != "advised":
            raise HTTPException(status_code=400, detail="Cannot substitute — original medicine already resolved")

        # Substitution is brand-only, never a different active ingredient
        # without the doctor's explicit sign-off — verified against the
        # catalog, not free-text names, so both sides must be linked.
        if not original.catalog_medicine_id:
            raise HTTPException(
                status_code=400,
                detail="Link the original order to a catalog medicine first (via link-catalog) so its salt/strength can be verified before substituting."
            )
        original_catalog = db.query(HospitalMedicine).filter(HospitalMedicine.id == original.catalog_medicine_id).first()
        if not original_catalog:
            raise HTTPException(status_code=400, detail="Original catalog medicine not found — cannot verify substitution safety")

        # A substitute is only allowed when the original is truly out of stock. Expired-only
        # stock counts as out of stock. If in-date stock covers it, send it as prescribed.
        _orig_sellable = sellable_stock(db, original_catalog)
        _orig_pack = original_catalog.pack_size if (original_catalog.billing_mode == "per_pack" and (original_catalog.pack_size or 1) > 1) else 1
        _orig_wanted = original.quantity or 1
        if _orig_pack > 1:
            _orig_wanted = -(-_orig_wanted // _orig_pack) * _orig_pack
        if _orig_sellable is None or _orig_sellable >= _orig_wanted:
            raise HTTPException(
                status_code=400,
                detail=f"Substitution not allowed: {original_catalog.generic_name} has in-date stock. A substitute is only allowed when the medicine is out of stock (or only expired stock is left)."
            )

        original_generic = _generic_identity(db, original.catalog_medicine_id)
        replacement_generic = _generic_identity(db, catalog_item.id)
        if not original_generic or (original_generic or "").strip().lower() != (replacement_generic or "").strip().lower():
            raise HTTPException(
                status_code=400,
                detail=f"Substitution blocked — {catalog_item.generic_name} is a different active ingredient than {original_catalog.generic_name}. Brand-only substitution is allowed; a different salt needs the doctor's explicit sign-off."
            )
        if (original_catalog.strength or "").strip().lower() != (catalog_item.strength or "").strip().lower():
            raise HTTPException(
                status_code=400,
                detail=f"Substitution blocked — strength mismatch ({original_catalog.strength or 'unspecified'} vs {catalog_item.strength or 'unspecified'})."
            )
        if (original_catalog.dosage_forms or "").strip().lower() != (catalog_item.dosage_forms or "").strip().lower():
            dosage_form_warning = f"Dosage form differs from the original ({original_catalog.dosage_forms or 'unspecified'} vs {catalog_item.dosage_forms or 'unspecified'}) — double-check this is appropriate."

        original.included = False

    new_order = MedicineOrder(
        consultation_id=consultation.id,
        patient_id=consultation.patient_id,
        hospital_id=current_doctor.hospital_id,
        catalog_medicine_id=catalog_item.id,
        medicine_name=catalog_item.generic_name,
        brand_name=catalog_item.brand_name,
        unit_price=catalog_item.price,
        quantity=payload.quantity,
        included=True,
        status="advised",
        substitute_for_id=payload.substitute_for_id
    )
    db.add(new_order)
    db.flush()
    refresh_consultation_dispensed(db, consultation)
    db.commit()
    db.refresh(new_order)

    log_action(
        db, current_doctor,
        action="medicine_order_added",
        target_type="consultation",
        target_id=consultation.id,
        target_label=f"Added {new_order.medicine_name}" + (" (substitute)" if payload.substitute_for_id else ""),
        hospital_id=current_doctor.hospital_id
    )

    result = serialize_medicine_order(new_order, db)
    if dosage_form_warning:
        result["warning"] = dosage_form_warning
    return result


@router.post("/prescription/{token_number}/dispense")
def dispense_prescription(
    token_number: str,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """The REAL in-hospital dispense action — deducts actual stock via FEFO
    batches. Do not confuse with /consultations/verify/{token}/dispense,
    which is the public third-party-pharmacy endpoint and must never touch
    stock."""
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    consultation = _consultation_for_token(db, token_number, current_doctor)
    if consultation.is_dispensed:
        raise HTTPException(status_code=400, detail="Already marked as dispensed")

    from app.utils.inventory import deduct_stock_fefo

    # Nothing is handed over until EVERY medicine on the prescription is resolved: paid,
    # substituted, or marked advised-outside. Out-of-stock items must be dealt with first.
    _unresolved = db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id == consultation.id,
        MedicineOrder.hospital_id == current_doctor.hospital_id,
        MedicineOrder.included == True,  # noqa: E712
        MedicineOrder.status == "advised",
    ).all()
    if _unresolved:
        raise HTTPException(
            status_code=400,
            detail="Resolve every medicine before dispensing. Still open: " + ", ".join(o.medicine_name for o in _unresolved)
            + ". Collect payment, substitute it (only if out of stock), or mark it advised outside."
        )

    paid_orders = db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id == consultation.id,
        MedicineOrder.status == "paid"
    ).all()
    if not paid_orders:
        raise HTTPException(status_code=400, detail="Nothing paid is waiting to be dispensed. Collect payment first.")

    for o in paid_orders:
        block_reason = _schedule_x_repeat_block(db, o)
        if block_reason:
            raise HTTPException(status_code=400, detail=block_reason)

    # Never hand out expired stock: if a paid line can only be covered by expired
    # batches (stock expired between payment and dispense, or was expired all along
    # and slipped through), stop before anything is deducted.
    expired_only = []
    for o in paid_orders:
        if o.catalog_medicine_id and o.billed_quantity:
            item = db.query(HospitalMedicine).filter(HospitalMedicine.id == o.catalog_medicine_id).first()
            sellable = sellable_stock(db, item) if item else None
            if sellable is not None and sellable < o.billed_quantity:
                expired_only.append(o.medicine_name)
    if expired_only:
        raise HTTPException(
            status_code=400,
            detail=f"Not enough in-date stock to dispense: {', '.join(expired_only)}. Only expired stock is left - add fresh stock, or refund/substitute the item."
        )

    for o in paid_orders:
        if o.catalog_medicine_id and o.billed_quantity:
            deduct_stock_fefo(db, o.catalog_medicine_id, o.billed_quantity)
        o.status = "dispensed"
        o.dispensed_at = now_ist_naive()
        o.dispensed_by = current_doctor.id

        medicine = db.query(HospitalMedicine).filter(HospitalMedicine.id == o.catalog_medicine_id).first() if o.catalog_medicine_id else None
        if medicine and medicine.schedule == "x":
            log_action(
                db, current_doctor,
                action="schedule_x_dispensed",
                target_type="medicine_order",
                target_id=o.id,
                target_label=o.medicine_name,
                details=json.dumps({
                    "patient_id": o.patient_id,
                    "quantity": o.billed_quantity,
                    "repeat": o.repeat_authorized,
                    "repeat_authorized_by": o.repeat_authorized_by,
                }),
                hospital_id=current_doctor.hospital_id
            )

    db.flush()
    refresh_consultation_dispensed(db, consultation)
    db.commit()

    from app.utils.notify import sync_stock_notifications
    sync_stock_notifications(db, current_doctor.hospital_id)

    log_action(
        db, current_doctor,
        action="prescription_dispensed",
        target_type="consultation",
        target_id=consultation.id,
        target_label=f"{token_number} (in-hospital — stock deducted)",
        hospital_id=current_doctor.hospital_id
    )
    return {"message": "Dispensed and stock deducted", "dispensed_at": consultation.dispensed_at.isoformat()}


@router.patch("/medicine-orders/{order_id}/mark-unavailable")
def mark_medicine_order_unavailable(
    order_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    order = db.query(MedicineOrder).filter(
        MedicineOrder.id == order_id,
        MedicineOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medicine order not found")
    if order.status != "advised":
        raise HTTPException(status_code=400, detail="Cannot change after payment")

    order.status = "unavailable"
    order.included = False
    db.commit()

    log_action(
        db, current_doctor,
        action="medicine_order_unavailable",
        target_type="medicine_order",
        target_id=order.id,
        target_label=f"{order.medicine_name} — advised outside",
        hospital_id=current_doctor.hospital_id
    )
    return serialize_medicine_order(order, db)

class ReturnMedicineOrderIn(BaseModel):
    quantity: int
    disposition: str   # "returned_to_supplier" | "sent_to_disposal" (ignored for a never-collected refund)
    channel: str       # "cash" | "card" | "upi" | "online" — how the refund is issued
    note: str          # the reason - required


@router.post("/medicine-orders/{order_id}/return")
def return_medicine_order(
    order_id: int,
    body: ReturnMedicineOrderIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """OPD return / refund — the patient paid the hospital pharmacy directly, so this
    issues a real Refund (unlike the IPD path, which just credits the running admission
    bill). Two cases:
      * DISPENSED order: goes back to the supplier or to disposal. Dispensed medicines are
        NEVER restocked (it can't be proven they were stored properly) - this matches the
        MedicineOrderReturn rule.
      * PAID but never dispensed (patient never collected, or the visit expired): full
        refund, order cancelled. No stock was ever deducted, so none moves back. This works
        even after the 7-day window - the window only stops re-queueing, not refunds.
    A reason is always required."""
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    order = db.query(MedicineOrder).filter(
        MedicineOrder.id == order_id,
        MedicineOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medicine order not found")
    if order.status not in ("dispensed", "paid"):
        raise HTTPException(status_code=400, detail="Only a paid or dispensed medicine can be refunded")
    if body.quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be greater than zero")
    if body.channel not in VALID_CHANNELS:
        raise HTTPException(status_code=400, detail="Invalid channel")
    reason_text = (body.note or "").strip()
    if len(reason_text) < 3:
        raise HTTPException(status_code=400, detail="Please enter a reason for the return")

    billed_qty = order.billed_quantity or order.quantity or 0
    never_dispensed = order.status == "paid"

    if never_dispensed:
        if body.quantity != billed_qty:
            raise HTTPException(status_code=400, detail=f"A medicine that was never collected is refunded in full ({billed_qty} unit(s))")
        disposition = "never_dispensed"
    else:
        if body.disposition == "restocked_to_shelf":
            raise HTTPException(status_code=400, detail="Dispensed medicines are not restocked. Choose 'returned to supplier' or 'sent to disposal'.")
        if body.disposition not in ("returned_to_supplier", "sent_to_disposal"):
            raise HTTPException(status_code=400, detail="disposition must be 'returned_to_supplier' or 'sent_to_disposal'")
        disposition = body.disposition
        already_returned = sum(r.quantity for r in db.query(MedicineOrderReturn).filter(MedicineOrderReturn.order_id == order.id).all())
        available_to_return = billed_qty - already_returned
        if body.quantity > available_to_return:
            raise HTTPException(status_code=400, detail=f"Only {available_to_return} unit(s) from this order are eligible for return")

    refund_amount = line_total(order.unit_price, body.quantity)

    refund = Refund(
        patient_id=order.patient_id,
        hospital_id=order.hospital_id,
        source_type="pharmacy",
        source_id=order.id,
        amount=refund_amount,
        channel=body.channel,
        status="pending",
        reason=f"Pharmacy {'refund (not collected)' if never_dispensed else 'return'} — {order.medicine_name} x{body.quantity}",
        processed_by=current_doctor.id,
    )
    db.add(refund)
    db.flush()

    db.add(MedicineOrderReturn(
        order_id=order.id, quantity=body.quantity, disposition=disposition,
        note=reason_text, refund_id=refund.id, returned_by=current_doctor.id, returned_at=now_ist_naive(),
    ))
    if never_dispensed:
        order.status = "cancelled"
        _c = db.query(Consultation).filter(Consultation.id == order.consultation_id).first()
        if _c:
            db.flush()
            refresh_consultation_dispensed(db, _c)
    db.commit()

    log_action(
        db, current_doctor,
        action="medicine_order_returned",
        target_type="medicine_order",
        target_id=order.id,
        target_label=f"{order.medicine_name} x{body.quantity} ({disposition})",
        details=f"reason: {reason_text}",
        hospital_id=current_doctor.hospital_id
    )
    return {"message": "Return recorded", "refunded_amount": refund_amount, "refund_status": refund.status}


@router.post("/medicine-orders/{order_id}/bill-shortfall")
def bill_order_shortfall(
    order_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """When stock ran short at payment, only part of a line was billed and the rest was
    recorded as shortfall_quantity. Once fresh stock arrives, this turns the leftover into a
    NEW advised line on the same prescription (same price), which is then paid and dispensed
    like any other line. The original line's shortfall is cleared so it can't be billed twice."""
    require_pharmacy(current_doctor)
    require_present(db, current_doctor)

    order = db.query(MedicineOrder).filter(
        MedicineOrder.id == order_id,
        MedicineOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medicine order not found")
    if not order.shortfall_quantity or order.shortfall_quantity <= 0:
        raise HTTPException(status_code=400, detail="This line has no shortfall to bill")
    if order.status not in ("paid", "dispensed"):
        raise HTTPException(status_code=400, detail="Only a paid or dispensed line can have a shortfall")

    new_order = MedicineOrder(
        consultation_id=order.consultation_id,
        patient_id=order.patient_id,
        hospital_id=order.hospital_id,
        catalog_medicine_id=order.catalog_medicine_id,
        medicine_name=order.medicine_name,
        brand_name=order.brand_name,
        dosage=order.dosage,
        frequency=order.frequency,
        duration=order.duration,
        unit_price=order.unit_price,
        quantity=order.shortfall_quantity,
        included=True,
        status="advised",
    )
    db.add(new_order)
    owed = order.shortfall_quantity
    order.shortfall_quantity = None
    db.flush()
    _c = db.query(Consultation).filter(Consultation.id == order.consultation_id).first()
    if _c:
        refresh_consultation_dispensed(db, _c)
    db.commit()
    db.refresh(new_order)

    log_action(
        db, current_doctor,
        action="medicine_shortfall_billed",
        target_type="medicine_order",
        target_id=order.id,
        target_label=f"{order.medicine_name} x{owed} (new line #{new_order.id})",
        hospital_id=current_doctor.hospital_id
    )
    return serialize_medicine_order(new_order, db)


@router.patch("/medicine-orders/{order_id}/authorize-repeat")
def authorize_schedule_x_repeat(
    order_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Doctor sign-off required before a Schedule X repeat can be dispensed —
    locked to the original prescriber (via the order's consultation), since
    an unlocked narcotic-repeat authorization defeats the point of requiring
    sign-off at all. admin can still override for genuine
    unavailability (doctor transferred/off duty/resigned), but that path
    logs under a distinct action so it's never silently indistinguishable
    from the normal same-prescriber case in the audit trail."""
    order = db.query(MedicineOrder).filter(
        MedicineOrder.id == order_id,
        MedicineOrder.hospital_id == current_doctor.hospital_id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Medicine order not found")

    medicine = db.query(HospitalMedicine).filter(HospitalMedicine.id == order.catalog_medicine_id).first() if order.catalog_medicine_id else None
    if not medicine or medicine.schedule != "x":
        raise HTTPException(status_code=400, detail="This order isn't a Schedule X item")

    consultation = db.query(Consultation).filter(Consultation.id == order.consultation_id).first()
    prescriber_id = consultation.doctor_id if consultation else None

    is_admin_override = False
    if current_doctor.id == prescriber_id:
        pass  # normal case — original prescriber authorizing their own order
    elif current_doctor.role.value in ["admin"]:
        is_admin_override = True
    else:
        prescriber = db.query(Doctor).filter(Doctor.id == prescriber_id).first() if prescriber_id else None
        prescriber_label = f"{prescriber.title} {prescriber.name}" if prescriber else "the original prescriber"
        raise HTTPException(status_code=403, detail=f"Only {prescriber_label}, who originally prescribed this, can authorize a repeat.")

    order.repeat_authorized = True
    order.repeat_authorized_by = current_doctor.id
    order.repeat_authorized_at = now_ist_naive()
    db.commit()

    log_action(
        db, current_doctor,
        action="schedule_x_repeat_authorized_by_admin_override" if is_admin_override else "schedule_x_repeat_authorized",
        target_type="medicine_order",
        target_id=order.id,
        target_label=order.medicine_name,
        details=json.dumps({"patient_id": order.patient_id, "original_prescriber_id": prescriber_id}),
        hospital_id=current_doctor.hospital_id
    )
    return {"message": "Repeat dispense authorized", "authorized_at": order.repeat_authorized_at.isoformat()}


def _ipd_register_entries(db: Session, hospital_id: int, schedule: str, start_date, end_date):
    """IPD dispenses for the H1/X registers, same fields as the OPD rows."""
    from app.models.admission import Admission, AdmissionMedicationOrder
    q = db.query(AdmissionMedicationOrder, Admission, HospitalMedicine).join(
        Admission, AdmissionMedicationOrder.admission_id == Admission.id
    ).join(
        HospitalMedicine, AdmissionMedicationOrder.medicine_id == HospitalMedicine.id
    ).filter(
        Admission.hospital_id == hospital_id,
        HospitalMedicine.schedule == schedule,
        AdmissionMedicationOrder.sourced_outside == False,  # noqa: E712
        AdmissionMedicationOrder.dispensed_at.isnot(None),
    )
    if start_date:
        q = q.filter(AdmissionMedicationOrder.dispensed_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        q = q.filter(AdmissionMedicationOrder.dispensed_at < datetime.combine(end_date, datetime.max.time()))

    entries = []
    for o, a, med in q.order_by(AdmissionMedicationOrder.dispensed_at.desc()).all():
        patient = db.query(Patient).filter(Patient.id == a.patient_id).first()
        prescriber = db.query(Doctor).filter(Doctor.id == o.prescribed_by).first() if o.prescribed_by else None
        pharmacist = db.query(Doctor).filter(Doctor.id == o.dispensed_by).first() if o.dispensed_by else None
        entry = {
            "id": o.id,
            "date": o.dispensed_at.isoformat() if o.dispensed_at else None,
            "patient_name": patient.name if patient else None,
            "prescribing_doctor": f"{prescriber.title} {prescriber.name}" if prescriber else None,
            "medicine_name": o.medicine_name,
            "brand_name": None,
            "quantity": (o.quantity or 0) * (med.pack_size or 1),
            "dispensing_pharmacist": f"{pharmacist.title} {pharmacist.name}" if pharmacist else "Unrecorded (dispensed before this register was added)",
        }
        if schedule == "x":
            authorizer = db.query(Doctor).filter(Doctor.id == o.repeat_authorized_by).first() if o.repeat_authorized_by else None
            entry["is_repeat"] = o.repeat_auth_status == "authorized"
            entry["repeat_authorized_by"] = f"{authorizer.title} {authorizer.name}" if authorizer else None
            entry["repeat_authorized_at"] = o.repeat_authorized_at.isoformat() if o.repeat_authorized_at else None
        entries.append(entry)
    return entries


@router.get("/schedule-x-register")
def schedule_x_register(
    start_date: date = None,
    end_date: date = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Schedule X (narcotics/high-abuse-potential) dispensing register — the
    tightest audit trail of the three tiers: who authorized it, who
    dispensed it, when. Same MedicineOrder-backed approach as the H1
    register; nothing here gets bulk-deleted, comfortably past the
    legally-required 2-year retention."""
    require_pharmacy(current_doctor)

    q = db.query(MedicineOrder).join(
        HospitalMedicine, MedicineOrder.catalog_medicine_id == HospitalMedicine.id
    ).filter(
        MedicineOrder.hospital_id == current_doctor.hospital_id,
        HospitalMedicine.schedule == "x",
        MedicineOrder.status == "dispensed",
        MedicineOrder.included == True,  # noqa: E712
        MedicineOrder.dispensed_at.isnot(None),
    )
    if start_date:
        q = q.filter(MedicineOrder.dispensed_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        q = q.filter(MedicineOrder.dispensed_at < datetime.combine(end_date, datetime.max.time()))

    orders = q.order_by(MedicineOrder.dispensed_at.desc()).all()

    result = []
    for o in orders:
        consultation = db.query(Consultation).filter(Consultation.id == o.consultation_id).first()
        patient = db.query(Patient).filter(Patient.id == o.patient_id).first()
        prescriber = db.query(Doctor).filter(Doctor.id == consultation.doctor_id).first() if consultation else None
        pharmacist = db.query(Doctor).filter(Doctor.id == o.dispensed_by).first() if o.dispensed_by else None
        authorizer = db.query(Doctor).filter(Doctor.id == o.repeat_authorized_by).first() if o.repeat_authorized_by else None
        result.append({
            "id": o.id,
            "date": o.dispensed_at.isoformat() if o.dispensed_at else None,
            "patient_name": patient.name if patient else None,
            "prescribing_doctor": f"{prescriber.title} {prescriber.name}" if prescriber else None,
            "medicine_name": o.medicine_name,
            "brand_name": o.brand_name,
            "quantity": o.billed_quantity or o.quantity,
            "dispensing_pharmacist": f"{pharmacist.title} {pharmacist.name}" if pharmacist else "Unrecorded (dispensed before this register was added)",
            "is_repeat": o.repeat_authorized,
            "repeat_authorized_by": f"{authorizer.title} {authorizer.name}" if authorizer else None,
            "repeat_authorized_at": o.repeat_authorized_at.isoformat() if o.repeat_authorized_at else None,
        })
    result += _ipd_register_entries(db, current_doctor.hospital_id, "x", start_date, end_date)
    result.sort(key=lambda e: e["date"] or "", reverse=True)
    return {"count": len(result), "entries": result}


@router.get("/medicine-orders/schedule-x-status/{consultation_id}")
def schedule_x_status_for_consultation(
    consultation_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("doctor", "nurse", "assistant", "admin"))
):
    """Doctor-facing visibility into this consultation's Schedule X orders —
    lets a doctor see and authorize a repeat from their own patient-history
    screen, not just from the pharmacy page. Deliberately scoped to Schedule
    X status only (not full pharmacy/dispense data), since doctors otherwise
    have no access to MedicineOrder records at all — this isn't a general
    pharmacy read grant, just enough for this one action."""
    consultation = db.query(Consultation).filter(Consultation.id == consultation_id).first()
    if not consultation:
        raise HTTPException(status_code=404, detail="Consultation not found")
    patient = db.query(Patient).filter(
        Patient.id == consultation.patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Consultation not found")

    orders = db.query(MedicineOrder).join(
        HospitalMedicine, MedicineOrder.catalog_medicine_id == HospitalMedicine.id
    ).filter(
        MedicineOrder.consultation_id == consultation_id,
        HospitalMedicine.schedule == "x",
        MedicineOrder.included == True,  # noqa: E712
    ).all()

    result = []
    for o in orders:
        result.append({
            "id": o.id,
            "medicine_name": o.medicine_name,
            "status": o.status,
            "repeat_authorized": o.repeat_authorized,
        })
    return {"orders": result}


@router.get("/schedule-h1-register")
def schedule_h1_register(
    start_date: date = None,
    end_date: date = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Schedule H1 dispensing register — the digital equivalent of the
    physical register pharmacies are legally required to keep for H1 drugs
    (antibiotics, anti-TB, certain psychotropics). Built on real MedicineOrder
    dispense records rather than a separate table, since every field the
    register needs — patient, prescribing doctor, medicine, quantity,
    dispensing pharmacist, date — already lives there once dispensed.
    Nothing in this codebase bulk-deletes MedicineOrder rows, so this stays
    queryable indefinitely, well past the legally-required 3 years."""
    require_pharmacy(current_doctor)

    q = db.query(MedicineOrder).join(
        HospitalMedicine, MedicineOrder.catalog_medicine_id == HospitalMedicine.id
    ).filter(
        MedicineOrder.hospital_id == current_doctor.hospital_id,
        HospitalMedicine.schedule == "h1",
        MedicineOrder.status == "dispensed",
        MedicineOrder.included == True,  # noqa: E712 — never surface a substituted-out original alongside its replacement
        MedicineOrder.dispensed_at.isnot(None),
    )
    if start_date:
        q = q.filter(MedicineOrder.dispensed_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        q = q.filter(MedicineOrder.dispensed_at < datetime.combine(end_date, datetime.max.time()))

    orders = q.order_by(MedicineOrder.dispensed_at.desc()).all()

    result = []
    for o in orders:
        consultation = db.query(Consultation).filter(Consultation.id == o.consultation_id).first()
        patient = db.query(Patient).filter(Patient.id == o.patient_id).first()
        prescriber = db.query(Doctor).filter(Doctor.id == consultation.doctor_id).first() if consultation else None
        pharmacist = db.query(Doctor).filter(Doctor.id == o.dispensed_by).first() if o.dispensed_by else None
        result.append({
            "id": o.id,
            "date": o.dispensed_at.isoformat() if o.dispensed_at else None,
            "patient_name": patient.name if patient else None,
            "prescribing_doctor": f"{prescriber.title} {prescriber.name}" if prescriber else None,
            "medicine_name": o.medicine_name,
            "brand_name": o.brand_name,
            "quantity": o.billed_quantity or o.quantity,
            "dispensing_pharmacist": f"{pharmacist.title} {pharmacist.name}" if pharmacist else "Unrecorded (dispensed before this register was added)",
        })
    result += _ipd_register_entries(db, current_doctor.hospital_id, "h1", start_date, end_date)
    result.sort(key=lambda e: e["date"] or "", reverse=True)
    return {"count": len(result), "entries": result}