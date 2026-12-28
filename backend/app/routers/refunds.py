from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.models.refund import Refund
from app.models.invoice import Invoice
from app.models.hospital import Hospital
from app.models.credit_debit_note import CreditDebitNote
from app.models.checkin import Checkin
from app.models.opd_charge import OpdCharge
from app.schemas.billing import RefundIn
from app.utils.auth import get_current_doctor
from app.utils.plan_gate import hospital_has_feature
from app.utils.receipts import next_note_number
from app.utils.audit import log_action, stage_action
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/refunds", tags=["refunds"])

VALID_SOURCE_TYPES = {"appointment", "pharmacy", "ipd_deposit", "opd_charge", "test", "other"}
VALID_CHANNELS = {"cash", "card", "upi", "online"}
# Money only physically leaves by one of these; "online" stays only because older records and pharmacy still use the label.
SETTLE_CHANNELS = {"cash", "card", "upi", "bank_transfer", "online"}
SOURCE_LABELS = {
    "appointment": "Appointment fee",
    "test": "Test fee",
    "pharmacy": "Pharmacy",
    "ipd_deposit": "IPD deposit balance",
    "opd_charge": "OPD charge",
    "other": "Other",
}

from datetime import timedelta
from typing import Optional
from pydantic import BaseModel
from sqlalchemy import func
from app.routers.attendance import require_present
from app.utils.refund_notify import notify_admin_refund


def _require_refund_staff(current_doctor: Doctor):
    if current_doctor.role.value != "receptionist":
        raise HTTPException(status_code=403, detail="Only reception can pay out refunds")


DUPLICATE_REFUND_WINDOW_MINUTES = 2
CAPPED_SOURCE_TYPES = {"opd_charge", "test", "pharmacy", "ipd_deposit"}


def _unlinked_refund_ceiling() -> float:
    """A refund with no visit and no source record cannot be checked against what was paid,
    so it is limited to this amount. Set UNLINKED_REFUND_MAX in the environment to change it."""
    import os
    try:
        return float(os.getenv("UNLINKED_REFUND_MAX", "5000"))
    except ValueError:
        return 5000.0


def _paid_for_source(db: Session, hospital_id: int, source_type: str, source_id: int):
    """Money actually collected for one source row in this hospital, or None if no such paid row."""
    if source_type == "opd_charge":
        row = db.query(OpdCharge).filter(
            OpdCharge.id == source_id, OpdCharge.hospital_id == hospital_id, OpdCharge.status == "paid"
        ).first()
        return float(row.amount or 0) * float(row.quantity or 1) if row else None
    if source_type == "test":
        from app.models.test_order import TestOrder
        row = db.query(TestOrder).filter(
            TestOrder.id == source_id, TestOrder.hospital_id == hospital_id, TestOrder.paid_at.isnot(None)
        ).first()
        return float(row.price or 0) if row else None
    if source_type == "pharmacy":
        from app.models.medicine_order import MedicineOrder
        from app.utils.inventory import line_total
        row = db.query(MedicineOrder).filter(
            MedicineOrder.id == source_id, MedicineOrder.hospital_id == hospital_id,
            MedicineOrder.status.in_(["paid", "dispensed"]),
        ).first()
        if not row:
            return None
        billed = row.billed_quantity if row.billed_quantity is not None else row.quantity
        return float(line_total(row.unit_price or 0, billed or 1))
    if source_type == "ipd_deposit":
        from app.models.admission import Admission
        from app.models.admission_deposit import AdmissionDeposit
        if not db.query(Admission.id).filter(Admission.id == source_id, Admission.hospital_id == hospital_id).first():
            return None
        total = db.query(func.coalesce(func.sum(AdmissionDeposit.amount), 0)).filter(
            AdmissionDeposit.admission_id == source_id
        ).scalar()
        return float(total or 0)
    return None


def _block_refund(db: Session, current_doctor: Doctor, patient, body: RefundIn, status_code: int, detail: str, action: str):
    """Record who tried a refund that was refused (and why), then refuse it."""
    db.rollback()  # nothing was added yet; this also releases the patient row lock
    log_action(
        db, current_doctor,
        action=action, target_type="patient", target_id=body.patient_id,
        target_label=(patient.name or "")[:120] if patient else None,
        details=f"BLOCKED {body.source_type} #{body.source_id} visit #{body.checkin_id}, Rs.{body.amount:.2f} by {body.channel}. {detail}"[:1500],
        hospital_id=current_doctor.hospital_id,
    )
    raise HTTPException(status_code=status_code, detail=detail)


@router.post("")
def create_refund(body: RefundIn, db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    _require_refund_staff(current_doctor)
    if body.source_type not in VALID_SOURCE_TYPES:
        raise HTTPException(status_code=400, detail="Invalid source_type")
    if body.source_type == "pharmacy" and not hospital_has_feature(db, current_doctor.hospital_id, "pharmacy"):
        raise HTTPException(status_code=403, detail="Pharmacy is not included in your plan")
    if body.source_type == "appointment":
        raise HTTPException(status_code=400, detail="An appointment refund is made with the Cancel or Reschedule button on that appointment, so the amount is checked against what the patient paid.")
    if body.channel not in SETTLE_CHANNELS:
        raise HTTPException(status_code=400, detail="Choose how the refund is paid: cash, card, UPI, bank transfer or online")
    if not (0 < body.amount < 1_000_000_000):
        raise HTTPException(status_code=400, detail="Amount must be greater than zero")
    body.amount = round(body.amount, 2)
    if body.amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be greater than zero")

    # Row lock on the patient: two refunds for the same patient at the same moment are checked one after the other.
    patient = db.query(Patient).filter(Patient.id == body.patient_id, Patient.hospital_id == current_doctor.hospital_id).with_for_update().first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    invoice = None
    if body.invoice_id:
        raise HTTPException(status_code=400, detail="Money that is already billed on an invoice cannot be refunded")

    if body.checkin_id and body.invoice_id:
        raise HTTPException(status_code=400, detail="Provide only one of checkin_id or invoice_id")

    checkin = None
    if body.checkin_id:
        checkin = db.query(Checkin).filter(
            Checkin.id == body.checkin_id,
            Checkin.hospital_id == current_doctor.hospital_id,
            Checkin.patient_id == body.patient_id
        ).first()
        if not checkin:
            raise HTTPException(status_code=404, detail="Visit not found for this patient")
        if checkin.is_finalized:
            raise HTTPException(status_code=400, detail="This visit's invoice is already finalized — link this refund to the invoice instead so it issues a credit note")

    # ---- cap + duplicate guard: total refunds can never exceed what was paid ----
    from app.routers.billing import gather_invoice_items
    hid = current_doctor.hospital_id
    if checkin:
        # gather_invoice_items already nets off earlier refunds on this visit (negative "Refund adjustment" lines).
        left = round(sum((i.get("line_total") or 0) for i in gather_invoice_items(db, checkin)), 2)
        if body.amount > left + 0.005:
            _block_refund(db, current_doctor, patient, body, 400,
                          f"Refund of Rs.{body.amount:.2f} is more than what is left to refund for this visit (Rs.{max(left, 0):.2f}).",
                          "refund_blocked_over_cap")
    linked_source = bool(body.source_id) and body.source_type in CAPPED_SOURCE_TYPES
    if linked_source:
        paid = _paid_for_source(db, hid, body.source_type, body.source_id)
        if paid is None:
            _block_refund(db, current_doctor, patient, body, 404,
                          "No paid record found for this source in your hospital.", "refund_blocked_no_source")
        already = db.query(func.coalesce(func.sum(Refund.amount), 0)).filter(
            Refund.hospital_id == hid, Refund.source_type == body.source_type,
            Refund.source_id == body.source_id, Refund.status.in_(["pending", "completed"]),
        ).scalar() or 0
        left = round(paid - float(already), 2)
        if body.amount > left + 0.005:
            _block_refund(db, current_doctor, patient, body, 400,
                          f"Refund of Rs.{body.amount:.2f} is more than what is left to refund on this record (paid Rs.{paid:.2f}, already refunded Rs.{float(already):.2f}).",
                          "refund_blocked_over_cap")
    if not checkin and not linked_source:
        ceiling = _unlinked_refund_ceiling()
        if body.amount > ceiling:
            _block_refund(db, current_doctor, patient, body, 400,
                          f"A refund not linked to a visit or a paid record is limited to Rs.{ceiling:.2f}. Link it to the visit.",
                          "refund_blocked_over_cap")
    recent = db.query(Refund.id).filter(
        Refund.hospital_id == hid, Refund.patient_id == body.patient_id,
        Refund.source_type == body.source_type, Refund.source_id == body.source_id,
        Refund.amount == body.amount, Refund.status.in_(["pending", "completed"]),
        Refund.processed_at >= now_ist_naive() - timedelta(minutes=DUPLICATE_REFUND_WINDOW_MINUTES),
    ).first()
    if recent:
        _block_refund(db, current_doctor, patient, body, 409,
                      f"An identical refund of Rs.{body.amount:.2f} was recorded in the last {DUPLICATE_REFUND_WINDOW_MINUTES} minutes (refund #{recent[0]}). Check the Refunds page before repeating it.",
                      "refund_blocked_duplicate")

    refund = Refund(
        patient_id=body.patient_id, hospital_id=current_doctor.hospital_id,
        source_type=body.source_type, source_id=body.source_id, amount=body.amount,
        channel=body.channel, status="completed",
        reason=body.reason, processed_by=current_doctor.id,
        settled_at=now_ist_naive(), settled_by=current_doctor.id,
    )
    db.add(refund)
    db.flush()
    notify_admin_refund(db, refund, current_doctor, patient.name)
    stage_action(
        db, current_doctor,
        action="refund_created", target_type="refund", target_id=refund.id, target_label=(patient.name or "")[:120],
        details=f"{refund.source_type} #{refund.source_id}, Rs.{refund.amount:.2f} by {refund.channel}, paid out now. Reason: {refund.reason or 'not given'}"[:1500],
    )
    # Item 4 fix: a refund against a visit that hasn't been billed yet has
    # nothing to correct — instead of just logging cash out the door, add a
    # negative OPD charge (same mechanism waivers already use) so the item
    # nets out automatically the next time this checkin's invoice is
    # finalized. It is saved in the SAME transaction as the refund, so the
    # patient row lock holds until the adjustment is visible to the next refund.
    if checkin:
        db.add(OpdCharge(
            checkin_id=checkin.id, patient_id=checkin.patient_id, hospital_id=checkin.hospital_id,
            description=f"Refund adjustment — {body.reason or 'refund issued'}", amount=-abs(body.amount), quantity=1,
            added_by=current_doctor.id, status="paid", paid_at=now_ist_naive(),
        ))
    db.commit()
    db.refresh(refund)

    # A refund against a real invoice is a GST-relevant correction — it
    # can't just be a cash-transaction log entry, it needs its own
    # supplementary document referencing the original invoice.
    credit_note_number = None
    if invoice:
        hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
        note = CreditDebitNote(
            hospital_id=current_doctor.hospital_id,
            invoice_id=invoice.id,
            patient_id=invoice.patient_id,
            note_type="credit",
            note_number=next_note_number(db, hospital, "credit"),
            invoice_number=invoice.receipt_number,
            invoice_date=invoice.generated_at,
            amount=body.amount,
            reason=body.reason or "Refund issued",
            refund_id=refund.id,
            created_by=current_doctor.id,
        )
        db.add(note)
        db.commit()
        from app.services.note_freeze import freeze_note_now
        freeze_note_now(db, note)  # frozen text from the moment it is issued
        credit_note_number = note.note_number

    return {"message": "Refund recorded", "id": refund.id, "status": refund.status, "credit_note_number": credit_note_number}


class SettleRefundIn(BaseModel):
    channel: str


from app.utils.text_safety import SafeTextModel


class DismissRefundIn(SafeTextModel):
    reason: str


def _already_billed(db: Session, r: Refund) -> bool:
    """A consultation fee that's already on an issued invoice is billed money — it can't be refunded."""
    if r.source_type == "appointment" and r.source_id:
        chk = db.query(Checkin).filter(Checkin.portal_appointment_id == r.source_id).first()
        return bool(chk and chk.invoice_id)
    return False


def _suggested_channel(db: Session, r: Refund) -> str:
    from app.models.portal import Appointment
    from app.models.test_order import TestOrder
    from app.models.medicine_order import MedicineOrder
    model = {"appointment": Appointment, "test": TestOrder, "pharmacy": MedicineOrder, "opd_charge": OpdCharge}.get(r.source_type)
    if model is not None and r.source_id:
        row = db.query(model.payment_method).filter(model.id == r.source_id).first()
        if row and row[0] in SETTLE_CHANNELS:
            return row[0]
    return r.channel if r.channel in SETTLE_CHANNELS else "cash"


def _refund_patient_name(db: Session, r: Refund, patient=None):
    """Name shown for a refund: the patient record, else the portal profile on the appointment, else the name typed at
    booking (a patient who has no record yet)."""
    if patient is not None and patient.name:
        return patient.name
    if r.source_type == "appointment" and r.source_id:
        from app.models.portal import Appointment
        appt = db.query(Appointment).filter(Appointment.id == r.source_id).first()
        if appt:
            linked = appt.profile_link.patient if appt.profile_link_id and appt.profile_link else None
            if linked is not None and linked.name:
                return linked.name
            if appt.new_patient_name:
                return appt.new_patient_name
    return None


def _serialize_refund(db: Session, r: Refund, patients: dict, staff: dict) -> dict:
    p = patients.get(r.patient_id)
    name = _refund_patient_name(db, r, p)
    admission_token = None
    if r.source_type == "ipd_deposit" and r.source_id:
        from app.models.admission import Admission
        row = db.query(Admission.public_token).filter(Admission.id == r.source_id).first()
        admission_token = row[0] if row else None
    by_id = r.settled_by or r.processed_by
    return {
        "id": r.id,
        "patient_name": name or "Portal patient",
        "patient_uid": p.patient_uid if p else None,
        "source_type": r.source_type,
        "source_label": SOURCE_LABELS.get(r.source_type, r.source_type),
        "source_id": r.source_id,
        "amount": r.amount,
        "reason": r.reason,
        "channel": r.channel,
        "suggested_channel": _suggested_channel(db, r) if r.status == "pending" else None,
        "status": r.status,
        "already_billed": _already_billed(db, r) if r.status == "pending" else False,
        "raised_at": r.processed_at.isoformat() if r.processed_at else None,
        "paid_at": (r.settled_at or r.processed_at).isoformat() if r.status != "pending" and (r.settled_at or r.processed_at) else None,
        "paid_by_name": staff.get(by_id) if r.status != "pending" else None,
        "admission_token": admission_token,
    }


@router.get("")
def list_refunds(db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    """Reception's Refunds page: everything still owed (any age) plus the last 30 days of paid/closed refunds."""
    _require_refund_staff(current_doctor)
    hospital_id = current_doctor.hospital_id
    cutoff = now_ist_naive() - timedelta(days=30)
    paid_on = func.coalesce(Refund.settled_at, Refund.processed_at)

    pending = db.query(Refund).filter(
        Refund.hospital_id == hospital_id, Refund.status == "pending"
    ).order_by(Refund.processed_at.asc()).all()
    history = db.query(Refund).filter(
        Refund.hospital_id == hospital_id, Refund.status.in_(["completed", "dismissed"]), paid_on >= cutoff
    ).order_by(paid_on.desc()).all()

    rows = pending + history
    patient_ids = {r.patient_id for r in rows if r.patient_id}
    patients = {p.id: p for p in db.query(Patient).filter(Patient.id.in_(patient_ids)).all()} if patient_ids else {}
    staff_ids = {i for r in rows for i in (r.settled_by, r.processed_by) if i}
    staff = {d.id: d.name for d in db.query(Doctor).filter(Doctor.id.in_(staff_ids)).all()} if staff_ids else {}

    return {
        "pending": [_serialize_refund(db, r, patients, staff) for r in pending],
        "history": [_serialize_refund(db, r, patients, staff) for r in history],
        "history_paid_total": round(sum((r.amount or 0) for r in history if r.status == "completed"), 2),
    }


@router.post("/{refund_id}/settle")
def settle_refund(refund_id: int, body: SettleRefundIn, db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    """Reception has handed the money back. Only now does it leave Collected
    (netted against the day the original money came in) and the day-end till."""
    _require_refund_staff(current_doctor)
    require_present(db, current_doctor)
    if body.channel not in SETTLE_CHANNELS:
        raise HTTPException(status_code=400, detail="Choose how the refund is paid: cash, card, UPI, bank transfer or online")
    # Row lock: two clicks (or two receptionists) at the same moment cannot both pay the same refund.
    r = db.query(Refund).filter(Refund.id == refund_id, Refund.hospital_id == current_doctor.hospital_id).with_for_update().first()
    if not r:
        raise HTTPException(status_code=404, detail="Refund not found")
    if r.status != "pending":
        raise HTTPException(status_code=400, detail="This refund is already closed")
    if _already_billed(db, r):
        raise HTTPException(status_code=400, detail="This fee is already on an issued invoice. Billed money cannot be refunded — close this refund instead.")

    old_channel = r.channel
    r.channel = body.channel
    r.status = "completed"
    r.settled_at = now_ist_naive()
    r.settled_by = current_doctor.id
    db.flush()
    patient = db.query(Patient).filter(Patient.id == r.patient_id).first() if r.patient_id else None
    _who = _refund_patient_name(db, r, patient)
    notify_admin_refund(db, r, current_doctor, _who, kind="paid")
    stage_action(
        db, current_doctor,
        action="refund_paid", target_type="refund", target_id=r.id, target_label=(_who or "")[:120],
        details=f"{r.source_type} #{r.source_id}, Rs.{r.amount:.2f}. Status pending -> completed. Method {old_channel} -> {r.channel}",
    )
    db.commit()
    return {"message": "Refund recorded as paid"}


@router.post("/{refund_id}/dismiss")
def dismiss_refund(refund_id: int, body: DismissRefundIn, db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    """Reception closes a pending refund without paying it (e.g. fee already billed,
    patient waived it). Never touches Collected. Reason is required and goes to admin."""
    _require_refund_staff(current_doctor)
    why = (body.reason or "").strip()
    if len(why) < 3:
        raise HTTPException(status_code=400, detail="Please give a reason")
    r = db.query(Refund).filter(Refund.id == refund_id, Refund.hospital_id == current_doctor.hospital_id).with_for_update().first()
    if not r:
        raise HTTPException(status_code=404, detail="Refund not found")
    if r.status != "pending":
        raise HTTPException(status_code=400, detail="This refund is already closed")

    r.status = "dismissed"
    r.reason = f"{r.reason or 'Refund'} — not paid: {why}"
    r.settled_at = now_ist_naive()
    r.settled_by = current_doctor.id
    db.flush()
    patient = db.query(Patient).filter(Patient.id == r.patient_id).first() if r.patient_id else None
    _who = _refund_patient_name(db, r, patient)
    notify_admin_refund(db, r, current_doctor, _who, kind="dismissed")
    stage_action(
        db, current_doctor,
        action="refund_dismissed", target_type="refund", target_id=r.id, target_label=(_who or "")[:120],
        details=f"{r.source_type} #{r.source_id}, Rs.{r.amount:.2f}. Status pending -> dismissed. Reason: {why}"[:1500],
    )
    db.commit()
    return {"message": "Refund closed without payment"}