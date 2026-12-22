from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey
from app.database import Base
from app.utils.timezone import now_ist_naive


class SubscriptionPayment(Base):
    """One row per payment the super admin records (Create hospital or Renew)."""
    __tablename__ = "subscription_payments"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=False, index=True)
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=False)
    doctors = Column(Integer, nullable=False)
    year_number = Column(Integer, nullable=False, default=1)  # 1 = Year 1 price, 2 = Year 2 onwards price
    gst_amount = Column(Float, nullable=False, default=0, server_default="0")  # tax added on top of amount; 0 while we are not GST registered
    amount = Column(Float, nullable=False)                     # excluding GST
    payment_mode = Column(String, nullable=True)               # bank_transfer | upi | cheque | cash
    payment_reference = Column(String, nullable=True)
    paid_on = Column(DateTime, nullable=True)
    period_start = Column(DateTime, nullable=False)
    period_end = Column(DateTime, nullable=False)
    collected_by = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    note = Column(String, nullable=True)
    created_at = Column(DateTime, default=now_ist_naive)