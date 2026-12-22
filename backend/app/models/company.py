from sqlalchemy import Column, Integer, String, Float, Text, DateTime, ForeignKey, UniqueConstraint
from app.database import Base
from app.utils.timezone import now_ist_naive


class CompanySetting(Base):
    """Our own company's details and the GST switch (key/value). Read by subscription_billing."""
    __tablename__ = "company_settings"

    key = Column(String, primary_key=True)
    value = Column(Text, nullable=True)
    updated_by = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    updated_at = Column(DateTime, default=now_ist_naive, onupdate=now_ist_naive)


class CompanySequence(Base):
    """Company-wide document counter, one row per (type, financial year), row-locked like InvoiceSequence."""
    __tablename__ = "company_sequences"
    __table_args__ = (UniqueConstraint("sequence_type", "financial_year", name="uq_company_sequence"),)

    id = Column(Integer, primary_key=True, index=True)
    sequence_type = Column(String, nullable=False)   # sub_bos | sub_inv | sub_cn
    financial_year = Column(String, nullable=False)  # "2026-27"
    last_number = Column(Integer, nullable=False, default=0)


class SubscriptionDocument(Base):
    """A subscription bill we issue to a hospital: Bill of Supply (not GST registered), Tax Invoice (registered)
    or Credit Note (voids one of them). The snapshot is frozen TEXT; the PDF is built from it on export.
    Never hard-deleted and never edited: to cancel one, void it with a credit note."""
    __tablename__ = "subscription_documents"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=False, index=True)
    payment_id = Column(Integer, ForeignKey("subscription_payments.id"), nullable=True, index=True)
    doc_kind = Column(String, nullable=False)            # bill_of_supply | tax_invoice | credit_note
    number = Column(String, nullable=False, unique=True, index=True)
    financial_year = Column(String, nullable=False)
    issued_on = Column(DateTime, nullable=False, default=now_ist_naive)
    taxable_value = Column(Float, nullable=False)
    tax_total = Column(Float, nullable=False, default=0)
    total = Column(Float, nullable=False)
    status = Column(String, nullable=False, default="issued")   # issued | void
    against_id = Column(Integer, ForeignKey("subscription_documents.id"), nullable=True)  # credit note -> the document it cancels
    void_reason = Column(Text, nullable=True)
    snapshot = Column(Text, nullable=False)              # JSON, frozen at issue time
    created_by = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    created_at = Column(DateTime, default=now_ist_naive)