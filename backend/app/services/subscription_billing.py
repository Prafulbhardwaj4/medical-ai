"""Our own bills to hospitals.

Our company is NOT GST-registered, so by default a subscription document is a BILL OF SUPPLY: our name, address, PAN,
no GSTIN, no tax, and the line "Supplier is not registered under GST". When the company setting "GST registered" is
switched on (with a valid GSTIN), NEW documents become TAX INVOICES (HSN/SAC, CGST+SGST or IGST, tax shown).
Documents already issued never change. Each is frozen TEXT; the PDF is built in memory when exported.
Void = a credit note, never a delete."""
import json
import re

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.company import CompanySequence, CompanySetting, SubscriptionDocument
from app.models.hospital import Hospital
from app.models.plan import FacilityLimit, Plan
from app.models.subscription_payment import SubscriptionPayment
from app.utils.audit import stage_action
from app.utils.gst_states import GSTIN_RE, PAN_RE, place_label, state_code, state_name
from app.utils.receipts import _financial_year_label
from app.utils.timezone import now_ist_naive

NOT_REGISTERED_LINE = "Supplier is not registered under GST"

DEFAULTS = {
    "company_name": "", "company_address": "", "company_state": "", "company_pan": "",
    "company_email": "", "company_phone": "",
    "gst_registered": "false", "gstin": "", "gst_rate": "18", "sac_code": "997331",
    "doc_prefix": "SK",
}
KIND_LETTER = {"bill_of_supply": "B", "tax_invoice": "I", "credit_note": "C"}
SEQ_TYPE = {"bill_of_supply": "sub_bos", "tax_invoice": "sub_inv", "credit_note": "sub_cn"}
TITLES = {"bill_of_supply": "Bill of Supply", "tax_invoice": "Tax Invoice", "credit_note": "Credit Note"}


# ---------------- company settings ----------------
def get_company_settings(db: Session) -> dict:
    out = dict(DEFAULTS)
    for row in db.query(CompanySetting).all():
        if row.key in out and row.value is not None:
            out[row.key] = row.value
    return out


def is_gst_registered(s: dict) -> bool:
    return str(s.get("gst_registered", "")).lower() == "true" and bool(GSTIN_RE.match((s.get("gstin") or "").upper()))


def save_company_settings(db: Session, values: dict, actor) -> dict:
    """Validates and saves. Turning GST on needs a valid GSTIN; the company state is then taken from it."""
    s = get_company_settings(db)
    for k, v in values.items():
        if k not in DEFAULTS:
            raise HTTPException(status_code=400, detail=f"Unknown setting: {k}")
        s[k] = "" if v is None else str(v).strip()
    s["company_pan"] = s["company_pan"].upper()
    s["gstin"] = s["gstin"].upper()
    s["gst_registered"] = "true" if str(s["gst_registered"]).lower() in ("true", "1", "yes", "on") else "false"
    s["doc_prefix"] = re.sub(r"[^A-Za-z0-9]", "", s["doc_prefix"]).upper()
    if not 1 <= len(s["doc_prefix"]) <= 3:
        raise HTTPException(status_code=400, detail="Document prefix must be 1 to 3 letters or digits.")
    if s["company_pan"] and not PAN_RE.match(s["company_pan"]):
        raise HTTPException(status_code=400, detail="PAN must look like ABCDE1234F.")
    try:
        rate = float(s["gst_rate"])
    except ValueError:
        raise HTTPException(status_code=400, detail="GST rate must be a number.")
    if not 0 < rate <= 40:
        raise HTTPException(status_code=400, detail="GST rate must be between 0 and 40.")
    s["gst_rate"] = f"{rate:g}"
    if s["company_state"] and not state_code(s["company_state"]):
        raise HTTPException(status_code=400, detail="Company state is not a known Indian state or UT.")
    if s["gst_registered"] == "true":
        if not GSTIN_RE.match(s["gstin"]):
            raise HTTPException(status_code=400, detail="Enter a valid 15-character GSTIN before switching GST on.")
        if s["company_pan"] and s["gstin"][2:12] != s["company_pan"]:
            raise HTTPException(status_code=400, detail="The GSTIN does not contain the company PAN.")
        s["company_state"] = state_name(s["gstin"][:2]) or s["company_state"]
        if not s["sac_code"]:
            raise HTTPException(status_code=400, detail="SAC code is needed for a tax invoice.")
    before = get_company_settings(db)
    for k, v in s.items():
        row = db.query(CompanySetting).filter(CompanySetting.key == k).first()
        if row is None:
            db.add(CompanySetting(key=k, value=v, updated_by=actor.id if actor else None))
        elif row.value != v:
            row.value, row.updated_by = v, actor.id if actor else None
    changed = [k for k in s if before.get(k) != s[k]]
    if changed:
        stage_action(db, actor, "company_settings_changed", "company_settings", None, "Company settings",
                     f"Changed: {', '.join(changed)}" + (f"; GST registered -> {s['gst_registered']}" if "gst_registered" in changed else ""))
    db.commit()
    return s


# ---------------- numbering ----------------
def _next_company_number(db: Session, seq_type: str, fy: str) -> int:
    def locked():
        return db.query(CompanySequence).filter(CompanySequence.sequence_type == seq_type,
                                                CompanySequence.financial_year == fy).with_for_update().first()
    seq = locked()
    if not seq:
        seq = CompanySequence(sequence_type=seq_type, financial_year=fy, last_number=0)
        db.add(seq)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            seq = locked()
    seq.last_number += 1
    db.flush()
    return seq.last_number


def _number(prefix: str, kind: str, fy: str, n: int) -> str:
    """e.g. SKB/26-27/0001. 16 characters at most (the GST limit for an invoice number)."""
    return f"{prefix}{KIND_LETTER[kind]}/{fy[2:4]}-{fy[-2:]}/{n:04d}"


# ---------------- issuing ----------------
def _supplier(s: dict, registered: bool) -> dict:
    return {
        "name": s["company_name"], "address": s["company_address"], "state": s["company_state"],
        "state_code": (s["gstin"][:2] if registered else state_code(s["company_state"])), "pan": s["company_pan"],
        "gstin": s["gstin"] if registered else None, "email": s["company_email"], "phone": s["company_phone"],
    }


def _require_company_details(s: dict):
    missing = [label for key, label in (("company_name", "company name"), ("company_address", "address"), ("company_pan", "PAN")) if not s[key]]
    if missing:
        raise HTTPException(status_code=400, detail="Fill in the company " + ", ".join(missing) + " in Company settings before issuing a bill.")


def issue_for_payment(db: Session, payment: SubscriptionPayment, actor=None) -> SubscriptionDocument:
    """One document per payment (idempotent). Call it right after the Create-hospital or Renew payment is recorded.
    Uses the plan, doctor count, year number and term already stored on the payment. Commits nothing."""
    existing = db.query(SubscriptionDocument).filter(SubscriptionDocument.payment_id == payment.id,
                                                     SubscriptionDocument.doc_kind != "credit_note").first()
    if existing:
        return existing
    s = get_company_settings(db)
    _require_company_details(s)
    hospital = db.query(Hospital).filter(Hospital.id == payment.hospital_id).first()
    plan = db.query(Plan).filter(Plan.id == payment.plan_id).first()
    lim = db.query(FacilityLimit).filter(FacilityLimit.facility_type == hospital.facility_type).first()
    registered = is_gst_registered(s)
    kind = "tax_invoice" if registered else "bill_of_supply"
    now = now_ist_naive()
    fy = _financial_year_label(now)

    taxable = round(float(payment.amount), 2)
    tax = {"rate": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total": 0.0}
    rec_code = state_code(hospital.state)
    sup_code = s["gstin"][:2] if registered else state_code(s["company_state"])
    if registered:
        rate = float(s["gst_rate"])
        # No recipient state on file = treat as the supplier's own state (the rule for a recipient without an address).
        if rec_code is None or rec_code == sup_code:
            half = round(taxable * rate / 200, 2)
            tax.update(rate=rate, cgst=half, sgst=half, total=round(half * 2, 2))
        else:
            igst = round(taxable * rate / 100, 2)
            tax.update(rate=rate, igst=igst, total=igst)
    total = round(taxable + tax["total"], 2)

    n = _next_company_number(db, SEQ_TYPE[kind], fy)
    number = _number(s["doc_prefix"], kind, fy, n)
    term = f"{payment.period_start:%d %b %Y} to {payment.period_end:%d %b %Y}"
    from app.services.pdf_service import amount_to_words_inr
    snap = {
        "version": 1, "kind": kind, "title": TITLES[kind], "number": number, "financial_year": fy,
        "issued_on": now.isoformat(),
        "supplier": _supplier(s, registered),
        "recipient": {"name": hospital.name, "address": hospital.address, "city": hospital.city, "state": hospital.state,
                      "state_code": rec_code, "gstin": hospital.gstin or None},
        "place_of_supply": place_label(hospital.state) if hospital.state else place_label(s["company_state"]),
        "line": {
            "description": f"ScribeKare subscription - {plan.name} ({lim.label if lim else hospital.facility_type})",
            "plan": plan.name, "facility": lim.label if lim else hospital.facility_type, "doctors": payment.doctors,
            "year_number": payment.year_number, "term": term,
            "period_start": payment.period_start.isoformat(), "period_end": payment.period_end.isoformat(),
            "sac": s["sac_code"] if registered else None, "quantity": 1,
        },
        "taxable_value": taxable, "tax": tax, "total": total, "amount_in_words": amount_to_words_inr(total),
        "payment": {"mode": payment.payment_mode, "reference": payment.payment_reference,
                    "paid_on": payment.paid_on.isoformat() if payment.paid_on else None},
        "prices_note": "Prices are per year, excluding GST.",
        "notes": [] if registered else [NOT_REGISTERED_LINE, "No GST is charged on this bill of supply."],
    }
    doc = SubscriptionDocument(
        hospital_id=hospital.id, payment_id=payment.id, doc_kind=kind, number=number, financial_year=fy,
        issued_on=now, taxable_value=taxable, tax_total=tax["total"], total=total, snapshot=json.dumps(snap),
        created_by=actor.id if actor else None)
    db.add(doc)
    payment.gst_amount = tax["total"]
    db.flush()
    stage_action(db, actor, "subscription_document_issued", "subscription_document", doc.id, number,
                 f"{TITLES[kind]} for {hospital.name}, total Rs.{total:.2f}", hospital_id=hospital.id)
    return doc


def void_document(db: Session, doc: SubscriptionDocument, reason: str, actor=None) -> SubscriptionDocument:
    """Cancels a bill by issuing a credit note against it. The original stays, marked void. Commits nothing."""
    reason = (reason or "").strip()
    if not reason:
        raise HTTPException(status_code=400, detail="Give a reason for voiding this bill.")
    if doc.doc_kind == "credit_note":
        raise HTTPException(status_code=400, detail="A credit note cannot be voided.")
    if doc.status == "void":
        raise HTTPException(status_code=400, detail="This bill is already void.")
    s = get_company_settings(db)
    orig = json.loads(doc.snapshot)
    now = now_ist_naive()
    fy = _financial_year_label(now)
    number = _number(s["doc_prefix"], "credit_note", fy, _next_company_number(db, SEQ_TYPE["credit_note"], fy))
    snap = dict(orig)
    snap.update(kind="credit_note", title=TITLES["credit_note"], number=number, financial_year=fy, issued_on=now.isoformat(),
                original={"number": doc.number, "issued_on": doc.issued_on.isoformat(), "kind": doc.doc_kind},
                reason=reason, notes=list(orig.get("notes", [])))
    note = SubscriptionDocument(
        hospital_id=doc.hospital_id, payment_id=doc.payment_id, doc_kind="credit_note", number=number, financial_year=fy,
        issued_on=now, taxable_value=doc.taxable_value, tax_total=doc.tax_total, total=doc.total, against_id=doc.id,
        snapshot=json.dumps(snap), created_by=actor.id if actor else None)
    db.add(note)
    doc.status, doc.void_reason = "void", reason
    db.flush()
    stage_action(db, actor, "subscription_document_voided", "subscription_document", doc.id, doc.number,
                 f"Credit note {number}. Reason: {reason}", hospital_id=doc.hospital_id)
    return note


def render_pdf(doc: SubscriptionDocument) -> bytes:
    from app.services.subscription_pdf import build_subscription_pdf
    return build_subscription_pdf(json.loads(doc.snapshot))