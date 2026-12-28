from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Boolean, Date
from sqlalchemy.orm import relationship
from app.database import Base
from app.utils.field_crypto import EncryptedText
from app.utils.timezone import now_ist_naive

class Patient(Base):
    __tablename__ = "patients"

    id = Column(Integer, primary_key=True, index=True)
    patient_uid = Column(String, unique=True, index=True)
    url_token = Column(String, unique=True, index=True, nullable=False)
    abha_number = Column(EncryptedText, nullable=True)
    name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    age = Column(Integer, nullable=False)
    date_of_birth = Column(Date, nullable=True)  # optional; when set, age is derived from it (pediatric dosing, age bands)
    blood_group = Column(String, nullable=True)
    past_history = Column(EncryptedText, nullable=True)
    current_medicines = Column(EncryptedText, nullable=True)
    gender = Column(String, nullable=False)
    address = Column(String, nullable=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=True)
    created_by = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    created_at = Column(DateTime, default=now_ist_naive)
    is_emergency_unverified = Column(Boolean, default=False, nullable=False)  # created via Emergency Intake — real details pending
    is_active = Column(Boolean, nullable=False, default=True)  # False once merged into another patient record (see PatientMergeRequest) — kept for audit history, hidden from normal search
    merged_into_id = Column(Integer, ForeignKey("patients.id"), nullable=True)  # set once this record is merged away — the surviving record is at this id; interim stopgap until ABHA (Phase 3 item 12)

    doctor = relationship("Doctor", foreign_keys=[created_by], back_populates="patients")
    hospital = relationship("Hospital")
    consultations = relationship("Consultation", back_populates="patient")