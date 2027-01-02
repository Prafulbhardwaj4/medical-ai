"""Free-trial signup: form -> WhatsApp code -> account. No login. Limited per IP, per number and per day."""
import hashlib
import hmac
import json
import re
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.consent_record import ConsentRecord
from app.models.doctor import Doctor, UserRole
from app.models.hospital import Hospital
from app.models.pharmacy import PharmacyProfile, PharmacySignup
from app.routers.admin import generate_doctor_uid
from app.services import phone_change as pc
from app.services import pharmacy_tiers
from app.services import whatsapp_messages as wa
from app.services.hospital_admin import next_hospital_code
from app.services.whatsapp_flows import queue_staff_account_messages, temp_password_expiry
from app.utils.auth import generate_temp_password, hash_password, verify_captcha_token
from app.utils.pharmacy_rules import clean_licence_no, clean_username
from app.utils.route_limits import per_ip_limit
from app.utils.text_safety import SafeTextModel
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/public/pharmacy-signup", tags=["pharmacy-signup"])
CODE_MINUTES, MAX_ATTEMPTS, RESEND_SECONDS, PER_HOUR, PER_DAY = 5, 5, 60, 3, 5
LOGIN_DOMAIN = "login.scribekare.com"  # login id for a pharmacy that gave no email
_send_limit = per_ip_limit("pharmacy_signup_send", "5/hour", "15/day")
_verify_limit = per_ip_limit("pharmacy_signup_verify", "30/hour")


class SignupIn(SafeTextModel):
    name: str = Field(..., min_length=2, max_length=100)  # licence holder
    pharmacy_name: str = Field(..., min_length=2, max_length=150)
    owner_name: str = Field(..., min_length=2, max_length=100)
    licence_no: str = Field(..., max_length=60)
    mobile: str = Field(..., max_length=20)
    email: str = Field("", max_length=150)
    address: str = Field(..., min_length=5, max_length=300)
    state: str = Field(..., min_length=2, max_length=80)
    city: str = Field(..., min_length=2, max_length=80)
    username: str = Field("", max_length=30)
    consent: bool = False
    captcha_token: str = Field(..., max_length=500)
    captcha_answer: str = Field(..., max_length=20)


class ResendIn(BaseModel):
    request_id: str = Field(..., max_length=64)


class VerifyIn(ResendIn):
    code: str = Field(..., max_length=10)


def _bad(code, status=400):
    raise HTTPException(status_code=status, detail=code)


def _hash(token, code):
    return hmac.new(settings.SECRET_KEY.encode(), f"pharmacy-signup-v1:{token}:{code}".encode(),
                    hashlib.sha256).hexdigest()


def _used(db, mobile, licence) -> bool:
    """One trial per number and per licence, even after the pharmacy later changes its number."""
    return bool(
        db.query(PharmacyProfile.id).filter(
            or_(PharmacyProfile.mobile == mobile, PharmacyProfile.licence_no == licence)).first()
        or db.query(PharmacySignup.id).filter(
            PharmacySignup.used_at.isnot(None),
            or_(PharmacySignup.mobile == mobile, PharmacySignup.licence_no == licence)).first())


def _username_taken(db, name):
    return bool(db.query(PharmacyProfile.id).filter(PharmacyProfile.username == name).first())


def _free_username(db, pharmacy_name):
    slug = re.sub(r"[^a-z0-9]+", "-", pharmacy_name.lower()).strip("-")[:24].strip("-")
    if len(slug) < 4:
        slug = f"shop-{slug}".strip("-")
    name, n = slug, 1
    while True:
        try:
            if not _username_taken(db, clean_username(name)):
                return name
        except ValueError:
            pass
        n += 1
        name = f"{slug}-{n if n < 20 else secrets.token_hex(2)}"


def _send(db, mobile, licence, data, name) -> str:
    now = now_ist_naive()

    def count(*conditions):
        return db.query(func.count(PharmacySignup.id)).filter(*conditions).scalar()

    mine = PharmacySignup.mobile == mobile
    if count(mine, PharmacySignup.created_at > now - timedelta(seconds=RESEND_SECONDS)):
        _bad("otp_wait", 429)
    if (count(mine, PharmacySignup.created_at > now - timedelta(hours=1)) >= PER_HOUR
            or count(mine, PharmacySignup.created_at > now - timedelta(days=1)) >= PER_DAY):
        _bad("otp_limit", 429)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if count(PharmacySignup.created_at >= midnight) >= settings.PHARMACY_SIGNUP_OTP_DAILY_CAP:
        _bad("otp_daily_cap", 429)
    token, code = secrets.token_urlsafe(24), f"{secrets.randbelow(1_000_000):06d}"
    expires = now + timedelta(minutes=CODE_MINUTES)
    db.query(PharmacySignup).filter(mine, PharmacySignup.used_at.is_(None)).update(
        {"expires_at": now}, synchronize_session=False)  # only the newest code works
    try:
        full, masked = wa.build_forgot_otp(code)
        wa.enqueue_message(
            db, template_key=wa.T_FORGOT_OTP, text=full, masked_text=masked, secret=True,
            visibility=wa.VIS_SUPER_ONLY, expires_at=expires, hospital_id=None, recipient_kind="signup",
            recipient_name=name, recipient_role="pharmacy signup", recipient_phone=mobile)
        db.add(PharmacySignup(token=token, mobile=mobile, licence_no=licence, data=data,
                              code_hash=_hash(token, code), expires_at=expires, created_at=now))
        db.commit()
    except wa.SecretKeyMissing:
        db.rollback()
        _bad("otp_unavailable", 503)
    return token


@router.post("/start")
def start(body: SignupIn, request: Request, db: Session = Depends(get_db)):
    _send_limit(request)
    if not verify_captcha_token(body.captcha_token, body.captcha_answer):
        _bad("captcha")
    if not body.consent:
        _bad("consent_required")
    if not pharmacy_tiers.get_tier(db, pharmacy_tiers.SIGNUP_TIER).is_active:
        _bad("signup_closed", 403)
    data = {k: v.strip() for k, v in body.model_dump(exclude={"consent", "captcha_token", "captcha_answer"}).items()}
    if any(not v for k, v in data.items() if k not in ("email", "username")):
        _bad("field_required")
    if data["email"] and not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[A-Za-z]{2,}", data["email"]):
        _bad("email_format")
    try:
        licence = clean_licence_no(data["licence_no"])
        username = clean_username(data["username"]) if data["username"] else ""
    except ValueError as exc:
        _bad(str(exc))
    mobile = pc.clean_new_phone(data["mobile"])
    if _used(db, mobile, licence):
        _bad("not_eligible", 409)  # does not say which of the two matched
    if username and _username_taken(db, username):
        _bad("username_taken", 409)
    data.update(licence_no=licence, mobile=mobile, username=username)
    return {"request_id": _send(db, mobile, licence, json.dumps(data), data["owner_name"])}


@router.post("/resend")
def resend(body: ResendIn, request: Request, db: Session = Depends(get_db)):
    _send_limit(request)
    row = db.query(PharmacySignup).filter(
        PharmacySignup.token == body.request_id, PharmacySignup.used_at.is_(None),
        PharmacySignup.created_at > now_ist_naive() - timedelta(hours=1)).first()
    if not row:
        _bad("code_expired")
    return {"request_id": _send(db, row.mobile, row.licence_no, row.data, json.loads(row.data)["owner_name"])}


@router.post("/verify", status_code=201)
def verify(body: VerifyIn, request: Request, db: Session = Depends(get_db)):
    _verify_limit(request)
    now = now_ist_naive()
    row = db.query(PharmacySignup).filter(
        PharmacySignup.token == body.request_id, PharmacySignup.used_at.is_(None),
        PharmacySignup.expires_at > now).first()
    if not row:
        _bad("code_expired")
    # the try is counted BEFORE the compare, so parallel guesses cannot get past the limit
    counted = db.query(PharmacySignup).filter(
        PharmacySignup.id == row.id, PharmacySignup.attempts < MAX_ATTEMPTS
    ).update({PharmacySignup.attempts: PharmacySignup.attempts + 1}, synchronize_session=False)
    db.commit()
    if not counted:
        _bad("code_attempts", 429)
    if not hmac.compare_digest(_hash(row.token, body.code.strip()), row.code_hash):
        _bad("code_wrong")
    if _used(db, row.mobile, row.licence_no):
        _bad("not_eligible", 409)
    try:
        result = _create(db, row, json.loads(row.data), now)
    except IntegrityError:
        db.rollback()
        _bad("try_again", 409)
    return result


def _create(db, row, d, now):
    claimed = db.query(PharmacySignup).filter(
        PharmacySignup.id == row.id, PharmacySignup.used_at.is_(None)
    ).update({"used_at": now}, synchronize_session=False)
    if not claimed:
        _bad("code_expired")
    username = d["username"] or _free_username(db, d["pharmacy_name"])
    h = Hospital(name=d["pharmacy_name"], address=d["address"], city=d["city"], state=d["state"],
                 hospital_code=next_hospital_code(db), facility_type="pharmacy", phone=row.mobile,
                 drug_licence_no=row.licence_no)
    db.add(h)
    db.flush()
    profile = PharmacyProfile(
        hospital_id=h.id, business_type="retail", username=username, licence_no=row.licence_no,
        licence_holder=d["name"], owner_name=d["owner_name"], mobile=row.mobile, email=d["email"],
        pharmacist_name="", pharmacist_reg_no="", documents_due_at=now + timedelta(days=7))
    try:
        pharmacy_tiers.assign(db, profile, pharmacy_tiers.SIGNUP_TIER, now, action="created")
    except ValueError:  # switched off between the form and the code
        db.rollback()
        _bad("signup_closed", 403)
    db.add(profile)
    login_id = d["email"].lower()
    if not login_id or db.query(Doctor.id).filter(Doctor.email == login_id).first():
        login_id = f"{username}@{LOGIN_DOMAIN}"  # also hides whether an email already has an account
    password = generate_temp_password()
    owner = Doctor(
        title="", name=d["owner_name"], email=login_id, phone=row.mobile, specialization="Pharmacy",
        clinic_name=h.name, hashed_password=hash_password(password), must_change_password=True,
        temp_password_expires_at=temp_password_expiry(), role=UserRole.admin, hospital_id=h.id,
        is_active=True, doctor_uid=generate_doctor_uid(db, h.hospital_code), is_main_doctor=True)
    db.add(owner)
    db.flush()
    db.add(ConsentRecord(hospital_id=h.id, subject_type="staff", subject_id=owner.id, purpose="terms",
                         notice_version="pharmacy-trial-1"))
    if not queue_staff_account_messages(db, owner, h, password, hospital_admin=True):
        db.rollback()
        _bad("otp_unavailable", 503)
    db.commit()
    return {"username": username, "login_id": login_id}