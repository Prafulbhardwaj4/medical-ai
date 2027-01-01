"""Counter sales at a standalone pharmacy. A pharmacy only ever reads its own bills."""
import json
from typing import List, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.hospital import Hospital
from app.models.hospital_medicine import HospitalMedicine
from app.models.invoice import Invoice
from app.models.patient import Patient
from app.models.pharmacy import PharmacyProfile, PharmacyVisit
from app.models.portal import PatientProfileLink
from app.routers.patients import generate_patient_uid, generate_url_token
from app.services.pdf_service import generate_invoice_pdf
from app.services.pharmacy_lifecycle import require_pharmacy_open
from app.services.whatsapp_flows import ensure_patient_portal_account
from app.utils.audit import log_action
from app.utils.gst import apply_gst
from app.utils.inventory import deduct_stock_fefo, line_total, sellable_stock
from app.utils.notify import sync_stock_notifications
from app.utils.pdf_response import pdf_response
from app.utils.phone import normalize_phone
from app.utils.receipts import generate_verify_hash, next_receipt_number
from app.utils.roles import require_roles
from app.utils.text_safety import SafeTextModel
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/pharmacy-billing", tags=["pharmacy-billing"],
                   dependencies=[Depends(require_pharmacy_open)])
staff = require_roles("admin", "pharmacy")


class ItemIn(SafeTextModel):
    medicine_id: int
    quantity: int = Field(gt=0, le=10000)


class SaleIn(SafeTextModel):
    patient_name: str = Field(min_length=2, max_length=100)
    mobile: str = Field(max_length=20)
    notice_shown: bool
    payment_method: Literal["cash", "card", "upi"]
    items: List[ItemIn] = Field(min_length=1, max_length=50)


def _pharmacy(db, user) -> Hospital:
    if not db.query(PharmacyProfile.id).filter(PharmacyProfile.hospital_id == user.hospital_id).first():
        raise HTTPException(status_code=404, detail="Not found")
    return db.get(Hospital, user.hospital_id)


def _patient(db, shop, user, name, phone) -> Patient:
    """This pharmacy's record for this person, linked to the one portal account for the phone."""
    same = name.casefold()
    rows = db.query(Patient).filter(Patient.hospital_id == shop.id, Patient.phone == phone,
                                    Patient.is_active == True).all()  # noqa: E712
    patient = next((p for p in rows if p.name.casefold() == same), None)
    if patient:
        return patient
    patient = Patient(name=name, phone=phone, age=0, gender="", hospital_id=shop.id, created_by=user.id,
                      patient_uid=generate_patient_uid(db, shop.id, shop.hospital_code),
                      url_token=generate_url_token(db))
    db.add(patient)
    db.flush()
    account = ensure_patient_portal_account(db, patient, created_by=user.id)
    links = db.query(PatientProfileLink).filter(PatientProfileLink.account_id == account.id).all()
    # A different name on a number already in use waits for the patient to confirm who it is
    match = next((x for x in links if x.patient and x.patient.name.casefold() == same), None)
    relation = match.relation if match else ("pending_confirmation" if links else "self")
    db.add(PatientProfileLink(account_id=account.id, patient_id=patient.id, relation=relation,
                              linked_at=now_ist_naive()))
    return patient


@router.post("/sales", status_code=201)
def create_sale(body: SaleIn, user=Depends(staff), db: Session = Depends(get_db)):
    shop = _pharmacy(db, user)
    name, phone = " ".join(body.patient_name.split()), normalize_phone(body.mobile)
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="name_required")
    if len(phone) != 10 or phone[0] not in "6789":
        raise HTTPException(status_code=400, detail="mobile_invalid")
    if not body.notice_shown:
        raise HTTPException(status_code=400, detail="notice_required")

    wanted = {}
    for i in body.items:
        wanted[i.medicine_id] = wanted.get(i.medicine_id, 0) + i.quantity
    lines, items = [], []
    for med_id in sorted(wanted):  # fixed lock order, so two counters cannot deadlock
        m = db.query(HospitalMedicine).filter(
            HospitalMedicine.id == med_id, HospitalMedicine.hospital_id == shop.id,
            HospitalMedicine.is_active == True).with_for_update().first()  # noqa: E712
        if not m or m.price is None:
            raise HTTPException(status_code=404, detail="medicine_not_found")
        if m.schedule in ("h1", "x"):
            raise HTTPException(status_code=400, detail="schedule_register_required")
        qty = wanted[med_id]
        if m.billing_mode == "per_pack" and (m.pack_size or 1) > 1:
            qty = -(-qty // m.pack_size) * m.pack_size
        have = sellable_stock(db, m)
        if have is not None and have < qty:
            raise HTTPException(status_code=400, detail="out_of_stock")
        lines.append((m.id, qty))
        items.append({"type": "medicine", "medicine_id": m.id, "name": m.brand_name or m.generic_name, "qty": qty,
                      "unit_price": m.price, "line_total": line_total(m.price, qty),
                      "_medicine_gst_percent": m.gst_percent, "_medicine_hsn_code": m.hsn_code})

    patient = _patient(db, shop, user, name, phone)
    receipt = next_receipt_number(db, shop)
    for med_id, qty in lines:
        deduct_stock_fefo(db, med_id, qty)
    items, subtotal, gst_total, grand_total = apply_gst(items, shop)
    invoice = Invoice(patient_id=patient.id, hospital_id=shop.id, items_json=json.dumps(items),
                      subtotal=subtotal, gst_total=gst_total, grand_total=grand_total,
                      generated_by=user.id, generated_from=user.role.value, receipt_number=receipt,
                      payment_method=body.payment_method, amount_collected=grand_total,
                      place_of_supply=shop.state)
    db.add(invoice)
    db.flush()
    invoice.verify_hash = generate_verify_hash(invoice.id, shop.id)
    db.add(PharmacyVisit(hospital_id=shop.id, patient_id=patient.id, invoice_id=invoice.id))
    db.commit()
    sync_stock_notifications(db, shop.id)
    log_action(db, user, action="pharmacy_counter_sale", target_type="invoice", target_id=invoice.id,
               target_label=receipt, hospital_id=shop.id)
    return {"invoice_id": invoice.id, "receipt_number": receipt, "grand_total": grand_total}


def _own(db, shop_id):
    return db.query(Invoice, Patient).join(PharmacyVisit, PharmacyVisit.invoice_id == Invoice.id) \
        .join(Patient, Patient.id == Invoice.patient_id).filter(PharmacyVisit.hospital_id == shop_id)


@router.get("/sales")
def list_sales(user=Depends(staff), db: Session = Depends(get_db)):
    shop = _pharmacy(db, user)
    return [{"invoice_id": i.id, "receipt_number": i.receipt_number, "patient_name": p.name,
             "grand_total": i.grand_total, "date": i.generated_at}
            for i, p in _own(db, shop.id).order_by(Invoice.id.desc()).limit(100)]


@router.get("/sales/{invoice_id}/pdf")
def sale_pdf(invoice_id: int, user=Depends(staff), db: Session = Depends(get_db)):
    shop = _pharmacy(db, user)
    row = _own(db, shop.id).filter(Invoice.id == invoice_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")
    i, p = row
    path = generate_invoice_pdf(i.id, shop, json.loads(i.items_json), i.grand_total, p,
                                receipt_number=i.receipt_number, place_of_supply=i.place_of_supply,
                                subtotal=i.subtotal, gst_total=i.gst_total, verify_hash=i.verify_hash)
    return pdf_response(path, f"invoice_{i.receipt_number}.pdf")