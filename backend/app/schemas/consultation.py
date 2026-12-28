from pydantic import BaseModel, Field, field_validator
from datetime import datetime
from typing import Optional, List, Literal, Dict
from app.schemas.admission import RadiologyFormFIn
from app.utils.schedules import normalize, UNVERIFIED
from app.utils.note_fields import normalize_action

class MedicineItem(BaseModel):
    name: str
    brand_name: str = ""
    dosage: str
    frequency: str
    duration: str
    schedule: str = UNVERIFIED  # otc / h / h1 / x / rx_verify; the server overwrites it from the drug list
    times_per_day: Optional[float] = None
    duration_days: Optional[int] = None
    action: str = "NEW"  # NEW / CONTINUE / STOP / CHANGE DOSE / REPLACE
    replaces: str = ""
    check: str = ""  # why the doctor should look twice; never printed

    @field_validator("action", mode="before")
    @classmethod
    def _action(cls, v):
        return normalize_action(v)

    @field_validator("schedule", mode="before")
    @classmethod
    def _schedule(cls, v):
        return normalize(v)

class StructureRequest(BaseModel):
    transcript: Optional[str] = None

class ConsultationStructured(BaseModel):
    chief_complaint: Optional[str] = ""
    diagnosis: Optional[str] = ""
    vitals: Optional[Dict[str, str]] = {}
    medicines: Optional[List[MedicineItem]] = []
    tests: Optional[List[str]] = []
    recommended_test_ids: Optional[List[int]] = []  # real, orderable tests — same-day-return reopen flow adds NEW ones here; `tests` above stays just the display list
    test_priorities: Optional[Dict[int, str]] = {}
    recommended_radiology_template_ids: Optional[List[int]] = []  # real, orderable imaging studies — mirrors recommended_test_ids
    radiology_priorities: Optional[Dict[int, str]] = {}
    radiology_form_f: Optional[Dict[int, RadiologyFormFIn]] = {}  # keyed by radiology_template_id — PCPNDT Form F (item 7)
    clinical_indication: Optional[str] = None
    advice: Optional[str] = ""
    followup: Optional[str] = ""
    nurse_instructions: Optional[str] = None  # None = leave the saved text as it is
    past_history: Optional[str] = None
    current_medicines: Optional[str] = None
    allergies: Optional[str] = None
    red_flags: Optional[str] = None
    referral: Optional[str] = None
    allergy_override_reason: Optional[str] = Field(default=None, max_length=300)

class SafetyCheckIn(BaseModel):
    medicines: list = Field(default_factory=list, max_length=60)
    tests: list[str] = Field(default_factory=list, max_length=60)
    allergies: str = Field(default="", max_length=1000)


class PatientRecordIn(BaseModel):
    past_history: str = Field(default="", max_length=2000)
    current_medicines: str = Field(default="", max_length=2000)


class ConsultationOut(BaseModel):
    id: int
    token_number: Optional[str] = None
    patient_id: int
    doctor_id: int
    chief_complaint: Optional[str] = None
    diagnosis: Optional[str] = None
    medicines: Optional[str] = None
    tests: Optional[str] = None
    advice: Optional[str] = None
    followup: Optional[str] = None
    nurse_instructions: Optional[str] = None
    has_pending_tests: bool
    whatsapp_status: str
    created_at: datetime

    class Config:
        from_attributes = True

class ConfirmPrescriptionPayload(BaseModel):
    allergy_override_reason: Optional[str] = Field(default=None, max_length=300)
    recommended_test_ids: Optional[List[int]] = []
    test_priorities: Optional[Dict[int, str]] = {}
    recommended_radiology_template_ids: Optional[List[int]] = []
    radiology_priorities: Optional[Dict[int, str]] = {}
    radiology_form_f: Optional[Dict[int, RadiologyFormFIn]] = {}  # keyed by radiology_template_id — PCPNDT Form F (item 7)
    clinical_indication: Optional[str] = None

class ConsultationHistoryItem(BaseModel):
    id: int
    token_number: Optional[str]
    created_at: datetime
    chief_complaint: Optional[str]
    diagnosis: Optional[str]
    medicines: Optional[str]
    tests: Optional[str]
    advice: Optional[str]
    followup: Optional[str]
    whatsapp_status: str
    nurse_instructions: Optional[str] = None
    past_history: Optional[str] = None
    current_medicines: Optional[str] = None
    allergies: Optional[str] = None
    red_flags: Optional[str] = None
    referral: Optional[str] = None
    doctor_name: Optional[str] = None
    doctor_specialization: Optional[str] = None
    vitals: Optional[str] = None
    ordered_tests: Optional[str] = None
    medicine_statuses: Optional[Dict[str, str]] = {}
    test_statuses: Optional[Dict[str, str]] = {}
    ordered_radiology: Optional[str] = None
    radiology_statuses: Optional[Dict[str, str]] = {}

    class Config:
        from_attributes = True