from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Index
from app.database import Base
from app.utils.timezone import now_ist_naive


class PhoneChangeCode(Base):
    """One 6-digit code for changing a phone number (a staff account's or a patient's). The code goes by
    WhatsApp to the NEW number. Only a keyed hash (HMAC) of it is stored here. `verified` is set when the
    right code is entered; the edit that follows uses the row once (`used`). All times are naive IST."""
    __tablename__ = "phone_change_codes"
    __table_args__ = (Index("ix_phone_change_codes_requester_created", "requested_by_id", "created_at"),)

    id = Column(Integer, primary_key=True, index=True)
    requested_by_id = Column(Integer, ForeignKey("doctors.id"), nullable=False)  # who is editing
    subject_kind = Column(String, nullable=False)  # "staff" | "patient"
    subject_id = Column(Integer, nullable=False)
    new_phone = Column(String, nullable=False)  # last 10 digits
    code_hash = Column(String, nullable=False)
    expires_at = Column(DateTime, nullable=False)  # 10 minutes after it was made
    attempts = Column(Integer, nullable=False, default=0)  # tries counted; 5 at most
    verified = Column(Boolean, nullable=False, default=False)
    used = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=now_ist_naive)