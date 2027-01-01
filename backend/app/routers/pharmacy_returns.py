"""Pharmacy returns. Customer returns never go back to saleable stock."""
import json
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.credit_debit_note import CreditDebitNote
from app.models.hospital_medicine import HospitalMedicine
from app.models.invoice import Invoice
from app.models.medicine_batch import MedicineBatch
from app.models.pharmacy import DestructionRecord, PharmacyVisit, StockReturn
from app.models.refund import Refund
from app.routers.pharmacy_billing import _pharmacy, staff
from app.services.pharmacy_lifecycle import require_pharmacy_open
from app.utils.audit import log_action
from app.utils.notify import sync_stock_notifications
from app.utils.receipts import next_note_number
from app.utils.text_safety import SafeTextModel
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/pharmacy-returns", tags=["pharmacy-returns"],
                   dependencies=[Depends(require_pharmacy_open)])


class ReturnIn(SafeTextModel):
    return_type: Literal["customer_return", "dispensing_error", "wholesaler_return"]
    reason: str = Field(min_length=3, max_length=300)
    medicine_id: int
    quantity: int = Field(gt=0, le=100000)
    invoice_id: Optional[int] = None
    refund_channel: Optional[Literal["cash", "card", "upi"]] = None  # None = no refund
    batch_id: Optional[int] = None
    supplier_credit_note_no: str = Field(default="", max_length=60)


def _sold(db, shop_id, invoice_id):
    """This pharmacy's bill, and for each medicine: name, units sold, money paid."""
    inv = db.query(Invoice).join(PharmacyVisit, PharmacyVisit.invoice_id == Invoice.id).filter(
        PharmacyVisit.hospital_id == shop_id, Invoice.id == invoice_id).with_for_update().first()
    if not inv:
        raise HTTPException(status_code=404, detail="bill_not_found")
    lines = {}
    for i in json.loads(inv.items_json):
        if i.get("medicine_id"):
            lines[i["medicine_id"]] = (i["name"], i["qty"], i.get("total_with_tax", i["line_total"]))
    return inv, lines


def _returned(db, invoice_id, medicine_id):
    return sum(q for (q,) in db.query(StockReturn.quantity).filter(
        StockReturn.invoice_id == invoice_id, StockReturn.medicine_id == medicine_id))


@router.get("/bill/{invoice_id}")
def bill_lines(invoice_id: int, user=Depends(staff), db: Session = Depends(get_db)):
    _, lines = _sold(db, _pharmacy(db, user).id, invoice_id)
    return [{"medicine_id": m, "name": name, "returnable": qty - _returned(db, invoice_id, m)}
            for m, (name, qty, _) in lines.items()]


@router.get("/batches/{medicine_id}")
def batches(medicine_id: int, user=Depends(staff), db: Session = Depends(get_db)):
    shop = _pharmacy(db, user)
    rows = db.query(MedicineBatch).filter(MedicineBatch.medicine_id == medicine_id,
                                          MedicineBatch.hospital_id == shop.id, MedicineBatch.quantity > 0)
    return [{"id": b.id, "batch_number": b.batch_number, "quantity": b.quantity, "expiry_date": b.expiry_date}
            for b in rows.order_by(MedicineBatch.expiry_date)]


@router.post("", status_code=201)
def create_return(body: ReturnIn, user=Depends(staff), db: Session = Depends(get_db)):
    shop = _pharmacy(db, user)
    reason = body.reason.strip()
    if len(reason) < 3:
        raise HTTPException(status_code=400, detail="reason_required")
    med = db.query(HospitalMedicine).filter(
        HospitalMedicine.id == body.medicine_id, HospitalMedicine.hospital_id == shop.id).with_for_update().first()
    if not med:
        raise HTTPException(status_code=404, detail="medicine_not_found")
    row = StockReturn(hospital_id=shop.id, return_type=body.return_type, reason=reason, medicine_id=med.id,
                      quantity=body.quantity, created_by=user.id)

    if body.return_type == "wholesaler_return":
        number = body.supplier_credit_note_no.strip()
        if not number:
            raise HTTPException(status_code=400, detail="credit_note_required")
        in_batches = db.query(MedicineBatch).filter(MedicineBatch.medicine_id == med.id, MedicineBatch.quantity > 0)
        if body.batch_id:
            batch = in_batches.filter(MedicineBatch.id == body.batch_id).with_for_update().first()
            if not batch:
                raise HTTPException(status_code=404, detail="batch_not_found")
            available = batch.quantity
        else:
            batch = None  # only stock that has no batch record
            available = (med.stock_quantity or 0) - sum(b.quantity for b in in_batches)
        if body.quantity > available:
            raise HTTPException(status_code=400, detail="too_many" if batch else "batch_required")
        if batch:
            batch.quantity -= body.quantity
            row.batch_id, row.batch_number = batch.id, batch.batch_number
        med.stock_quantity = max((med.stock_quantity or 0) - body.quantity, 0)
        row.supplier_credit_note_no = number
        db.add(row)
    else:
        inv, lines = _sold(db, shop.id, body.invoice_id)
        if med.id not in lines:
            raise HTTPException(status_code=400, detail="not_on_bill")
        _, sold, paid = lines[med.id]
        if body.quantity > sold - _returned(db, inv.id, med.id):
            raise HTTPException(status_code=400, detail="too_many")
        row.invoice_id = inv.id
        if body.refund_channel:
            amount = round(paid * body.quantity / sold, 2)
            refund = Refund(patient_id=inv.patient_id, hospital_id=shop.id, source_type="other", source_id=inv.id,
                            amount=amount, channel=body.refund_channel, status="completed",
                            reason=f"Pharmacy return: {reason}", processed_by=user.id)
            db.add(refund)
            db.flush()
            note = CreditDebitNote(hospital_id=shop.id, invoice_id=inv.id, patient_id=inv.patient_id,
                                   note_type="credit", note_number=next_note_number(db, shop, "credit"),
                                   invoice_number=inv.receipt_number, invoice_date=inv.generated_at,
                                   amount=amount, reason=reason, refund_id=refund.id, created_by=user.id)
            db.add(note)
            db.flush()
            row.refund_id, row.credit_note_id = refund.id, note.id
        db.add(row)
        db.flush()
        db.add(DestructionRecord(hospital_id=shop.id, stock_return_id=row.id,
                                 medicine_name=med.brand_name or med.generic_name))
    db.commit()
    sync_stock_notifications(db, shop.id)
    log_action(db, user, action=body.return_type, target_type="pharmacy_return", target_id=row.id,
               target_label=f"{med.generic_name} x{row.quantity}", details=reason, hospital_id=shop.id)
    return {"id": row.id, "refunded": bool(row.refund_id)}


@router.get("/register")
def register(user=Depends(staff), db: Session = Depends(get_db)):
    shop = _pharmacy(db, user)
    month = now_ist_naive().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    errors = db.query(StockReturn.id).filter(StockReturn.hospital_id == shop.id,
                                             StockReturn.return_type == "dispensing_error",
                                             StockReturn.created_at >= month).count()
    rows = db.query(DestructionRecord, StockReturn).join(StockReturn, StockReturn.id == DestructionRecord.stock_return_id) \
        .filter(DestructionRecord.hospital_id == shop.id).order_by(DestructionRecord.id.desc()).limit(500)
    return {"errors_this_month": errors, "rows": [
        {"id": d.id, "medicine": d.medicine_name, "quantity": r.quantity, "type": r.return_type, "reason": r.reason,
         "quarantined_at": d.quarantined_at, "destroyed_on": d.destroyed_on, "witness": d.witness_name,
         "notes": d.notes} for d, r in rows]}


class DestroyIn(SafeTextModel):
    destroyed_on: date
    witness_name: str = Field(min_length=2, max_length=100)
    notes: str = Field(default="", max_length=300)


@router.patch("/register/{record_id}")
def destroy(record_id: int, body: DestroyIn, user=Depends(staff), db: Session = Depends(get_db)):
    shop = _pharmacy(db, user)
    d = db.query(DestructionRecord).filter(DestructionRecord.id == record_id,
                                           DestructionRecord.hospital_id == shop.id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Not found")
    if d.destroyed_on:
        raise HTTPException(status_code=400, detail="already_destroyed")
    if not d.quarantined_at.date() <= body.destroyed_on <= now_ist_naive().date():
        raise HTTPException(status_code=400, detail="bad_date")
    d.destroyed_on, d.witness_name = body.destroyed_on, body.witness_name.strip()
    d.notes, d.destroyed_by = body.notes.strip() or None, user.id
    db.commit()
    return {"id": d.id}