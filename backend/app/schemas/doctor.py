from pydantic import BaseModel, EmailStr
from app.utils.text_safety import SafeTextModel
from datetime import datetime
from typing import Optional

class DoctorCreate(SafeTextModel):
    title: str = "Dr."
    name: str
    email: EmailStr
    phone: str
    specialization: str
    registration_number: str = ""
    clinic_name: str
    password: str

class CaptchaOut(BaseModel):
    svg: str
    token: str

class DoctorLogin(BaseModel):
    email: EmailStr
    password: str
    captcha_token: str
    captcha_answer: str

class StaffLoginResultOut(BaseModel):
    status: str  # "success" | "needs_password_change"
    access_token: Optional[str] = None
    token_type: Optional[str] = "bearer"
    doctor: Optional["DoctorOut"] = None
    setup_token: Optional[str] = None  # only with status="needs_password_change"
    totp_token: Optional[str] = None  # only with status="totp_required" / "totp_setup_required"
    backup_codes: Optional[list] = None  # shown once, right after 2FA setup

class SetNewPasswordIn(BaseModel):
    email: EmailStr
    old_password: str
    new_password: str
    setup_token: str

class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str

class StaffForgotPasswordRequestIn(BaseModel):
    email: EmailStr
    captcha_token: str
    captcha_answer: str

class StaffForgotPasswordVerifyIn(BaseModel):
    email: EmailStr
    otp: str  # the 6-digit code from the WhatsApp message

class StaffForgotPasswordVerifyOut(BaseModel):
    status: str = "set_password"
    reset_token: str

class StaffForgotPasswordResetIn(BaseModel):
    reset_token: str
    new_password: str

class EditMeIn(SafeTextModel):
    name: str
    phone: str
    registration_number: Optional[str] = ""
    title: Optional[str] = None
    phone_change_id: Optional[int] = None  # from /phone-change/verify, needed only when the number changes

class DoctorOut(BaseModel):
    hospital_id: Optional[int] = None
    hospital_type: Optional[str] = None
    billing_enabled: bool = False
    facility_type: Optional[str] = None
    is_main_doctor: bool = False
    radiology_enabled: bool = False
    default_consultation_fee: Optional[float] = None
    consultation_fee: Optional[float] = None
    id: int
    title: str
    name: str
    email: str
    phone: str
    specialization: str
    registration_number: Optional[str] = ""
    clinic_name: Optional[str] = ""
    room_number: Optional[str] = None
    role: str = "doctor"
    is_active: bool = True
    is_hiv_authorized: bool = False
    created_at: datetime

    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    token_type: str
    doctor: DoctorOut