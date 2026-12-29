from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Boolean
from sqlalchemy.orm import relationship
from app.database import Base
from app.utils.field_crypto import EncryptedText
from app.utils.timezone import now_ist_naive

class Consultation(Base):
    __tablename__ = "consultations"

    id = Column(Integer, primary_key=True, index=True)
    token_number = Column(String, unique=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=False)

    raw_transcript = Column(EncryptedText, nullable=True)

    # AI-structured fields (stored as JSON strings)
    chief_complaint = Column(Text, nullable=True)
    diagnosis = Column(Text, nullable=True)
    medicines = Column(Text, nullable=True)       # JSON
    tests = Column(Text, nullable=True)           # JSON
    advice = Column(Text, nullable=True)
    followup = Column(Text, nullable=True)
    nurse_instructions = Column(Text, nullable=True)
    past_history = Column(Text, nullable=True)
    current_medicines = Column(Text, nullable=True)
    allergies = Column(Text, nullable=True)  # as heard; reaches the patient record only on approval
    red_flags = Column(Text, nullable=True)
    referral = Column(Text, nullable=True)
    ai_note = Column(Text, nullable=True)  # what the AI wrote; cleared when the doctor approves
    vitals = Column(Text, nullable=True)  # JSON: {bp, temperature, pulse, weight, spo2}
    recommended_test_ids = Column(Text, nullable=True)  # JSON list of TestCatalogItem ids
    ordered_tests = Column(Text, nullable=True)  # JSON list of {test_id, test_name, price, status}
    recommended_radiology_template_ids = Column(Text, nullable=True)  # JSON list of RadiologyTemplate ids — mirrors recommended_test_ids
    ordered_radiology = Column(Text, nullable=True)  # JSON list of {template_id, study_name, price, status} — mirrors ordered_tests
    is_voided = Column(Boolean, default=False)
    ai_scribe_credit_at = Column(DateTime, nullable=True)  # IST time the AI Scribe credit was used
    ai_scribe_credit_consumed = Column(Boolean, default=False)  # True once /structure has charged an AI Scribe credit for this consultation — re-structuring is free

    has_pending_tests = Column(Boolean, default=False)
    whatsapp_status = Column(String, default="not_sent")  # not_sent / sent / failed
    verify_hash = Column(String, nullable=True, unique=True, index=True)
    is_dispensed = Column(Boolean, default=False)
    dispensed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=now_ist_naive)

    patient = relationship("Patient", back_populates="consultations")


class AICorrection(Base):
    """What a doctor changed after the AI note. Deliberately no patient or visit id."""
    __tablename__ = "ai_corrections"

    id = Column(Integer, primary_key=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=False, index=True)
    mode = Column(String, nullable=False)
    field = Column(String, nullable=False)
    ai_value = Column(Text, nullable=True)
    doctor_value = Column(Text, nullable=True)
    created_at = Column(DateTime, default=now_ist_naive)