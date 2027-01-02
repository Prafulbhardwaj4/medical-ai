from datetime import timedelta

from sqlalchemy import JSON, Boolean, CheckConstraint, Column, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text

from app.database import Base
from app.utils.field_crypto import EncryptedText
from app.utils.timezone import now_ist_naive


def _documents_due():
    """The 7-day document rule. A column default, so no way of creating a pharmacy can skip it."""
    return now_ist_naive() + timedelta(days=7)


def _hospital_fk(**kw):
    return Column(Integer, ForeignKey("hospitals.id"), nullable=False, **kw)


class PharmacyProfile(Base):
    """Pharmacy-only facts. Name, address, city and state live on the Hospital row."""
    __tablename__ = "pharmacy_profiles"
    __table_args__ = (
        CheckConstraint("business_type IN ('retail','wholesale')", name="ck_pharmacy_business_type"),
        CheckConstraint("status IN ('trial','active','grace','inactive')", name="ck_pharmacy_status"),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = _hospital_fk(unique=True, index=True)
    business_type = Column(String, nullable=False, default="retail")
    username = Column(String(30), nullable=False, unique=True, index=True)
    licence_no = Column(String(60), nullable=False, unique=True, index=True)
    licence_holder = Column(String, nullable=False)
    owner_name = Column(String, nullable=False)
    mobile = Column(String, nullable=False)
    email = Column(String, nullable=False)
    pharmacist_name = Column(String, nullable=False)
    pharmacist_reg_no = Column(String, nullable=False)
    status = Column(String, nullable=False, default="trial")
    trial_start = Column(DateTime, nullable=True)
    trial_end = Column(DateTime, nullable=True)
    grace_days = Column(Integer, nullable=True)  # NULL = settings.PHARMACY_GRACE_DAYS
    documents_due_at = Column(DateTime, nullable=True, default=_documents_due)
    tier_code = Column(String(30), nullable=False, default="free_trial", server_default="free_trial")
    tier_started_at = Column(DateTime, nullable=True)
    paid_until = Column(DateTime, nullable=True)  # monthly tiers only
    qr_enabled = Column(Boolean, nullable=False, default=True)
    public_page_enabled = Column(Boolean, nullable=False, default=True)
    trial_banner_off = Column(Boolean, nullable=False, default=False)
    last_stock_updated_at = Column(DateTime, nullable=True)
    plan_id = Column(Integer, nullable=True)  # pharmacy_plans.id; tiers are not published
    created_at = Column(DateTime, nullable=False, default=now_ist_naive)


class PharmacyFile(Base):
    __tablename__ = "pharmacy_files"
    __table_args__ = (
        CheckConstraint("kind IN ('front_photo','pharmacist_photo','owner_photo','licence_copy')", name="ck_pharmacy_file_kind"),
        CheckConstraint("status IN ('pending','approved','rejected','replaced')", name="ck_pharmacy_file_status"),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = _hospital_fk(index=True)
    kind = Column(String, nullable=False)
    storage_key = Column(String, nullable=False)
    thumb_key = Column(String, nullable=False)
    medium_key = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    consent_by = Column(Integer, ForeignKey("doctors.id"), nullable=False)
    consent_at = Column(DateTime, nullable=False)
    consent_text = Column(Text, nullable=False)
    uploaded_by = Column(Integer, ForeignKey("doctors.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=now_ist_naive)


class StockReturn(Base):
    __tablename__ = "pharmacy_stock_returns"
    __table_args__ = (
        CheckConstraint("return_type IN ('customer_return','dispensing_error','wholesaler_return')", name="ck_stock_return_type"),
        CheckConstraint("quantity > 0", name="ck_stock_return_qty"),
    )

    id = Column(Integer, primary_key=True)
    hospital_id = _hospital_fk(index=True)
    return_type = Column(String, nullable=False)
    reason = Column(Text, nullable=False)
    medicine_id = Column(Integer, ForeignKey("hospital_medicines.id"), nullable=False)
    batch_id = Column(Integer, ForeignKey("medicine_batches.id"), nullable=True)
    batch_number = Column(String, nullable=True)
    quantity = Column(Integer, nullable=False)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=True)
    credit_note_id = Column(Integer, ForeignKey("credit_debit_notes.id"), nullable=True)
    refund_id = Column(Integer, ForeignKey("refunds.id"), nullable=True)
    supplier_credit_note_no = Column(String, nullable=True)
    created_by = Column(Integer, ForeignKey("doctors.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=now_ist_naive)


class DestructionRecord(Base):
    __tablename__ = "pharmacy_destruction_register"

    id = Column(Integer, primary_key=True)
    hospital_id = _hospital_fk(index=True)
    stock_return_id = Column(Integer, ForeignKey("pharmacy_stock_returns.id"), nullable=False, unique=True, index=True)
    medicine_name = Column(String, nullable=False)  # snapshot for the printed register
    quarantined_at = Column(DateTime, nullable=False, default=now_ist_naive)
    destroyed_on = Column(Date, nullable=True)
    witness_name = Column(String, nullable=True)
    notes = Column(Text, nullable=True)
    destroyed_by = Column(Integer, ForeignKey("doctors.id"), nullable=True)


class PharmacyVisit(Base):
    __tablename__ = "pharmacy_visits"

    id = Column(Integer, primary_key=True)
    hospital_id = _hospital_fk(index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=False, unique=True, index=True)
    rating = Column(Integer, nullable=True)  # 1-5, from the patient portal
    rating_comment = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=now_ist_naive)



class PharmacyPlan(Base):
    __tablename__ = "pharmacy_plans"

    id = Column(Integer, primary_key=True)
    code = Column(String(30), nullable=False, unique=True, index=True)
    name = Column(String, nullable=False)
    price_yearly = Column(Float, nullable=True)  # never shown publicly
    sort_order = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)


class PharmacyTier(Base):
    """A new tier is a new row here. No code names a tier except the trial signup."""
    __tablename__ = "pharmacy_tiers"
    __table_args__ = (
        CheckConstraint("billing_type IN ('trial','monthly')", name="ck_pharmacy_tier_billing"),
    )

    id = Column(Integer, primary_key=True)
    code = Column(String(30), nullable=False, unique=True, index=True)
    name = Column(String, nullable=False)
    name_hi = Column(String, nullable=False)
    billing_type = Column(String(10), nullable=False)
    duration_days = Column(Integer, nullable=False)
    price_per_period = Column(Numeric(10, 2), nullable=True)  # excluding GST
    features = Column(JSON, nullable=False, default=dict)
    is_active = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)
    description = Column(Text, nullable=False, default="")  # public
    description_hi = Column(Text, nullable=False, default="")
    internal_note = Column(Text, nullable=True)


class PharmacyTierHistory(Base):
    __tablename__ = "pharmacy_tier_history"

    id = Column(Integer, primary_key=True)
    hospital_id = _hospital_fk(index=True)
    from_tier = Column(String(30), nullable=True)
    tier_code = Column(String(30), nullable=False)
    action = Column(String(30), nullable=False)
    ends_at = Column(DateTime, nullable=True)
    amount = Column(Numeric(10, 2), nullable=True)  # used when a payment is recorded
    paid_on = Column(Date, nullable=True)
    note = Column(Text, nullable=True)
    changed_by = Column(Integer, ForeignKey("doctors.id"), nullable=True)  # NULL = the system
    created_at = Column(DateTime, nullable=False, default=now_ist_naive)


class PharmacySignup(Base):
    """One trial verification code. Used rows are kept: one trial per number and per licence."""
    __tablename__ = "pharmacy_signups"

    id = Column(Integer, primary_key=True)
    token = Column(String(64), nullable=False, unique=True, index=True)
    mobile = Column(String, nullable=False, index=True)
    licence_no = Column(String(60), nullable=False, index=True)
    data = Column(EncryptedText, nullable=False)  # the form, as JSON
    code_hash = Column(String(64), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=now_ist_naive, index=True)