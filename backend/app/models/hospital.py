from sqlalchemy import Column, Integer, BigInteger, String, Boolean, DateTime, Float, Text, ForeignKey
from app.database import Base
from app.utils.timezone import now_ist_naive

class Hospital(Base):
    __tablename__ = "hospitals"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    address = Column(String, nullable=True)
    city = Column(String, nullable=True)
    state = Column(String, nullable=True)
    hospital_code = Column(String, unique=True, index=True, nullable=False)
    hospital_type = Column(String, default="private", nullable=False)  # legacy "government"/"private"; new type is facility_type
    billing_enabled = Column(Boolean, default=True, nullable=False)
    default_consultation_fee = Column(Float, nullable=True)
    gstin = Column(String, nullable=True)
    clinical_establishment_reg_no = Column(String, nullable=True)  # printed on every document
    drug_licence_no = Column(String, nullable=True)  # in-house pharmacy licence - printed on invoices
    consultation_gst_percent = Column(Float, nullable=True)  # blank = no GST on consultation fee
    test_gst_percent = Column(Float, nullable=True)  # blank = no GST on lab tests
    room_gst_percent = Column(Float, nullable=True)  # blank = no GST on the taxable-excess portion of room charges
    charge_gst_percent = Column(Float, nullable=True)  # blank = no GST on ad-hoc OPD/IPD charges
    room_gst_threshold_per_day = Column(Float, nullable=False, default=5000.0)  # only the daily room rate above this is taxable
    waiver_auto_approve_cap = Column(Float, nullable=True)
    waiver_auto_approve_percent = Column(Float, nullable=True)
    hsn_consultation = Column(String, nullable=True)
    hsn_room = Column(String, nullable=True)
    hsn_test = Column(String, nullable=True)
    hsn_charge = Column(String, nullable=True)
    default_service_hsn_sac = Column(String, nullable=True, default="999311")
    phone = Column(String, nullable=True)  # legacy single-number field (see contact_numbers)
    contact_numbers = Column(Text, nullable=True)  # JSON list of {"type": "mobile"|"landline", "number": str}
    emails = Column(Text, nullable=True)  # JSON list of email strings
    logo_base64 = Column(Text, nullable=True)  # full data URI; read at export time
    pcpndt_registration_number = Column(String, nullable=True)  # Form F (dormant radiology)

    # --- Plan (all of it is data in the plan tables) ---
    facility_type = Column(String, nullable=False, default="clinic", index=True)  # clinic | nursing_home | hospital
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=True)
    doctors_allowed = Column(Integer, nullable=False, default=1)  # included count by default, max = included + 1
    plan_start_date = Column(DateTime, nullable=True)  # set by the super admin; the plan starts here, not at creation
    plan_end_date = Column(DateTime, nullable=True)
    plan_year_number = Column(Integer, nullable=False, default=1)  # 1 = Year 1 price, 2 = Year 2 onwards price
    plan_end_notice_sent_at = Column(DateTime, nullable=True)  # 15-day notice de-dupe

    # --- Free trial ---
    is_trial = Column(Boolean, nullable=False, default=False)
    trial_started_at = Column(DateTime, nullable=True)
    trial_credits = Column(Integer, nullable=True)  # chosen by the super admin, at most 1000
    trial_ends_at = Column(DateTime, nullable=True)  # 7 days; the 1,000-credit pool may end it sooner

    # --- Status ---
    is_active = Column(Boolean, default=True)
    deactivation_reason = Column(String, nullable=True)  # trial_ended | plan_ended | manual
    deactivated_at = Column(DateTime, nullable=True)

    # --- Limits in use ---
    storage_used_bytes = Column(BigInteger, nullable=False, default=0)
    chat_retention_days = Column(Integer, nullable=False, default=30)

    created_at = Column(DateTime, default=now_ist_naive)
    internal_notes = Column(Text, nullable=True)  # Super Admin's private notes (never shown to hospital staff)