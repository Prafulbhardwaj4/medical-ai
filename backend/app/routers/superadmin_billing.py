# Super admin: company details + the GST switch, and our own subscription bills (Bill of Supply / Tax Invoice / Credit Note).
# A document is frozen text; Export builds the PDF in memory and streams it. Void = credit note. Nothing is deleted.
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.company import SubscriptionDocument
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.subscription_payment import SubscriptionPayment
from app.services import subscription_billing as sb
from app.utils.audit import log_action
from app.utils.pdf_response import pdf_response
from app.utils.rate_limit import limiter
from app.utils.roles import require_super_admin

router = APIRouter(prefix="/admin/sa/billing", tags=["superadmin-billing"])


class CompanySettingsIn(BaseModel):
    company_name: Optional[str] = Field(None, max_length=200)
    company_address: Optional[str] = Field(None, max_length=500)
    company_state: Optional[str] = Field(None, max_length=80)
    company_pan: Optional[str] = Field(None, max_length=10)
    company_email: Optional[str] = Field(None, max_length=200)
    company_phone: Optional[str] = Field(None, max_length=30)
    gst_registered: Optional[bool] = None
    gstin: Optional[str] = Field(None, max_length=15)
    gst_rate: Optional[float] = None
    sac_code: Optional[str] = Field(None, max_length=10)
    doc_prefix: Optional[str] = Field(None, max_length=3)


class VoidIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


def _settings_view(s: dict) -> dict:
    out = dict(s)
    out["gst_registered"] = sb.is_gst_registered(s)
    out["gst_rate"] = float(s["gst_rate"])
    out["next_document_type"] = "tax_invoice" if out["gst_registered"] else "bill_of_supply"
    return out


def _doc_row(d: SubscriptionDocument) -> dict:
    return {"id": d.id, "hospital_id": d.hospital_id, "payment_id": d.payment_id, "kind": d.doc_kind, "number": d.number,
            "financial_year": d.financial_year, "issued_on": d.issued_on.isoformat(), "taxable_value": d.taxable_value,
            "tax_total": d.tax_total, "total": d.total, "status": d.status, "against_id": d.against_id, "void_reason": d.void_reason}


@router.get("/company-settings")
def read_company_settings(db: Session = Depends(get_db), current_doctor: Doctor = Depends(require_super_admin)):
    return _settings_view(sb.get_company_settings(db))


@router.put("/company-settings")
@limiter.limit("20/minute")
def write_company_settings(request: Request, body: CompanySettingsIn, db: Session = Depends(get_db),
                           current_doctor: Doctor = Depends(require_super_admin)):
    values = {k: v for k, v in body.model_dump().items() if v is not None}
    if "gst_registered" in values:
        values["gst_registered"] = "true" if values["gst_registered"] else "false"
    return _settings_view(sb.save_company_settings(db, values, current_doctor))


@router.get("/hospital/{hospital_id}/documents")
def list_documents(hospital_id: int, db: Session = Depends(get_db), current_doctor: Doctor = Depends(require_super_admin)):
    if not db.query(Hospital.id).filter(Hospital.id == hospital_id).first():
        raise HTTPException(status_code=404, detail="Hospital not found")
    rows = db.query(SubscriptionDocument).filter(SubscriptionDocument.hospital_id == hospital_id) \
        .order_by(SubscriptionDocument.issued_on.desc(), SubscriptionDocument.id.desc()).all()
    return [_doc_row(d) for d in rows]


@router.post("/payments/{payment_id}/document")
def issue_document(payment_id: int, db: Session = Depends(get_db), current_doctor: Doctor = Depends(require_super_admin)):
    """Issues the bill for a recorded payment (does nothing new if it already has one)."""
    payment = db.query(SubscriptionPayment).filter(SubscriptionPayment.id == payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    doc = sb.issue_for_payment(db, payment, current_doctor)
    db.commit()
    return _doc_row(doc)


@router.get("/documents/{document_id}/export")
@limiter.limit("60/minute")
def export_document(request: Request, document_id: int, db: Session = Depends(get_db), current_doctor: Doctor = Depends(require_super_admin)):
    doc = db.query(SubscriptionDocument).filter(SubscriptionDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    log_action(db, current_doctor, "subscription_document_exported", "subscription_document", doc.id, doc.number, hospital_id=doc.hospital_id)
    return pdf_response(sb.render_pdf(doc), f"{doc.number.replace('/', '-')}.pdf")


@router.post("/documents/{document_id}/void")
def void_document(document_id: int, body: VoidIn, db: Session = Depends(get_db), current_doctor: Doctor = Depends(require_super_admin)):
    doc = db.query(SubscriptionDocument).filter(SubscriptionDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    note = sb.void_document(db, doc, body.reason, current_doctor)
    db.commit()
    return {"voided": _doc_row(doc), "credit_note": _doc_row(note)}