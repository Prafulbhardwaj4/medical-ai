from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session
from sqlalchemy import or_, func
from sqlalchemy.exc import IntegrityError
from datetime import datetime, timedelta
import json, os

from app.utils.inventory import line_total
from app.database import get_db
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.models.hospital import Hospital
from app.models.checkin import Checkin
from app.models.consultation import Consultation
from app.models.test_order import TestOrder
from app.models.radiology_order import RadiologyOrder
from app.models.medicine_order import MedicineOrder
from app.models.invoice import Invoice
from app.models.opd_charge import OpdCharge
from app.models.hospital_medicine import HospitalMedicine
from app.models.admission import Admission, AdmissionCharge
from app.models.admission_deposit import AdmissionDeposit
from app.models.upgrade_request import UpgradeRequest
from app.models.notification import Notification
from pydantic import BaseModel
from typing import Optional
from app.models.refund import Refund
from app.models.day_end_close import DayEndClose
from app.models.credit_debit_note import CreditDebitNote
from app.models.waiver_request import WaiverRequest
from app.schemas.billing import DayEndCloseIn, CreditDebitNoteIn, WaiverIn
from app.utils.gst import apply_gst
from app.utils.auth import get_current_doctor
from app.utils.audit import log_action, log_record_access
from app.services.pdf_service import generate_invoice_pdf, generate_credit_debit_note_pdf
from app.utils.timezone import ist_today, ist_day_bounds, ist_date, now_ist_naive
from app.utils.money_totals import collection_entries, collected_summary, collected_by_day, billed_total, uninvoiced_appointment_fees
from app.utils.receipts import next_receipt_number, next_note_number, generate_verify_hash
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.utils.rate_limit import limiter
from app.utils.qr_hash import hash_equals

router = APIRouter(prefix="/billing", tags=["billing"])

TIER_CATALOG_PY = [
    {"key": "foundation", "label": "Foundation"},
    {"key": "growth", "label": "Growth"},
    {"key": "scale", "label": "Scale"},
    {"key": "enterprise", "label": "Enterprise"},
]


class UpgradeNudgeIn(BaseModel):
    tier: str


class UpgradeRequestIn(BaseModel):
    tier: str
    message: Optional[str] = None


@router.post("/request-upgrade-nudge")
def request_upgrade_nudge(
    body: UpgradeNudgeIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """A non-admin staff member taps 'Ask Admin to Upgrade' in the tier
    gate modal — this is just an internal nudge, no real request is filed
    with super admin yet. target_doctor_id is left None so every admin/
    sub_admin at the hospital sees it (see notifications.py's admin
    visibility rule)."""
    if body.tier not in [t["key"] for t in TIER_CATALOG_PY]:
        raise HTTPException(status_code=400, detail="Invalid plan")
    tier_label = next((t["label"] for t in TIER_CATALOG_PY if t["key"] == body.tier), body.tier)
    role_labels = current_doctor.role.value.replace("_", " ").title()
    db.add(Notification(
        hospital_id=current_doctor.hospital_id,
        source_key=f"upgrade_nudge:{current_doctor.id}:{now_ist_naive().isoformat()}",
        type="upgrade_request_internal",
        severity="info",
        title="Staff requested a plan upgrade",
        message=f"{current_doctor.title} {current_doctor.name} ({role_labels}) wants to upgrade this hospital to the {tier_label} plan.",
        target_doctor_id=None,
        link_type="upgrade",
    ))
    db.commit()
    return {"message": "Sent to your hospital admin."}


@router.post("/request-upgrade")
def request_upgrade(
    body: UpgradeRequestIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """The hospital admin actually submits an upgrade request — this is
    the real lead that reaches super admin's Upgrade Requests tab."""
    if current_doctor.role.value not in ["admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    if body.tier not in [t["key"] for t in TIER_CATALOG_PY]:
        raise HTTPException(status_code=400, detail="Invalid plan")
    if len((body.message or "")) > 1000:
        raise HTTPException(status_code=400, detail="Message is too long")
    if db.query(UpgradeRequest).filter(
        UpgradeRequest.hospital_id == current_doctor.hospital_id,
        UpgradeRequest.requested_tier == body.tier,
        UpgradeRequest.status.in_(["new", "contacted"]),
    ).first():
        raise HTTPException(status_code=400, detail="You already have an open request for this plan — our team will reach out shortly")

    db.add(UpgradeRequest(
        hospital_id=current_doctor.hospital_id,
        requested_by_id=current_doctor.id,
        requested_tier=body.tier,
        message=(body.message or "").strip() or None,
        contact_name=f"{current_doctor.title} {current_doctor.name}",
        contact_phone=current_doctor.phone,
        contact_email=current_doctor.email,
    ))
    db.commit()
    return {"message": "Request sent — our team will reach out shortly."}


def require_billing_staff(current_doctor: Doctor):
    if current_doctor.role.value not in ["receptionist", "pharmacy", "admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")


def gather_invoice_items(db: Session, checkin: Checkin):
    items = []

    if checkin.consultation_fee and checkin.is_paid:
        items.append({
            "type": "consultation",
            "name": "Consultation Fee",
            "qty": 1,
            "unit_price": checkin.consultation_fee,
            "line_total": checkin.consultation_fee
        })

    consultation_ids = [
        c.id for c in db.query(Consultation).filter(
            Consultation.patient_id == checkin.patient_id,
            Consultation.is_voided == False,
            or_(
                Consultation.token_number == checkin.token_number,
                Consultation.token_number.like(f"{checkin.token_number}-%")
            )
        ).all()
    ]

    test_orders = db.query(TestOrder).filter(
        TestOrder.patient_id == checkin.patient_id,
        TestOrder.hospital_id == checkin.hospital_id,
        TestOrder.status.in_(["paid", "sample_collected", "processing", "result_entered", "verified_released"]),
        TestOrder.consultation_id.in_(consultation_ids) if consultation_ids else False
    ).all()
    for t in test_orders:
        items.append({
            "type": "test",
            "name": t.test_name,
            "qty": 1,
            "unit_price": t.price,
            "line_total": t.price
        })

    medicine_orders = db.query(MedicineOrder).filter(
        MedicineOrder.patient_id == checkin.patient_id,
        MedicineOrder.hospital_id == checkin.hospital_id,
        MedicineOrder.status.in_(["paid", "dispensed"]),
        MedicineOrder.consultation_id.in_(consultation_ids) if consultation_ids else False
    ).all()
    for m in medicine_orders:
        billed = m.billed_quantity if m.billed_quantity is not None else m.quantity
        medicine_gst_percent = None
        medicine_hsn_code = None
        if m.catalog_medicine_id:
            hm = db.query(HospitalMedicine).filter(HospitalMedicine.id == m.catalog_medicine_id).first()
            medicine_gst_percent = hm.gst_percent if hm else None
            medicine_hsn_code = hm.hsn_code if hm else None
        items.append({
            "type": "medicine",
            "name": f"{m.medicine_name}{' (' + m.brand_name + ')' if m.brand_name else ''}",
            "qty": billed or 1,
            "unit_price": m.unit_price or 0,
            "line_total": line_total(m.unit_price or 0, (billed or 1)),
            "_medicine_gst_percent": medicine_gst_percent,
            "_medicine_hsn_code": medicine_hsn_code
        })

    radiology_orders = db.query(RadiologyOrder).filter(
        RadiologyOrder.patient_id == checkin.patient_id,
        RadiologyOrder.hospital_id == checkin.hospital_id,
        RadiologyOrder.status.in_(["paid", "reported", "verified_released"]),
        RadiologyOrder.consultation_id.in_(consultation_ids) if consultation_ids else False
    ).all()
    for r in radiology_orders:
        items.append({
            "type": "radiology",
            "name": r.study_name,
            "qty": 1,
            "unit_price": r.price,
            "line_total": r.price
        })

    opd_charges = db.query(OpdCharge).filter(
        OpdCharge.checkin_id == checkin.id,
        OpdCharge.status == "paid"
    ).all()
    for oc in opd_charges:
        items.append({
            "type": "charge",
            "name": oc.description,
            "qty": oc.quantity,
            "unit_price": oc.amount,
            "line_total": oc.amount * oc.quantity
        })

    return items

def _derive_payment_method(db: Session, checkin: Checkin):
    """Best-effort single payment_method for the whole OPD invoice, derived
    from the underlying paid rows for this visit (Checkin/TestOrder/
    RadiologyOrder/OpdCharge/MedicineOrder each carry their own). Returns the
    common mode if every row agrees, else "mixed" — flagged for Praful's
    review, this exact mixed-method handling was never specified as a
    business rule."""
    modes = set()
    if checkin.payment_method:
        modes.add(checkin.payment_method)
    consultation_ids = [
        c.id for c in db.query(Consultation).filter(
            Consultation.patient_id == checkin.patient_id,
            Consultation.is_voided == False,
            or_(
                Consultation.token_number == checkin.token_number,
                Consultation.token_number.like(f"{checkin.token_number}-%")
            )
        ).all()
    ]
    if consultation_ids:
        for t in db.query(TestOrder).filter(TestOrder.consultation_id.in_(consultation_ids)).all():
            if t.payment_method:
                modes.add(t.payment_method)
        for r in db.query(RadiologyOrder).filter(RadiologyOrder.consultation_id.in_(consultation_ids)).all():
            if r.payment_method:
                modes.add(r.payment_method)
        for mo in db.query(MedicineOrder).filter(
            MedicineOrder.consultation_id.in_(consultation_ids),
            MedicineOrder.status.in_(["paid", "dispensed"]),
        ).all():
            if mo.payment_method:
                modes.add(mo.payment_method)
    for oc in db.query(OpdCharge).filter(OpdCharge.checkin_id == checkin.id).all():
        if oc.payment_method:
            modes.add(oc.payment_method)
    if len(modes) == 1:
        return modes.pop()
    if len(modes) > 1:
        return "mixed"
    return None


@router.post("/checkins/{checkin_id}/finalize-invoice")
def finalize_invoice(
    checkin_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_billing_staff(current_doctor)

    checkin = db.query(Checkin).filter(
        Checkin.id == checkin_id,
        Checkin.hospital_id == current_doctor.hospital_id
    ).first()
    if not checkin:
        raise HTTPException(status_code=404, detail="Visit not found")

    items = gather_invoice_items(db, checkin)
    if not items:
        raise HTTPException(status_code=400, detail="Nothing paid yet for this visit")

    patient = db.query(Patient).filter(Patient.id == checkin.patient_id).first()
    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    consulting_doctor = db.query(Doctor).filter(Doctor.id == checkin.doctor_id).first()

    items, subtotal, gst_total, grand_total = apply_gst(items, hospital)
    if grand_total < 0:
        raise HTTPException(status_code=400, detail="Refunds on this visit are more than what was paid, so the bill would be negative. Ask the admin to review the refund entries before finalizing.")
    payment_method = _derive_payment_method(db, checkin)

    if checkin.is_finalized and checkin.invoice_id:
        # Combined bill regenerates in place when something new was paid later in the
        # same visit (e.g. a test paid after the first invoice was generated) — same
        # invoice row, same receipt number, updated items/total/PDF.
        invoice = db.query(Invoice).filter(Invoice.id == checkin.invoice_id).first()
        invoice.items_json = json.dumps(items)
        invoice.grand_total = grand_total
        invoice.subtotal = subtotal
        invoice.gst_total = gst_total
        invoice.generated_by = current_doctor.id
        invoice.generated_from = current_doctor.role.value
        invoice.payment_method = payment_method
        if not invoice.place_of_supply:
            invoice.place_of_supply = hospital.state
        if not invoice.verify_hash:
            invoice.verify_hash = generate_verify_hash(invoice.id, invoice.hospital_id)
        pdf_path = generate_invoice_pdf(
            invoice.id, hospital, items, grand_total, patient, consulting_doctor,
            receipt_number=invoice.receipt_number, place_of_supply=invoice.place_of_supply,
            subtotal=subtotal, gst_total=gst_total, verify_hash=invoice.verify_hash, is_duplicate=False,
            token_number=checkin.token_number,
        )
        invoice.pdf_path = pdf_path
        db.commit()
        db.refresh(invoice)
        log_action(
            db, current_doctor,
            action="invoice_regenerated",
            target_type="invoice",
            target_id=invoice.id,
            target_label=f"{patient.name if patient else 'Patient'} - Bill {invoice.receipt_number or invoice.id} - Rs.{grand_total:.2f} (Token {checkin.token_number})",
            hospital_id=current_doctor.hospital_id
        )
        return serialize_invoice(invoice)

    invoice = Invoice(
        checkin_id=checkin.id,
        patient_id=checkin.patient_id,
        hospital_id=current_doctor.hospital_id,
        items_json=json.dumps(items),
        grand_total=grand_total,
        subtotal=subtotal,
        gst_total=gst_total,
        generated_by=current_doctor.id,
        generated_from=current_doctor.role.value,
        payment_method=payment_method,
        receipt_number=next_receipt_number(db, hospital),
        place_of_supply=hospital.state,
    )
    db.add(invoice)
    db.flush()
    invoice.verify_hash = generate_verify_hash(invoice.id, invoice.hospital_id)

    pdf_path = generate_invoice_pdf(
        invoice.id, hospital, items, grand_total, patient, consulting_doctor,
        receipt_number=invoice.receipt_number, place_of_supply=invoice.place_of_supply,
        subtotal=subtotal, gst_total=gst_total, verify_hash=invoice.verify_hash, is_duplicate=False,
        token_number=checkin.token_number,
    )
    invoice.pdf_path = pdf_path

    checkin.is_finalized = True
    checkin.invoice_id = invoice.id

    db.commit()
    db.refresh(invoice)

    log_action(
        db, current_doctor,
        action="invoice_generated",
        target_type="invoice",
        target_id=invoice.id,
        target_label=f"{patient.name if patient else 'Patient'} - Bill {invoice.receipt_number or invoice.id} - Rs.{grand_total:.2f} (Token {checkin.token_number})",
        hospital_id=current_doctor.hospital_id
    )
    return serialize_invoice(invoice)


def serialize_invoice(invoice: Invoice):
    return {
        "id": invoice.id,
        "checkin_id": invoice.checkin_id,
        "receipt_number": invoice.receipt_number,
        "items": json.loads(invoice.items_json),
        "subtotal": invoice.subtotal,
        "gst_total": invoice.gst_total,
        "grand_total": invoice.grand_total,
        "generated_from": invoice.generated_from,
        "place_of_supply": invoice.place_of_supply,
        # Reserved for e-invoicing — always null until IRP integration exists.
        "irn": invoice.irn,
        "einvoice_status": invoice.einvoice_status,
        "generated_at": invoice.generated_at.isoformat() if invoice.generated_at else None
    }


@router.get("/checkins/{checkin_id}/invoice")
def get_invoice_for_checkin(
    checkin_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_billing_staff(current_doctor)

    checkin = db.query(Checkin).filter(
        Checkin.id == checkin_id,
        Checkin.hospital_id == current_doctor.hospital_id
    ).first()
    if not checkin or not checkin.invoice_id:
        raise HTTPException(status_code=404, detail="No invoice generated yet for this visit")

    invoice = db.query(Invoice).filter(Invoice.id == checkin.invoice_id).first()
    return serialize_invoice(invoice)


@router.get("/invoices/patient/{patient_id}")
def list_patient_invoices(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Lightweight invoice list for a single patient — used by the refund
    flow and the credit/debit note UI to pick which invoice a correction
    applies to. Open to any billing-facing role, unlike /invoices (which is
    the admin-only revenue listing)."""
    require_billing_staff(current_doctor)
    invoices = db.query(Invoice).filter(
        Invoice.patient_id == patient_id,
        Invoice.hospital_id == current_doctor.hospital_id
    ).order_by(Invoice.generated_at.desc()).limit(50).all()
    return [{
        "id": inv.id,
        "receipt_number": inv.receipt_number,
        "grand_total": inv.grand_total,
        "generated_at": inv.generated_at.isoformat() if inv.generated_at else None
    } for inv in invoices]


@router.get("/invoices/{invoice_id}/pdf")
def download_invoice_pdf(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_billing_staff(current_doctor)

    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.hospital_id == current_doctor.hospital_id
    ).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    log_record_access(db, current_doctor, "invoice_pdf_downloaded", "invoice", invoice.id, f"Invoice {invoice.id}")

    patient = db.query(Patient).filter(Patient.id == invoice.patient_id).first()
    hospital = db.query(Hospital).filter(Hospital.id == invoice.hospital_id).first()
    items = json.loads(invoice.items_json)

    checkin_for_doctor = db.query(Checkin).filter(Checkin.id == invoice.checkin_id).first()
    consulting_doctor = db.query(Doctor).filter(Doctor.id == checkin_for_doctor.doctor_id).first() if checkin_for_doctor else None
    if not invoice.verify_hash:
        invoice.verify_hash = generate_verify_hash(invoice.id, invoice.hospital_id)
        db.commit()
    pdf_path = generate_invoice_pdf(
        invoice.id, hospital, items, invoice.grand_total, patient, consulting_doctor,
        receipt_number=invoice.receipt_number, place_of_supply=invoice.place_of_supply,
        subtotal=invoice.subtotal, gst_total=invoice.gst_total, verify_hash=invoice.verify_hash, is_duplicate=True,
        token_number=checkin_for_doctor.token_number if checkin_for_doctor else None,
    )
    if invoice.pdf_path != pdf_path:
        invoice.pdf_path = pdf_path
        db.commit()

    return FileResponse(pdf_path, media_type="application/pdf", filename=os.path.basename(pdf_path), headers={"Cache-Control": "no-store"})

@router.get("/invoices")
def list_invoices(
    from_date: str = None,
    to_date: str = None,
    search: str = "",
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in ["admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")

    query = db.query(Invoice).filter(Invoice.hospital_id == current_doctor.hospital_id)

    if from_date:
        query = query.filter(Invoice.generated_at >= datetime.fromisoformat(from_date))
    if to_date:
        query = query.filter(Invoice.generated_at <= datetime.fromisoformat(to_date + "T23:59:59"))

    invoices = query.order_by(Invoice.generated_at.desc()).limit(500).all()

    result = []
    for inv in invoices:
        patient = db.query(Patient).filter(Patient.id == inv.patient_id).first()
        checkin = db.query(Checkin).filter(Checkin.id == inv.checkin_id).first()
        if search and patient and search.lower() not in patient.name.lower() and (not checkin or search.lower() not in (checkin.token_number or "").lower()):
            continue
        result.append({
            "id": inv.id,
            "patient_name": patient.name if patient else "Unknown",
            "token_number": checkin.token_number if checkin else "—",
            "patient_uid": patient.patient_uid if patient else "—",
            "grand_total": inv.grand_total,
            "item_count": len(json.loads(inv.items_json)),
            "generated_from": inv.generated_from,
            "payment_method": inv.payment_method,
            "generated_at": inv.generated_at.isoformat() if inv.generated_at else None
        })
    return result


def serialize_credit_debit_note(note):
    return {
        "id": note.id,
        "invoice_id": note.invoice_id,
        "note_type": note.note_type,
        "note_number": note.note_number,
        "invoice_number": note.invoice_number,
        "invoice_date": note.invoice_date.isoformat() if note.invoice_date else None,
        "amount": note.amount,
        "reason": note.reason,
        "refund_id": note.refund_id,
        "created_at": note.created_at.isoformat() if note.created_at else None,
    }


@router.post("/invoices/{invoice_id}/credit-debit-note")
def create_credit_debit_note(
    invoice_id: int,
    body: CreditDebitNoteIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Manual credit/debit note against an already-issued invoice. The
    original invoice is never edited directly — GST law requires a
    supplementary document instead."""
    require_billing_staff(current_doctor)
    if body.note_type not in ("credit", "debit"):
        raise HTTPException(status_code=400, detail="note_type must be 'credit' or 'debit'")
    if body.amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be greater than zero")
    if not body.reason.strip():
        raise HTTPException(status_code=400, detail="A reason is required")

    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.hospital_id == current_doctor.hospital_id
    ).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")

    # ---- cap + duplicate guard ----
    body.amount = round(body.amount, 2)
    if not (0 < body.amount < 1_000_000_000):
        raise HTTPException(status_code=400, detail="Amount must be greater than zero")
    db.query(Invoice).filter(Invoice.id == invoice.id).with_for_update().first()  # serialise notes on one invoice
    existing = db.query(CreditDebitNote).filter(CreditDebitNote.invoice_id == invoice.id).all()
    credited = sum((n.amount or 0) for n in existing if n.note_type == "credit")
    debited = sum((n.amount or 0) for n in existing if n.note_type == "debit")
    problem = None
    if body.note_type == "credit" and body.amount > round((invoice.grand_total or 0) + debited - credited, 2) + 0.005:
        left = max(round((invoice.grand_total or 0) + debited - credited, 2), 0)
        problem = (400, f"Credit of Rs.{body.amount:.2f} is more than what is left to credit on this invoice (Rs.{left:.2f}).", "credit_note_blocked_over_cap")
    else:
        window = now_ist_naive() - timedelta(minutes=2)
        if any(n.note_type == body.note_type and n.amount == body.amount and n.created_at and n.created_at >= window for n in existing):
            problem = (409, f"An identical {body.note_type} note of Rs.{body.amount:.2f} was issued on this invoice in the last 2 minutes.", f"{body.note_type}_note_blocked_duplicate")
    if problem:
        db.rollback()
        log_action(
            db, current_doctor, action=problem[2], target_type="invoice", target_id=invoice_id,
            details=f"BLOCKED {body.note_type} note Rs.{body.amount:.2f}. {problem[1]}"[:1500],
            hospital_id=current_doctor.hospital_id,
        )
        raise HTTPException(status_code=problem[0], detail=problem[1])

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    note = CreditDebitNote(
        hospital_id=current_doctor.hospital_id,
        invoice_id=invoice.id,
        patient_id=invoice.patient_id,
        note_type=body.note_type,
        note_number=next_note_number(db, hospital, body.note_type),
        invoice_number=invoice.receipt_number,
        invoice_date=invoice.generated_at,
        amount=body.amount,
        reason=body.reason.strip(),
        created_by=current_doctor.id,
    )
    db.add(note)
    db.commit()
    db.refresh(note)

    patient = db.query(Patient).filter(Patient.id == invoice.patient_id).first()
    log_action(
        db, current_doctor,
        action=f"{body.note_type}_note_created",
        target_type="invoice",
        target_id=invoice.id,
        target_label=f"{patient.name} ({patient.patient_uid})" if patient else str(invoice.patient_id),
        details=f"{body.note_type.title()} note {note.note_number} — Rs.{body.amount:.2f} against invoice {invoice.receipt_number or invoice.id} — {body.reason}"
    )
    return serialize_credit_debit_note(note)


@router.get("/invoices/{invoice_id}/credit-debit-notes")
def list_credit_debit_notes(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_billing_staff(current_doctor)
    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.hospital_id == current_doctor.hospital_id
    ).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    notes = db.query(CreditDebitNote).filter(
        CreditDebitNote.invoice_id == invoice_id
    ).order_by(CreditDebitNote.created_at.desc()).all()
    return [serialize_credit_debit_note(n) for n in notes]


@router.get("/credit-debit-notes/{note_id}/pdf")
def download_credit_debit_note_pdf(
    note_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """Item 4 fix — CN/DN never had a document before this."""
    require_billing_staff(current_doctor)
    note = db.query(CreditDebitNote).filter(
        CreditDebitNote.id == note_id,
        CreditDebitNote.hospital_id == current_doctor.hospital_id
    ).first()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    invoice = db.query(Invoice).filter(Invoice.id == note.invoice_id).first()
    patient = db.query(Patient).filter(Patient.id == note.patient_id).first()
    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    pdf_path = generate_credit_debit_note_pdf(note, invoice, hospital, patient)
    log_record_access(db, current_doctor, "credit_debit_note_downloaded", "credit_debit_note", note.id, f"Note {note.id}")
    return FileResponse(pdf_path, media_type="application/pdf", filename=f"{note.note_number}.pdf")


@router.get("/verify/{invoice_id}")
@limiter.limit("10/minute")
def verify_invoice(request: Request, invoice_id: int, hash: str, db: Session = Depends(get_db)):
    """Public, unauthenticated — item 9 fix, mirrors consultations.py's
    prescription verify endpoint. Masks the patient name."""
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not invoice:
        return {"valid": False, "reason": "Invoice not found"}
    if not hash_equals(invoice.verify_hash, hash):
        return {"valid": False, "reason": "Verification code mismatch — possible tampering"}

    patient = db.query(Patient).filter(Patient.id == invoice.patient_id).first()
    hospital = db.query(Hospital).filter(Hospital.id == invoice.hospital_id).first()
    name_parts = (patient.name if patient else "").split()
    masked_name = name_parts[0] if name_parts else ""
    if len(name_parts) > 1:
        masked_name += f" {name_parts[1][0]}."

    return {
        "valid": True,
        "invoice_id": invoice.id,
        "receipt_number": invoice.receipt_number,
        "hospital_name": hospital.name if hospital else None,
        "patient_name": masked_name,
        "grand_total": invoice.grand_total,
        "date": invoice.generated_at.isoformat() if invoice.generated_at else None,
    }


def _waiver_threshold(hospital, bill_total: float) -> float:
    """Auto-approve limit for a waiver on this bill — the larger of the
    hospital's flat rupee cap and its percent-of-bill cap. Either alone
    being enough is enough; no unlimited, unlogged discretion at any tier."""
    cap = hospital.waiver_auto_approve_cap or 0.0
    pct_cap = (hospital.waiver_auto_approve_percent or 0.0) / 100.0 * bill_total
    return max(cap, pct_cap)


def _apply_waiver_charge(db: Session, waiver: WaiverRequest, actor: Doctor):
    """Creates the actual negative bill line once a waiver is approved
    (immediately for auto-approved ones, or on manual admin approval)."""
    if waiver.admission_id:
        _adm = db.query(Admission).filter(Admission.id == waiver.admission_id).first()
        if not _adm or _adm.status != "admitted":
            raise HTTPException(status_code=400, detail="This admission is already discharged — a waiver can no longer be added to its closed bill")
        charge = AdmissionCharge(
            admission_id=waiver.admission_id, charge_type="other",
            description=f"Waiver/Discount — {waiver.reason}",
            amount=-abs(waiver.amount), quantity=1, added_by=actor.id, charged_at=now_ist_naive(),
        )
        db.add(charge)
        db.flush()
        waiver.charge_id = charge.id
    else:
        checkin = db.query(Checkin).filter(Checkin.id == waiver.checkin_id).first()
        charge = OpdCharge(
            checkin_id=waiver.checkin_id, patient_id=checkin.patient_id, hospital_id=waiver.hospital_id,
            description=f"Waiver/Discount — {waiver.reason}", amount=-abs(waiver.amount), quantity=1,
            added_by=actor.id, status="paid", paid_at=now_ist_naive(),
        )
        db.add(charge)
        db.flush()
        waiver.charge_id = charge.id


@router.post("/waivers")
def create_waiver(
    body: WaiverIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    require_billing_staff(current_doctor)
    if body.amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be greater than zero")
    if not body.reason.strip():
        raise HTTPException(status_code=400, detail="A reason is required")
    if not body.checkin_id and not body.admission_token:
        raise HTTPException(status_code=400, detail="Either checkin_id or admission_token is required")
    if body.checkin_id and body.admission_token:
        raise HTTPException(status_code=400, detail="Provide only one of checkin_id or admission_token")

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()

    admission_internal_id = None
    if body.admission_token:
        from app.routers.admissions import _build_discharge_bill
        admission = db.query(Admission).filter(
            Admission.public_token == body.admission_token,
            Admission.hospital_id == current_doctor.hospital_id
        ).first()
        if not admission:
            raise HTTPException(status_code=404, detail="Admission not found")
        if admission.status != "admitted":
            raise HTTPException(status_code=400, detail="Cannot apply a waiver to a discharged admission")
        admission_internal_id = admission.id
        _, bill_total = _build_discharge_bill(db, admission)
    else:
        checkin = db.query(Checkin).filter(
            Checkin.id == body.checkin_id,
            Checkin.hospital_id == current_doctor.hospital_id
        ).first()
        if not checkin:
            raise HTTPException(status_code=404, detail="Visit not found")
        items = gather_invoice_items(db, checkin)
        bill_total = sum(i["line_total"] for i in items)

    if body.amount > bill_total:
        raise HTTPException(status_code=400, detail="Waiver amount cannot exceed the current bill total")

    threshold = _waiver_threshold(hospital, bill_total)
    waiver = WaiverRequest(
        hospital_id=current_doctor.hospital_id, checkin_id=body.checkin_id, admission_id=admission_internal_id,
        amount=body.amount, reason=body.reason.strip(), requested_by=current_doctor.id,
    )

    if body.amount <= threshold:
        waiver.status = "approved"
        waiver.resolved_by = current_doctor.id
        waiver.resolved_at = now_ist_naive()
        db.add(waiver)
        db.flush()
        _apply_waiver_charge(db, waiver, current_doctor)
        db.commit()
        log_action(db, current_doctor, action="waiver_applied", target_type=("admission" if admission_internal_id else "checkin"),
                   target_id=admission_internal_id or body.checkin_id, target_label=f"Rs.{body.amount:.2f} waiver", details=waiver.reason)
        return {"message": "Waiver applied", "status": "approved"}
    else:
        waiver.status = "pending_approval"
        db.add(waiver)
        db.commit()
        return {"message": "Waiver exceeds the auto-approve limit — sent for admin approval", "status": "pending_approval", "id": waiver.id}


@router.get("/waivers/pending")
def list_pending_waivers(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in ["admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    waivers = db.query(WaiverRequest).filter(
        WaiverRequest.hospital_id == current_doctor.hospital_id,
        WaiverRequest.status == "pending_approval"
    ).order_by(WaiverRequest.requested_at.desc()).all()

    result = []
    for w in waivers:
        requester = db.query(Doctor).filter(Doctor.id == w.requested_by).first()
        if w.admission_id:
            adm = db.query(Admission).filter(Admission.id == w.admission_id).first()
            p = db.query(Patient).filter(Patient.id == adm.patient_id).first() if adm else None
            label = f"{p.name} ({p.patient_uid}) — IPD" if p else "IPD admission"
        else:
            c = db.query(Checkin).filter(Checkin.id == w.checkin_id).first()
            p = db.query(Patient).filter(Patient.id == c.patient_id).first() if c else None
            label = f"{p.name} ({p.patient_uid}) — OPD" if p else "OPD visit"
        result.append({
            "id": w.id, "amount": w.amount, "reason": w.reason, "label": label,
            "requested_by": f"{requester.title} {requester.name}" if requester else "—",
            "requested_at": w.requested_at.isoformat() if w.requested_at else None,
        })
    return result


@router.patch("/waivers/{waiver_id}/approve")
def approve_waiver(
    waiver_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in ["admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    waiver = db.query(WaiverRequest).filter(
        WaiverRequest.id == waiver_id,
        WaiverRequest.hospital_id == current_doctor.hospital_id
    ).first()
    if not waiver:
        raise HTTPException(status_code=404, detail="Waiver request not found")
    if waiver.status != "pending_approval":
        raise HTTPException(status_code=400, detail="Only a pending waiver can be approved")
    waiver.status = "approved"
    waiver.resolved_by = current_doctor.id
    waiver.resolved_at = now_ist_naive()
    _apply_waiver_charge(db, waiver, current_doctor)
    db.commit()
    log_action(db, current_doctor, action="waiver_approved", target_type=("admission" if waiver.admission_id else "checkin"),
               target_id=waiver.admission_id or waiver.checkin_id, target_label=f"Rs.{waiver.amount:.2f} waiver", details=waiver.reason)
    return {"message": "Waiver approved and applied"}


@router.patch("/waivers/{waiver_id}/reject")
def reject_waiver(
    waiver_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in ["admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    waiver = db.query(WaiverRequest).filter(
        WaiverRequest.id == waiver_id,
        WaiverRequest.hospital_id == current_doctor.hospital_id
    ).first()
    if not waiver:
        raise HTTPException(status_code=404, detail="Waiver request not found")
    if waiver.status != "pending_approval":
        raise HTTPException(status_code=400, detail="Only a pending waiver can be rejected")
    waiver.status = "rejected"
    waiver.resolved_by = current_doctor.id
    waiver.resolved_at = now_ist_naive()
    db.commit()
    return {"message": "Waiver rejected"}


# Revenue History (admin) — aggregate totals, not individual invoices (that's /invoices above).
# Deliberately bounded (3 months daily / 18 months monthly) rather than "since hospital
# creation": covers every real use an admin has (this week, month-over-month, year-over-year
# comparison) while keeping the query fast regardless of how long a hospital has been running.
# Computed live from Invoice rows each call, no rollup table — fine at real single-hospital
# invoice volumes, and each hospital's query only ever touches its own bounded window, so this
# doesn't get slower as more hospitals use the platform. Revisit only if one specific hospital's
# window genuinely gets big enough to matter, not preemptively.
MAX_DAILY_RANGE_DAYS = 548         # ~18 months, matches MAX_MONTHLY_RANGE_MONTHS
MAX_MONTHLY_RANGE_MONTHS = 18

def _clamp_daily_range(from_date: str, to_date: str):
    today = ist_today()
    earliest = today - timedelta(days=MAX_DAILY_RANGE_DAYS)
    to_d = datetime.fromisoformat(to_date).date() if to_date else today
    from_d = datetime.fromisoformat(from_date).date() if from_date else earliest
    to_d = min(to_d, today)
    from_d = max(from_d, earliest)
    if from_d > to_d:
        from_d = to_d
    return from_d, to_d

@router.get("/revenue-history/daily")
def revenue_history_daily(
    from_date: str = None,
    to_date: str = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in ["admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")

    from_d, to_d = _clamp_daily_range(from_date, to_date)
    range_start, _ = ist_day_bounds(from_d)
    _, range_end = ist_day_bounds(to_d)

    invoices = db.query(Invoice).filter(
        Invoice.hospital_id == current_doctor.hospital_id,
        Invoice.generated_at >= range_start,
        Invoice.generated_at < range_end
    ).all()

    buckets = {}
    for inv in invoices:
        d = ist_date(inv.generated_at)
        if d not in buckets:
            buckets[d] = {"total": 0.0, "invoice_count": 0, "collected": 0.0}
        buckets[d]["total"] += inv.subtotal if inv.subtotal is not None else inv.grand_total  # BILLED: pre-tax invoice value by invoice date
        buckets[d]["invoice_count"] += 1

    # BILLED also includes appointment fees collected at reception that have no invoice yet
    for paid_at, amt in uninvoiced_appointment_fees(db, current_doctor.hospital_id, range_start, range_end):
        d = ist_date(paid_at)
        if d not in buckets:
            buckets[d] = {"total": 0.0, "invoice_count": 0, "collected": 0.0}
        buckets[d]["total"] += amt

    # COLLECTED: by payment date, net of refunds and waivers (same helper as day-end)
    for d, amt in collected_by_day(db, current_doctor.hospital_id, range_start, range_end).items():
        if d not in buckets:
            buckets[d] = {"total": 0.0, "invoice_count": 0, "collected": 0.0}
        buckets[d]["collected"] = amt

    return {
        "from_date": from_d.isoformat(),
        "to_date": to_d.isoformat(),
        "days": [
            {"date": d.isoformat(), "total": round(v["total"], 2), "billed": round(v["total"], 2),
             "collected": round(v["collected"], 2), "invoice_count": v["invoice_count"]}
            for d, v in sorted(buckets.items())
        ]
    }

def _clamp_monthly_range(from_month: str, to_month: str):
    today = ist_today()
    def month_start(y, m):
        return datetime(y, m, 1).date()
    def add_months(y, m, n):
        total = (y * 12 + (m - 1)) + n
        return total // 12, total % 12 + 1

    ey, em = add_months(today.year, today.month, -(MAX_MONTHLY_RANGE_MONTHS - 1))
    earliest = month_start(ey, em)
    latest = month_start(today.year, today.month)

    if to_month:
        ty, tm = [int(x) for x in to_month.split("-")]
        to_d = month_start(ty, tm)
    else:
        to_d = latest
    if from_month:
        fy, fm = [int(x) for x in from_month.split("-")]
        from_d = month_start(fy, fm)
    else:
        from_d = earliest

    to_d = min(to_d, latest)
    from_d = max(from_d, earliest)
    if from_d > to_d:
        from_d = to_d
    return from_d, to_d

def _csv_response(rows, filename):
    import csv, io
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in rows:
        # Guard against spreadsheet formula injection from text cells.
        w.writerow([("'" + c) if isinstance(c, str) and c[:1] in ("=", "+", "-", "@") else c for c in r])
    return Response(
        content="\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/revenue-history/daily/export")
def export_revenue_history_daily(
    from_date: str = None,
    to_date: str = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in ["admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    data = revenue_history_daily(from_date, to_date, db, current_doctor)
    rows = [["Date", "Billed (pre-tax, by invoice date)", "Collected (by payment date, net of refunds and waivers)", "Invoices"]]
    rows += [[d["date"], d["billed"], d["collected"], d["invoice_count"]] for d in data["days"]]
    _filename = f"billed-{data['from_date']}-to-{data['to_date']}.csv"
    log_action(
        db, current_doctor,
        action="billing_report_exported",
        target_type="billing_report",
        target_label=_filename,
        details=json.dumps({"report": "revenue_history_daily", "from": data["from_date"], "to": data["to_date"], "rows": len(rows) - 1}),
        hospital_id=current_doctor.hospital_id,
    )
    return _csv_response(rows, _filename)


@router.get("/day-end-summary/export")
def export_day_end_summary(
    date: str = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in ["receptionist", "admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    data = day_end_summary(date, db, current_doctor)
    rows = [["Date", "Section", "Item", "Amount (Rs)"]]
    for mode, cats in (data.get("by_mode") or {}).items():
        for cat, amt in (cats or {}).items():
            rows.append([data["date"], f"Collected - {mode}", cat, amt])
    for ch, amt in (data.get("refunds_by_channel") or {}).items():
        rows.append([data["date"], "Refunds paid back", ch, -abs(amt)])
    for mode, amt in (data.get("system_totals") or {}).items():
        rows.append([data["date"], "Net system total (after refunds)", mode, amt])
    cl = data.get("close")
    if cl:
        rows.append([data["date"], "Counted at close", "cash", cl.get("counted_cash")])
        rows.append([data["date"], "Counted at close", "card", cl.get("counted_card")])
        rows.append([data["date"], "Counted at close", "upi", cl.get("counted_upi")])
    _filename = f"day-end-{data['date']}.csv"
    log_action(
        db, current_doctor,
        action="billing_report_exported",
        target_type="billing_report",
        target_label=_filename,
        details=json.dumps({"report": "day_end_summary", "date": data["date"], "rows": len(rows) - 1}),
        hospital_id=current_doctor.hospital_id,
    )
    return _csv_response(rows, _filename)


@router.get("/revenue-history/monthly")
def revenue_history_monthly(
    from_month: str = None,   # "YYYY-MM"
    to_month: str = None,     # "YYYY-MM"
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in ["admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")

    from_d, to_d = _clamp_monthly_range(from_month, to_month)
    range_start, _ = ist_day_bounds(from_d)
    to_next_y, to_next_m = (to_d.year + 1, 1) if to_d.month == 12 else (to_d.year, to_d.month + 1)
    range_end_ist = datetime(to_next_y, to_next_m, 1).date()
    _, range_end = ist_day_bounds(range_end_ist - timedelta(days=1))

    invoices = db.query(Invoice).filter(
        Invoice.hospital_id == current_doctor.hospital_id,
        Invoice.generated_at >= range_start,
        Invoice.generated_at < range_end
    ).all()

    buckets = {}
    for inv in invoices:
        d = ist_date(inv.generated_at)
        key = (d.year, d.month)
        if key not in buckets:
            buckets[key] = {"total": 0.0, "invoice_count": 0, "collected": 0.0}
        buckets[key]["total"] += inv.subtotal if inv.subtotal is not None else inv.grand_total  # BILLED: pre-tax invoice value by invoice date
        buckets[key]["invoice_count"] += 1

    # BILLED also includes appointment fees collected at reception that have no invoice yet
    for paid_at, amt in uninvoiced_appointment_fees(db, current_doctor.hospital_id, range_start, range_end):
        d = ist_date(paid_at)
        key = (d.year, d.month)
        if key not in buckets:
            buckets[key] = {"total": 0.0, "invoice_count": 0, "collected": 0.0}
        buckets[key]["total"] += amt

    # COLLECTED: by payment date, net of refunds and waivers (same helper as day-end)
    for d, amt in collected_by_day(db, current_doctor.hospital_id, range_start, range_end).items():
        key = (d.year, d.month)
        if key not in buckets:
            buckets[key] = {"total": 0.0, "invoice_count": 0, "collected": 0.0}
        buckets[key]["collected"] += amt

    return {
        "from_month": f"{from_d.year:04d}-{from_d.month:02d}",
        "to_month": f"{to_d.year:04d}-{to_d.month:02d}",
        "months": [
            {"month": f"{y:04d}-{m:02d}", "total": round(v["total"], 2), "billed": round(v["total"], 2),
             "collected": round(v["collected"], 2), "invoice_count": v["invoice_count"]}
            for (y, m), v in sorted(buckets.items())
        ]
    }


AUTO_CLOSE_NOTE = "[AUTO-CLOSED, NOT COUNTED] No cash count was entered before day rollover. Variance is unknown, not zero."


def close_day_for_hospital(db: Session, hospital_id: int, d, closed_by: int = None, note: str = None):
    """Shared close-one-day logic — used both by the lazy per-request
    catch-up below and by the midnight scheduler in app/scheduler.py.
    closed_by is nullable: the scheduled midnight run has no logged-in staff
    member to attribute it to."""
    day_start, day_end = ist_day_bounds(d)
    has_activity = db.query(Checkin.id).filter(
        Checkin.hospital_id == hospital_id, Checkin.visit_date == d
    ).first()
    if not has_activity:
        return False  # nothing happened that day — nothing to close

    summary = _day_end_summary_core(db, hospital_id, d)
    totals = summary["system_totals"]
    db.add(DayEndClose(
        hospital_id=hospital_id,
        close_date=d,
        system_cash=totals.get("cash", 0), system_card=totals.get("card", 0), system_upi=totals.get("upi", 0),
        counted_cash=None, counted_card=None, counted_upi=None,   # not counted: no variance value is stored
        auto_closed=True,
        notes=note or AUTO_CLOSE_NOTE,
        closed_by=closed_by,
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # another process closed this day first (one close per hospital per day): nothing to do
        return False
    return True


def auto_close_past_days(db: Session, current_doctor: Doctor):
    """Any day before today that reception never manually closed gets closed
    automatically, using system totals as the counted totals (i.e. assuming
    no variance was ever reported). Runs lazily whenever day-end data is
    read (a safety net alongside the midnight scheduler in app/scheduler.py,
    in case the process was down at midnight). Capped at 14 days back so a
    brand-new hospital with no history doesn't walk further than it needs to."""
    today = ist_today()
    for days_back in range(1, 15):
        d = today - timedelta(days=days_back)
        existing = db.query(DayEndClose).filter(
            DayEndClose.hospital_id == current_doctor.hospital_id, DayEndClose.close_date == d
        ).first()
        if existing:
            break  # everything older than this was already caught by a previous run
        closed = close_day_for_hospital(db, current_doctor.hospital_id, d, closed_by=current_doctor.id)
        if not closed:
            continue


@router.get("/day-end-summary")
def day_end_summary(
    date: str = None,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    """§9 — system-logged collections for the day, broken out by mode and
    category, for reception to check their actual cash/card/UPI in hand
    against. Cash refunds issued that day are netted out of the cash total."""
    if current_doctor.role.value not in ["receptionist", "admin", "sub_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")

    if date is None:  # only auto-catch-up when viewing "today" — avoid recursion when auto-closing past days calls this same function
        pass  # past-day closing now runs in the scheduler, so this GET stays read-only

    target_date = datetime.fromisoformat(date).date() if date else ist_today()
    return _day_end_summary_core(db, current_doctor.hospital_id, target_date)


def _day_end_summary_core(db: Session, hospital_id: int, target_date):
    """Plain, request-independent version of the day-end totals computation
    — used by the /day-end-summary endpoint above and by the midnight
    scheduler (app/scheduler.py), neither of which needs an authenticated
    current_doctor to run this."""
    day_start, day_end = ist_day_bounds(target_date)

    by_mode = {}

    def add(mode, category, amount):
        if not mode or not amount:
            return
        by_mode.setdefault(mode, {})
        by_mode[mode][category] = round(by_mode[mode].get(category, 0) + amount, 2)

    # Every "money in" line (consultation, tests, charges, pharmacy, IPD,
    # approved OPD waivers as negatives) comes from the one shared helper, so
    # day-end, billing_today and revenue history always agree.
    for e in collection_entries(db, hospital_id, day_start, day_end):
        add(e["mode"], e["category"], e["amount"])

    # Refunds leave through the channel they were issued on, so each one is netted
    # out of that mode's total (previously only cash refunds were netted, so a
    # pharmacy refund paid back by card/UPI left the card/UPI total overstated).
    # Till view: a refund leaves the drawer on the day it was actually PAID OUT.
    _paid_on = func.coalesce(Refund.settled_at, Refund.processed_at)
    day_refunds = db.query(Refund).filter(
        Refund.hospital_id == hospital_id,
        Refund.status == "completed",
        _paid_on >= day_start, _paid_on < day_end
    ).all()
    refunds_by_channel = {}
    for r in day_refunds:
        refunds_by_channel[r.channel] = round(refunds_by_channel.get(r.channel, 0) + (r.amount or 0), 2)
    total_cash_refunds = refunds_by_channel.get("cash", 0.0)

    system_totals = {mode: round(sum(cats.values()), 2) for mode, cats in by_mode.items()}
    for ch in ("cash", "card", "upi"):
        system_totals[ch] = round(system_totals.get(ch, 0) - refunds_by_channel.get(ch, 0), 2)

    existing_close = db.query(DayEndClose).filter(
        DayEndClose.hospital_id == hospital_id, DayEndClose.close_date == target_date
    ).first()

    _money = collected_summary(db, hospital_id, day_start, day_end)

    return {
        "date": target_date.isoformat(),
        "collected_net": _money["net"],   # by payment date, net of refunds and waivers
        "waivers": _money["waivers"],
        "billed": billed_total(db, hospital_id, day_start, day_end),   # invoices dated this day
        "by_mode": by_mode,
        "cash_refunds": total_cash_refunds,
        "refunds_by_channel": refunds_by_channel,
        "system_totals": system_totals,
        "already_closed": bool(existing_close),
        "auto_closed": bool(existing_close and existing_close.auto_closed),
        "close": ({
            "counted_cash": None if existing_close.auto_closed else existing_close.counted_cash,
            "counted_card": None if existing_close.auto_closed else existing_close.counted_card,
            "counted_upi": None if existing_close.auto_closed else existing_close.counted_upi,
            "notes": existing_close.notes, "closed_at": existing_close.closed_at.isoformat() if existing_close.closed_at else None,
        } if existing_close else None),
    }

