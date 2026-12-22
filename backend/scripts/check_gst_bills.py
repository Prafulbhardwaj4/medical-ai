"""Step 6 check (standalone, in memory): Bill of Supply, the GST-registered switch, numbering, credit-note void,
PDF built in memory, and the never-delete / edits-are-logged guards."""
import io, json, os, sys, importlib, pkgutil
from datetime import timedelta

os.environ["DATABASE_URL"] = "sqlite://"
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SECRET_KEY", "check-gst-bills-secret-key-0123456789abcdef")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.models as pkg
for m in pkgutil.iter_modules(pkg.__path__):
    importlib.import_module(f"app.models.{m.name}")
import pdfplumber
from fastapi import HTTPException
from app.database import Base, engine, SessionLocal
from app.models.audit_log import AuditLog
from app.models.company import SubscriptionDocument
from app.models.doctor import Doctor, UserRole
from app.models.hospital import Hospital
from app.models.invoice import Invoice
from app.models.plan import Plan
from app.models.subscription_payment import SubscriptionPayment
from app.services import subscription_billing as sb
from app.utils.gst import apply_gst
from app.utils.immutability import RetentionError, allow_hard_delete
from app.utils.plan_seed import seed_plans
from app.utils.receipts import _financial_year_label
from app.utils.timezone import now_ist_naive

Base.metadata.create_all(bind=engine)
db = SessionLocal()
seed_plans(db)
now = now_ist_naive()
fy = _financial_year_label(now)
yy = f"{fy[2:4]}-{fy[-2:]}"

admin = Doctor(name="Root", title="Mr", email="root@x.test", phone="9999999999", specialization="", clinic_name="SK",
               hashed_password="x", role=UserRole.super_admin)
db.add(admin); db.commit()


def hospital(name, state, gstin=None):
    n = db.query(Hospital).count() + 1
    h = Hospital(name=name, hospital_code=f"H{n}", facility_type="clinic", state=state, city="X", address="1 Main Rd", gstin=gstin,
                 plan_id=db.query(Plan).filter_by(facility_type="clinic", code="basic").one().id, doctors_allowed=1)
    db.add(h); db.commit(); return h


def payment(h, amount=18999.0):
    p = SubscriptionPayment(hospital_id=h.id, plan_id=h.plan_id, doctors=1, year_number=1, amount=amount, payment_mode="bank_transfer",
                            payment_reference="UTR123", paid_on=now, period_start=now, period_end=now + timedelta(days=365))
    db.add(p); db.commit(); return p


def text_of(pdf_bytes):
    assert pdf_bytes[:4] == b"%PDF"
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        return "\n".join(pg.extract_text() or "" for pg in pdf.pages)


def fails(fn, code=400):
    try:
        fn()
    except HTTPException as e:
        assert e.status_code == code and e.detail, e.status_code
        return True
    return False


h1 = hospital("Alpha Clinic", "Haryana")
p1 = payment(h1)
# company details are required before any bill is issued
assert fails(lambda: sb.issue_for_payment(db, p1, admin))
sb.save_company_settings(db, {"company_name": "ScribeKare", "company_address": "12 Tech Park, Ambala, Haryana 134003",
                              "company_state": "Haryana", "company_pan": "ABCDE1234F", "company_email": "billing@scribekare.test"}, admin)

# 1. Not registered -> Bill of Supply
d1 = sb.issue_for_payment(db, p1, admin); db.commit()
assert d1.doc_kind == "bill_of_supply" and d1.number == f"SKB/{yy}/0001" and len(d1.number) <= 16, d1.number
s1 = json.loads(d1.snapshot)
assert s1["supplier"]["gstin"] is None and s1["tax"]["total"] == 0 and d1.total == 18999.0
assert sb.NOT_REGISTERED_LINE in s1["notes"]
assert sb.issue_for_payment(db, p1, admin).id == d1.id                      # one bill per payment
t1 = text_of(sb.render_pdf(d1))
assert "BILL OF SUPPLY" in t1 and sb.NOT_REGISTERED_LINE in t1 and "ABCDE1234F" in t1 and "GSTIN" not in t1 and "CGST" not in t1
d1b = sb.issue_for_payment(db, payment(hospital("Beta Clinic", "Haryana")), admin); db.commit()
assert d1b.number == f"SKB/{yy}/0002"                                         # sequential per financial year

# 2. GST switch: needs a valid GSTIN, PAN must match
assert fails(lambda: sb.save_company_settings(db, {"gst_registered": "true", "gstin": "BAD"}, admin))
assert fails(lambda: sb.save_company_settings(db, {"gst_registered": "true", "gstin": "06ZZZZZ9999Z1Z5"}, admin))
sb.save_company_settings(db, {"gst_registered": "true", "gstin": "06ABCDE1234F1Z5"}, admin)
assert sb.is_gst_registered(sb.get_company_settings(db))

# 3. New documents become tax invoices; old ones stay bills
d2 = sb.issue_for_payment(db, payment(hospital("Gamma Clinic", "Haryana")), admin); db.commit()
s2 = json.loads(d2.snapshot)
assert d2.doc_kind == "tax_invoice" and d2.number == f"SKI/{yy}/0001"
assert s2["tax"]["cgst"] == s2["tax"]["sgst"] == 1709.91 and s2["tax"]["igst"] == 0 and d2.total == 18999 + 3419.82
assert s2["supplier"]["gstin"] == "06ABCDE1234F1Z5" and s2["line"]["sac"] == "997331" and not s2["notes"]
t2 = text_of(sb.render_pdf(d2))
assert "TAX INVOICE" in t2 and "CGST" in t2 and "SGST" in t2 and "06ABCDE1234F1Z5" in t2 and "SAC" in t2 and sb.NOT_REGISTERED_LINE not in t2
d3 = sb.issue_for_payment(db, payment(hospital("Delta Clinic", "Maharashtra")), admin); db.commit()
s3 = json.loads(d3.snapshot)
assert s3["tax"]["igst"] == 3419.82 and s3["tax"]["cgst"] == 0 and "IGST" in text_of(sb.render_pdf(d3))
assert db.get(SubscriptionDocument, d1.id).doc_kind == "bill_of_supply" and json.loads(db.get(SubscriptionDocument, d1.id).snapshot) == s1
assert "BILL OF SUPPLY" in text_of(sb.render_pdf(d1))                       # earlier bill still prints as a bill
assert p1.gst_amount == 0 and db.get(SubscriptionPayment, d2.payment_id).gst_amount == 3419.82

# 4. Void = credit note, never delete
assert fails(lambda: sb.void_document(db, d2, "", admin))
cn = sb.void_document(db, d2, "Wrong plan billed", admin); db.commit()
assert cn.doc_kind == "credit_note" and cn.number == f"SKC/{yy}/0001" and cn.against_id == d2.id and d2.status == "void"
assert fails(lambda: sb.void_document(db, d2, "again", admin)) and fails(lambda: sb.void_document(db, cn, "x", admin))
tc = text_of(sb.render_pdf(cn))
assert "CREDIT NOTE" in tc and d2.number in tc and "Wrong plan billed" in tc

# 5. Never hard-deleted, never edited
def raises_retention(fn):
    try:
        fn(); db.rollback(); return False
    except RetentionError:
        db.rollback(); return True
assert raises_retention(lambda: (db.delete(db.get(SubscriptionDocument, d1.id)), db.commit()))
assert raises_retention(lambda: (db.query(SubscriptionDocument).delete(), db.commit()))
def edit_total():
    d = db.get(SubscriptionDocument, d1.id); d.total = 1; db.commit()
assert raises_retention(edit_total)

# 6. Invoice edits are logged; deletes are blocked (unless a wipe script says so)
inv = Invoice(patient_id=1, hospital_id=h1.id, items_json="[]", grand_total=100.0, subtotal=100.0, gst_total=0.0, receipt_number="R-1")
db.add(inv); db.commit()
inv.grand_total = 250.0; db.commit()
log = db.query(AuditLog).filter_by(action="invoice_edited", target_id=inv.id).all()
assert len(log) == 1 and "250.0" in log[0].details
assert raises_retention(lambda: (db.delete(db.get(Invoice, inv.id)), db.commit()))
assert raises_retention(lambda: (db.query(Invoice).delete(), db.commit()))
with allow_hard_delete():
    db.delete(db.get(Invoice, inv.id)); db.commit()
assert db.get(Invoice, inv.id) is None

# 7. Hospital invoice GST rules
hosp = Hospital(name="G", hospital_code="G1", gstin="06ABCDE1234F1Z5", consultation_gst_percent=None, room_gst_percent=5.0, room_gst_threshold_per_day=5000.0)
items = [{"type": "consultation", "name": "c", "qty": 1, "unit_price": 500.0, "line_total": 500.0},
         {"type": "room", "name": "Deluxe", "qty": 2, "unit_price": 6000.0, "line_total": 12000.0},
         {"type": "room", "name": "General", "qty": 2, "unit_price": 3000.0, "line_total": 6000.0},
         {"type": "room", "name": "ICU", "qty": 1, "unit_price": 9000.0, "line_total": 9000.0, "_is_icu": True},
         {"type": "medicine", "name": "Paracetamol", "qty": 1, "unit_price": 100.0, "line_total": 100.0, "_medicine_gst_percent": 12.0}]
opd, _, opd_gst, _ = apply_gst([dict(i) for i in items], hosp)
by = {i["name"]: i for i in opd}
assert by["c"]["gst_rate"] == 0 and by["General"]["tax_amount"] == 0 and by["ICU"]["tax_amount"] == 0
assert by["Deluxe"]["tax_amount"] == 600.0 and by["Deluxe"]["no_itc"] is True and by["General"]["no_itc"] is False
assert by["Paracetamol"]["tax_amount"] == 12.0                               # outpatient medicine: its own rate
ipd, _, ipd_gst, _ = apply_gst([dict(i) for i in items], hosp, is_ipd=True)
assert {i["name"]: i for i in ipd}["Paracetamol"]["tax_amount"] == 0 and ipd_gst == 600.0   # admitted: part of exempt care
print("STEP 6 OK")