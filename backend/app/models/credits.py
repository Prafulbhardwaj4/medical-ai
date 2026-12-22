from sqlalchemy import Column, Integer, BigInteger, String, Float, DateTime, ForeignKey, Index
from app.database import Base
from app.utils.timezone import now_ist_naive


class HospitalWallet(Base):
    """One yearly pool per hospital plus the running monthly allowance. All balances in units (60 per credit)."""
    __tablename__ = "hospital_wallets"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=False, unique=True)
    scribe_mode = Column(String, nullable=False, default="none")
    pool_total_units = Column(BigInteger, nullable=False, default=0)
    pool_remaining_units = Column(BigInteger, nullable=False, default=0)
    allowance_units = Column(BigInteger, nullable=False, default=0)   # remaining monthly allowance incl. rollover (dictation)
    allowance_month = Column(String(7), nullable=True)                # "YYYY-MM" of the last allowance credit
    month_used_units = Column(BigInteger, nullable=False, default=0)  # used in allowance_month, for the wallet card
    plan_year_start = Column(DateTime, nullable=True)
    plan_year_end = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=now_ist_naive, onupdate=now_ist_naive)


class CreditTopup(Base):
    __tablename__ = "credit_topups"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=False, index=True)
    credits = Column(Integer, nullable=False)
    units_remaining = Column(BigInteger, nullable=False)
    price = Column(Float, nullable=False, default=0)
    request_id = Column(Integer, ForeignKey("topup_requests.id"), nullable=True)
    added_by = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    created_at = Column(DateTime, default=now_ist_naive)
    expires_at = Column(DateTime, nullable=True)   # = plan-year end


class TopupRequest(Base):
    __tablename__ = "topup_requests"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=False, index=True)
    requested_by = Column(Integer, ForeignKey("doctors.id"), nullable=False)
    pack_id = Column(Integer, ForeignKey("topup_packs.id"), nullable=False)
    credits = Column(Integer, nullable=False)
    price = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="pending")  # pending | added | rejected
    created_at = Column(DateTime, default=now_ist_naive)
    processed_at = Column(DateTime, nullable=True)
    processed_by = Column(Integer, ForeignKey("doctors.id"), nullable=True)


class CreditLedger(Base):
    """Every deduction and addition, with a reason. Positive = added, negative = used."""
    __tablename__ = "credit_ledger"
    __table_args__ = (Index("ix_credit_ledger_hospital_created", "hospital_id", "created_at"),)

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=False)
    created_at = Column(DateTime, default=now_ist_naive, nullable=False)
    kind = Column(String, nullable=False)    # plan_grant | trial_grant | monthly_allowance | deduction | topup | doctor_added | expiry | renewal
    bucket = Column(String, nullable=True)   # allowance | pool | overage | topup
    units_delta = Column(BigInteger, nullable=False)
    pool_after = Column(BigInteger, nullable=True)
    allowance_after = Column(BigInteger, nullable=True)
    seconds = Column(Integer, nullable=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    consultation_id = Column(Integer, ForeignKey("consultations.id"), nullable=True)
    reason = Column(String, nullable=True)