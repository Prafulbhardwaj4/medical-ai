from sqlalchemy import Column, Integer, String, DateTime, Boolean, ForeignKey, Enum, Float, Text
from sqlalchemy.orm import relationship
from app.database import Base
from app.utils.timezone import now_ist_naive
import enum

class UserRole(enum.Enum):
    super_admin = "super_admin"
    admin = "admin"
    doctor = "doctor"
    receptionist = "receptionist"
    nurse = "nurse"
    assistant = "assistant"
    lab = "lab"
    pharmacy = "pharmacy"
    radiology = "radiology"

class Doctor(Base):
    __tablename__ = "doctors"

    id = Column(Integer, primary_key=True, index=True)
    doctor_uid = Column(String, unique=True, nullable=True, index=True)  # hospital-initials + hash, e.g. MEDS-A1B2C3
    title = Column(String, nullable=False, default="Dr.")
    name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    phone = Column(String, nullable=False)
    specialization = Column(String, nullable=False)
    registration_number = Column(String, nullable=True)
    clinic_name = Column(String, nullable=False, default="")  # NOT NULL in the database since the initial migration
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime, default=now_ist_naive)
    failed_login_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    must_change_password = Column(Boolean, default=False, nullable=False)
    temp_password_expires_at = Column(DateTime, nullable=True)  # naive IST; NULL = no expiry (set 7 days ahead when a temporary password is issued)
    password_changed_at = Column(DateTime, nullable=True)  # UTC naive; tokens issued before this are rejected
    is_hiv_authorized = Column(Boolean, default=False, nullable=False)  # explicitly granted by admin — tighter access than the general "lab" role (Phase 6 item 21)

    totp_secret_enc = Column(String, nullable=True)   # super admin 2FA secret, encrypted (see utils/totp.py)
    totp_enabled = Column(Boolean, default=False, nullable=False)
    totp_backup_codes = Column(Text, nullable=True)   # JSON list of hashes; plain codes are shown once
    totp_last_step = Column(Integer, nullable=True)   # blocks code replay

    role = Column(Enum(UserRole, native_enum=False), default=UserRole.doctor, nullable=False)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_by = Column(Integer, ForeignKey("doctors.id"), nullable=True)
    is_main_doctor = Column(Boolean, default=False, nullable=False)  # the admin account = doctor 1; only this account gets the Switch to Doctor button
    consultation_fee = Column(Float, nullable=True)
    professional_fee_per_admission = Column(Float, nullable=True)  # visiting/empanelled consultant's own fee for IPD care — distinct from the OPD consultation_fee and from the hospital's facility/room charges; blank = not applicable (e.g. in-house/salaried doctor)
    visit_fee = Column(Float, nullable=True)
    room_number = Column(String, nullable=True)
    active_consultation_id = Column(Integer, ForeignKey("consultations.id"), nullable=True)  # unconfirmed draft this doctor is currently mid-session with, if any — kept in sync by consultations.py so an emergency interrupt always resumes the *right* draft, never a guess

    patients = relationship("Patient", foreign_keys="Patient.created_by", back_populates="doctor")
    hospital = relationship("Hospital", backref="doctors")

    @property
    def hospital_type(self):
        return self.hospital.hospital_type if self.hospital else None

    @property
    def billing_enabled(self):
        return self.hospital.billing_enabled if self.hospital else False

    @property
    def facility_type(self):
        return self.hospital.facility_type if self.hospital else None

    @property
    def radiology_enabled(self):
        from app.config import settings
        return bool(settings.RADIOLOGY_ENABLED)

    @property
    def default_consultation_fee(self):
        return self.hospital.default_consultation_fee if self.hospital else None