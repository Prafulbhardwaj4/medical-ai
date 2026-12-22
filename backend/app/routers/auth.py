from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from app.database import get_db
from app.models.doctor import Doctor
from app.schemas.doctor import DoctorCreate, DoctorLogin, DoctorOut, EditMeIn, Token, CaptchaOut, StaffLoginResultOut, SetNewPasswordIn, ChangePasswordIn
from app.schemas.doctor import StaffForgotPasswordRequestIn, StaffForgotPasswordVerifyIn, StaffForgotPasswordVerifyOut, StaffForgotPasswordResetIn
from app.services.reset_tokens import create_reset_token, read_reset_token, current_stamp
from app.services.staff_reset import is_eligible, issue_staff_reset_code, consume_staff_reset_code
from app.utils.auth import hash_password, verify_password, create_access_token
from app.utils.auth import blacklist_token, get_current_doctor, decode_access_token
from app.utils.auth import create_captcha_token, verify_captcha_token, generate_captcha_code, generate_captcha_svg
from app.utils.auth import create_password_reset_token, verify_password_reset_token
from app.utils.auth import create_password_setup_token, verify_password_setup_token, check_password_strength
from app.config import settings
from app.utils.timezone import now_ist_naive
from app.utils.audit import log_action
from app.utils.monitoring import record_login_failure, record_lockout
from app.utils.rate_limit import limiter, FailureThrottle, client_ip
from app.utils.phone import normalize_phone
from app.services import phone_change as phone_change_svc
from app.services.whatsapp_messages import wipe_secrets_for_recipient
import json
from pydantic import BaseModel
from app.config import _is_production
from app.utils.auth import create_totp_pending_token, verify_totp_pending_token
from app.utils import totp as totp_util
from app.services import totp_enrolment

security = HTTPBearer()
router = APIRouter(prefix="/auth", tags=["auth"])

_staff_otp_throttle = FailureThrottle(max_failures=5, window_seconds=15 * 60)  # wrong reset-code guesses per email
# Wrong passwords are counted per (account, network), so someone elsewhere cannot lock the real user out.
_login_pair_throttle = FailureThrottle(max_failures=5, window_seconds=15 * 60, name="staff_login_pair")
# Network-wide ceiling across all accounts (a hospital's staff share one public IP, so this is generous).
_login_ip_throttle = FailureThrottle(max_failures=20, window_seconds=15 * 60, name="staff_login_ip")
ACCOUNT_FAILURE_CEILING = 50  # wrong passwords for one account from ANY network before the account itself locks
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
_TIMING_HASH = hash_password("timing-equalizer-Aa1")  # used only to equalize login response time

@router.post("/signup", status_code=403)
def signup(request: Request):
    raise HTTPException(status_code=403, detail="Public signup is disabled. Contact your hospital admin.")

@router.get("/captcha", response_model=CaptchaOut)
@limiter.limit("120/minute")
def get_captcha(request: Request):
    code = generate_captcha_code()
    return CaptchaOut(svg=generate_captcha_svg(code), token=create_captcha_token(code))

# Per-IP ceiling is deliberately high: a hospital's staff share one public IP.
# Real brute-force protection is the per-account lockout below (5 wrong
# passwords -> 15 min) plus the single-use captcha on every attempt.
@router.post("/login", response_model=StaffLoginResultOut)
@limiter.limit("60/minute")
def login(request: Request, payload: DoctorLogin, db: Session = Depends(get_db)):
    if not verify_captcha_token(payload.captcha_token, payload.captcha_answer):
        raise HTTPException(status_code=400, detail="Incorrect captcha. Please try again.")

    ip = client_ip(request)
    if _login_ip_throttle.is_blocked(ip):
        raise HTTPException(status_code=429, detail=f"Too many failed sign-in attempts from this network. Please try again in {LOCKOUT_MINUTES} minutes.")

    email = payload.email.lower().strip()
    doctor = db.query(Doctor).filter(Doctor.email == email).first()

    if not doctor:
        # Burn the same time a real password check takes, so response time doesn't
        # reveal whether this email has an account.
        verify_password(payload.password, _TIMING_HASH)
        _login_ip_throttle.record_failure(ip)
        record_login_failure()
        log_action(db, None, action="login_failed", target_type="doctor", target_label="unknown account",
                   details=f"ip={ip}; reason=unknown_account", hospital_id=None)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # Check if account is locked
    if doctor.locked_until and now_ist_naive() < doctor.locked_until:
        minutes_left = int((doctor.locked_until - now_ist_naive()).seconds / 60) + 1
        raise HTTPException(
            status_code=429,
            detail=f"Account temporarily locked. Try again in {minutes_left} minute(s)."
        )

    # Reset lock if lockout period has passed
    if doctor.locked_until and now_ist_naive() >= doctor.locked_until:
        doctor.failed_login_attempts = 0
        doctor.locked_until = None

    # Wrong password. Failures are counted per (account, network): after MAX_FAILED_ATTEMPTS wrong
    # passwords from one network, only that network is locked out of the account for LOCKOUT_MINUTES.
    pair_key = f"{doctor.id}:{ip}"
    if _login_pair_throttle.is_blocked(pair_key):
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed attempts. Please try again in {LOCKOUT_MINUTES} minutes."
        )
    if not verify_password(payload.password, doctor.hashed_password):
        _login_pair_throttle.record_failure(pair_key)
        _login_ip_throttle.record_failure(ip)
        record_login_failure()
        doctor.failed_login_attempts = (doctor.failed_login_attempts or 0) + 1
        if doctor.failed_login_attempts >= ACCOUNT_FAILURE_CEILING:
            doctor.locked_until = now_ist_naive() + timedelta(minutes=LOCKOUT_MINUTES)
            db.commit()
            record_lockout()
            log_action(db, None, action="login_account_locked", target_type="doctor", target_id=doctor.id,
                       target_label=doctor.email, details=f"ip={ip}; reason=too_many_failures_all_networks",
                       hospital_id=doctor.hospital_id)
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed attempts. Account locked for {LOCKOUT_MINUTES} minutes."
            )
        db.commit()
        log_action(db, None, action="login_failed", target_type="doctor", target_id=doctor.id,
                   target_label=doctor.email, details=f"ip={ip}; reason=wrong_password", hospital_id=doctor.hospital_id)
        if _login_pair_throttle.is_blocked(pair_key):
            record_lockout()
            log_action(db, None, action="login_locked_out", target_type="doctor", target_id=doctor.id,
                       target_label=doctor.email, details=f"ip={ip}; reason=too_many_failures_from_this_network",
                       hospital_id=doctor.hospital_id)
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed attempts. Please try again in {LOCKOUT_MINUTES} minutes."
            )
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # Deactivation is only revealed AFTER the password is proven, so the login form
    # can't be used to find out which emails exist or which accounts are switched off.
    if not doctor.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated. Contact your admin.")
    from app.utils.hospital_status import ensure_hospital_status
    if doctor.hospital_id and doctor.hospital and ensure_hospital_status(db, doctor.hospital):
        # Deactivated hospital: the same message as a wrong password, no mention of trial or deactivation.
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # A temporary password works for 7 days only (checked after the password is proven correct).
    if doctor.must_change_password and doctor.temp_password_expires_at and now_ist_naive() > doctor.temp_password_expires_at:
        raise HTTPException(status_code=403, detail="Your temporary password has expired. Ask your admin (or the super admin) for a new one.")

    # Successful login — reset failed attempts
    doctor.failed_login_attempts = 0
    doctor.locked_until = None
    db.commit()
    _login_pair_throttle.reset(pair_key)

    if doctor.role.value == "super_admin" and not _superadmin_2fa_skipped():
        return StaffLoginResultOut(
            status="totp_required" if doctor.totp_enabled else "totp_setup_required",
            totp_token=create_totp_pending_token(doctor.id),
        )

    if doctor.must_change_password:
        # Correct temp password + correct captcha — but this account still
        # needs to set its own password before it gets a real session.
        return StaffLoginResultOut(
            status="needs_password_change",
            setup_token=create_password_setup_token(doctor.id),
        )

    token = create_access_token({"sub": str(doctor.id), "role": doctor.role.value})
    log_action(db, doctor, action="login_success", target_type="doctor", target_id=doctor.id,
               target_label=doctor.email, details=f"ip={ip}", hospital_id=doctor.hospital_id)
    return StaffLoginResultOut(status="success", access_token=token, doctor=doctor)

def _superadmin_2fa_skipped() -> bool:
    return bool(settings.DEV_SKIP_SUPERADMIN_2FA) and not _is_production(settings)


class TotpSetupIn(BaseModel):
    totp_token: str
    enrolment_code: str = ""  # one-time code from scripts/issue_totp_enrolment_code.py, needed for first-time setup


# Wrong enrolment codes are counted per (account, network).
_enrol_throttle = FailureThrottle(max_failures=5, window_seconds=15 * 60, name="totp_enrol")


class TotpCodeIn(BaseModel):
    totp_token: str
    code: str


def _totp_doctor(db: Session, token: str) -> Doctor:
    doctor_id = verify_totp_pending_token(token)
    doctor = db.query(Doctor).filter(Doctor.id == doctor_id).first() if doctor_id else None
    if not doctor or doctor.role.value != "super_admin" or not doctor.is_active:
        raise HTTPException(status_code=401, detail="Your sign-in expired. Please sign in again.")
    if doctor.locked_until and now_ist_naive() < doctor.locked_until:
        raise HTTPException(status_code=429, detail="Account temporarily locked. Try again later.")
    return doctor


def _totp_fail(db: Session, doctor: Doctor):
    doctor.failed_login_attempts = (doctor.failed_login_attempts or 0) + 1
    if doctor.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
        doctor.locked_until = now_ist_naive() + timedelta(minutes=LOCKOUT_MINUTES)
    db.commit()
    raise HTTPException(status_code=400, detail="Incorrect code. Please try again.")


def _totp_secret(doctor: Doctor) -> str:
    secret = totp_util.decrypt_secret(doctor.totp_secret_enc)
    if not secret:
        raise HTTPException(status_code=400, detail="Two-factor data could not be read. Ask the platform owner to run the 2FA recovery script.")
    return secret


def _finish_superadmin_login(doctor: Doctor, backup_codes=None) -> StaffLoginResultOut:
    if doctor.must_change_password:
        return StaffLoginResultOut(
            status="needs_password_change",
            setup_token=create_password_setup_token(doctor.id),
            backup_codes=backup_codes,
        )
    token = create_access_token({"sub": str(doctor.id), "role": doctor.role.value})
    return StaffLoginResultOut(status="success", access_token=token, doctor=doctor, backup_codes=backup_codes)


@router.post("/totp/setup")
@limiter.limit("10/minute")
def totp_setup(request: Request, payload: TotpSetupIn, db: Session = Depends(get_db)):
    """One-time setup screen data: a fresh secret + QR. Only while 2FA is not yet enabled."""
    doctor = _totp_doctor(db, payload.totp_token)
    if doctor.totp_enabled:
        raise HTTPException(status_code=400, detail="Two-factor sign-in is already set up for this account.")
    # First-time enrolment needs the one-time code issued for THIS account, so knowing the password alone is not enough.
    ip = client_ip(request)
    throttle_key = f"{doctor.id}:{ip}"
    if _enrol_throttle.is_blocked(throttle_key):
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again in 15 minutes.")
    if not totp_enrolment.claim_enrolment_code(db, doctor, payload.enrolment_code):
        _enrol_throttle.record_failure(throttle_key)
        log_action(db, doctor, action="totp_enrolment_failed", target_type="doctor", target_id=doctor.id,
                   target_label=doctor.email, details=f"ip={ip}; stage=setup; reason=bad_or_missing_code", hospital_id=None)
        raise HTTPException(status_code=400, detail="The enrolment code is missing, wrong, already used or expired. Ask the platform owner for a new one.")
    _enrol_throttle.reset(throttle_key)
    log_action(db, doctor, action="totp_enrolment_started", target_type="doctor", target_id=doctor.id,
               target_label=doctor.email, details=f"ip={ip}", hospital_id=None)
    secret = totp_util.generate_secret()
    doctor.totp_secret_enc = totp_util.encrypt_secret(secret)
    db.commit()
    return {"secret": secret, "qr_data_uri": totp_util.qr_data_uri(totp_util.provisioning_uri(secret, doctor.email))}


@router.post("/totp/confirm", response_model=StaffLoginResultOut)
@limiter.limit("10/minute")
def totp_confirm(request: Request, payload: TotpCodeIn, db: Session = Depends(get_db)):
    doctor = _totp_doctor(db, payload.totp_token)
    if doctor.totp_enabled or not doctor.totp_secret_enc:
        raise HTTPException(status_code=400, detail="Start the two-factor setup again.")
    enrolment = totp_enrolment.open_enrolment(db, doctor)
    if enrolment is None:
        raise HTTPException(status_code=400, detail="Start the two-factor setup again with an enrolment code.")
    step = totp_util.verify_code(_totp_secret(doctor), payload.code, doctor.totp_last_step)
    if step is None:
        log_action(db, doctor, action="totp_enrolment_failed", target_type="doctor", target_id=doctor.id,
                   target_label=doctor.email, details=f"ip={client_ip(request)}; stage=confirm; reason=wrong_code",
                   hospital_id=None)
        _totp_fail(db, doctor)
    enrolment.used_at = now_ist_naive()  # the enrolment code is now spent
    codes, hashes = totp_util.make_backup_codes()
    doctor.totp_enabled = True
    doctor.totp_last_step = step
    doctor.totp_backup_codes = json.dumps(hashes)
    doctor.failed_login_attempts = 0
    doctor.locked_until = None
    db.commit()
    log_action(db, doctor, action="totp_enabled", target_type="doctor", target_id=doctor.id,
               target_label=doctor.email, hospital_id=None)
    return _finish_superadmin_login(doctor, backup_codes=codes)


@router.post("/login/totp", response_model=StaffLoginResultOut)
@limiter.limit("20/minute")
def totp_login(request: Request, payload: TotpCodeIn, db: Session = Depends(get_db)):
    doctor = _totp_doctor(db, payload.totp_token)
    if not doctor.totp_enabled or not doctor.totp_secret_enc:
        raise HTTPException(status_code=400, detail="Two-factor sign-in is not set up. Sign in again to set it up.")
    code = (payload.code or "").strip()
    plain = code.replace(" ", "")
    used_backup = False
    remaining = None
    if len(plain) == 6 and plain.isdigit():
        step = totp_util.verify_code(_totp_secret(doctor), plain, doctor.totp_last_step)
        if step is None:
            _totp_fail(db, doctor)
        doctor.totp_last_step = step
    else:
        remaining = totp_util.consume_backup_code(code, json.loads(doctor.totp_backup_codes or "[]"))
        if remaining is None:
            _totp_fail(db, doctor)
        doctor.totp_backup_codes = json.dumps(remaining)
        used_backup = True
    doctor.failed_login_attempts = 0
    doctor.locked_until = None
    db.commit()
    if used_backup:
        log_action(db, doctor, action="totp_backup_code_used", target_type="doctor", target_id=doctor.id,
                   target_label=doctor.email, details=f"{len(remaining)} backup codes left", hospital_id=None)
    log_action(db, doctor, action="login_success", target_type="doctor", target_id=doctor.id,
               target_label=doctor.email, details=f"ip={client_ip(request)}; with_2fa=true", hospital_id=None)
    return _finish_superadmin_login(doctor)


class RegenerateBackupCodesIn(BaseModel):
    password: str
    code: str  # a current 6-digit authenticator code (a backup code is not accepted here)


_backup_regen_throttle = FailureThrottle(max_failures=5, window_seconds=15 * 60, name="backup_regen")


@router.post("/totp/backup-codes/regenerate")
@limiter.limit("5/minute")
def regenerate_backup_codes(
    request: Request,
    payload: RegenerateBackupCodesIn,
    current_doctor: Doctor = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Replaces ALL backup codes with a new set (shown once). Needs the password and a current authenticator code."""
    if current_doctor.role.value != "super_admin" or not current_doctor.totp_enabled or not current_doctor.totp_secret_enc:
        raise HTTPException(status_code=400, detail="Two-factor sign-in is not set up for this account.")
    key = str(current_doctor.id)
    ip = client_ip(request)
    if _backup_regen_throttle.is_blocked(key):
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again in 15 minutes.")
    step = None
    if verify_password(payload.password, current_doctor.hashed_password):
        step = totp_util.verify_code(_totp_secret(current_doctor), payload.code, current_doctor.totp_last_step)
    if step is None:
        _backup_regen_throttle.record_failure(key)
        log_action(db, current_doctor, action="totp_backup_codes_regen_failed", target_type="doctor",
                   target_id=current_doctor.id, target_label=current_doctor.email, details=f"ip={ip}", hospital_id=None)
        # 400, not 401: the front end signs the user out on any 401.
        raise HTTPException(status_code=400, detail="Your password or code is incorrect.")
    codes, hashes = totp_util.make_backup_codes()
    current_doctor.totp_backup_codes = json.dumps(hashes)
    current_doctor.totp_last_step = step
    db.commit()
    _backup_regen_throttle.reset(key)
    log_action(db, current_doctor, action="totp_backup_codes_regenerated", target_type="doctor",
               target_id=current_doctor.id, target_label=current_doctor.email, details=f"ip={ip}", hospital_id=None)
    return {"backup_codes": codes}


@router.post("/set-new-password", response_model=Token)
@limiter.limit("30/minute")
def set_new_password(request: Request, payload: SetNewPasswordIn, db: Session = Depends(get_db)):
    # The captcha was already solved at login; the setup token proves that
    # login succeeded with the temporary password (see login()).
    setup_doctor_id = verify_password_setup_token(payload.setup_token)
    if setup_doctor_id is None:
        raise HTTPException(status_code=400, detail="Your session expired. Please sign in again.")

    email = payload.email.lower().strip()
    doctor = db.query(Doctor).filter(Doctor.email == email).first()
    if not doctor or doctor.id != setup_doctor_id:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not doctor.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated. Contact your admin.")

    if not verify_password(payload.old_password, doctor.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not doctor.must_change_password:
        raise HTTPException(status_code=400, detail="This account has already set its password. Please log in normally.")

    if doctor.temp_password_expires_at and now_ist_naive() > doctor.temp_password_expires_at:
        raise HTTPException(status_code=403, detail="Your temporary password has expired. Ask your admin (or the super admin) for a new one.")

    new_password = payload.new_password
    check_password_strength(new_password, doctor.email, doctor.name)
    if new_password == payload.old_password:
        raise HTTPException(status_code=400, detail="New password must be different from the temporary one")

    doctor.hashed_password = hash_password(new_password)
    doctor.must_change_password = False
    doctor.temp_password_expires_at = None
    wipe_secrets_for_recipient(db, recipient_kind="staff", recipient_id=doctor.id)
    doctor.password_changed_at = datetime.utcnow()
    doctor.failed_login_attempts = 0
    doctor.locked_until = None
    db.commit()
    db.refresh(doctor)

    log_action(
        db, doctor,
        action="password_changed_first_login",
        target_type="doctor",
        target_id=doctor.id,
        target_label=f"{doctor.title} {doctor.name}",
        hospital_id=doctor.hospital_id
    )

    token = create_access_token({"sub": str(doctor.id), "role": doctor.role.value})
    return {"access_token": token, "token_type": "bearer", "doctor": doctor}

@router.post("/forgot-password/request")
@limiter.limit("5/minute")
@limiter.limit("30/hour")
def forgot_password_request(request: Request, payload: StaffForgotPasswordRequestIn, db: Session = Depends(get_db)):
    """Admins and staff who already set their own password. The code goes to the hospital's messages list.
    Same answer for every email, so nothing can be learned about who has an account."""
    if not verify_captcha_token(payload.captcha_token, payload.captcha_answer):
        raise HTTPException(status_code=400, detail="Incorrect captcha. Please try again.")
    email = payload.email.lower().strip()
    doctor = db.query(Doctor).filter(Doctor.email == email).first()
    if doctor and is_eligible(doctor):
        issue_staff_reset_code(db, doctor)
    return {"message": "If this email belongs to an account that has already set its password, a code has been prepared."}

@router.post("/forgot-password/verify", response_model=StaffForgotPasswordVerifyOut)
@limiter.limit("10/minute")
@limiter.limit("40/hour")
def forgot_password_verify(request: Request, payload: StaffForgotPasswordVerifyIn, db: Session = Depends(get_db)):
    """Step 2: only the 6-digit code. A wrong, expired or used code always gets the same answer and counts as
    a try (5 per code, and 5 per email per 15 minutes). A correct code opens the "new password" step."""
    email = payload.email.lower().strip()
    if _staff_otp_throttle.is_blocked(email):
        raise HTTPException(status_code=429, detail="Too many wrong attempts. Please try again in 15 minutes.")
    doctor = db.query(Doctor).filter(Doctor.email == email).first()
    if not doctor or not is_eligible(doctor) or not consume_staff_reset_code(db, doctor, payload.otp):
        _staff_otp_throttle.record_failure(email)
        raise HTTPException(status_code=400, detail="Incorrect or expired code")
    _staff_otp_throttle.reset(email)
    return StaffForgotPasswordVerifyOut(reset_token=create_reset_token("staff", doctor.id, doctor.password_changed_at))

@router.post("/forgot-password/reset", response_model=Token)
@limiter.limit("10/minute")
@limiter.limit("40/hour")
def forgot_password_reset(request: Request, payload: StaffForgotPasswordResetIn, db: Session = Depends(get_db)):
    """Step 3: the new password, with the token from step 2 (valid 10 minutes, works once)."""
    doctor_id, stamp = read_reset_token(payload.reset_token, "staff")
    doctor = db.query(Doctor).filter(Doctor.id == doctor_id).first() if doctor_id else None
    if not doctor or not is_eligible(doctor) or stamp != current_stamp(doctor.password_changed_at):
        raise HTTPException(status_code=400, detail="This reset session has expired. Please start again.")
    check_password_strength(payload.new_password, doctor.email, doctor.name)
    doctor.hashed_password = hash_password(payload.new_password)
    doctor.must_change_password = False
    doctor.temp_password_expires_at = None
    doctor.password_changed_at = datetime.utcnow()  # signs out every existing session
    doctor.failed_login_attempts = 0
    doctor.locked_until = None
    wipe_secrets_for_recipient(db, recipient_kind="staff", recipient_id=doctor.id)
    db.commit()
    db.refresh(doctor)
    log_action(
        db, doctor, action="password_reset_with_code", target_type="doctor", target_id=doctor.id,
        target_label=f"{doctor.title} {doctor.name}", hospital_id=doctor.hospital_id
    )
    token = create_access_token({"sub": str(doctor.id), "role": doctor.role.value})
    return {"access_token": token, "token_type": "bearer", "doctor": doctor}

@router.post("/change-password", response_model=Token)
@limiter.limit("10/minute")
def change_password(
    request: Request,
    payload: ChangePasswordIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor),
):
    # 400 (not 401) for a wrong current password: the frontend treats any 401
    # as "session expired" and signs the user out.
    if not verify_password(payload.old_password, current_doctor.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    check_password_strength(payload.new_password, current_doctor.email, current_doctor.name)
    if payload.new_password == payload.old_password:
        raise HTTPException(status_code=400, detail="New password must be different from the current one")

    current_doctor.hashed_password = hash_password(payload.new_password)
    current_doctor.must_change_password = False
    current_doctor.temp_password_expires_at = None
    wipe_secrets_for_recipient(db, recipient_kind="staff", recipient_id=current_doctor.id)
    current_doctor.password_changed_at = datetime.utcnow()
    db.commit()
    db.refresh(current_doctor)

    log_action(
        db, current_doctor,
        action="password_changed",
        target_type="doctor",
        target_id=current_doctor.id,
        target_label=f"{current_doctor.title} {current_doctor.name}",
        hospital_id=current_doctor.hospital_id
    )

    # Every older token (including this session's) is now invalid, so hand
    # back a fresh one for the caller to keep using.
    token = create_access_token({"sub": str(current_doctor.id), "role": current_doctor.role.value})
    return {"access_token": token, "token_type": "bearer", "doctor": current_doctor}

@router.get("/me", response_model=DoctorOut)
def me(current_doctor: Doctor = Depends(get_current_doctor)):
    return current_doctor

@router.patch("/me", response_model=DoctorOut)
def update_me(
    payload: EditMeIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    name = payload.name.strip()
    phone = normalize_phone(payload.phone)
    if not name or len(name) > 100:
        raise HTTPException(status_code=400, detail="Name is required (100 characters max)")
    if not phone:
        raise HTTPException(status_code=400, detail="Contact number is required")
    if len(phone) != 10 or phone[0] not in "6789":
        raise HTTPException(status_code=400, detail="Enter a valid 10-digit mobile number")
    if current_doctor.hospital_id and db.query(Doctor.id).filter(
        Doctor.hospital_id == current_doctor.hospital_id,
        Doctor.id != current_doctor.id,
        Doctor.phone.like(f"%{phone}"),
    ).first():
        raise HTTPException(status_code=400, detail="Another account at this hospital already uses that phone number")

    if normalize_phone(current_doctor.phone or "") != phone:
        phone_change_svc.require_verified(db, current_doctor, "staff", current_doctor.id, phone, payload.phone_change_id)
    _new_reg = (payload.registration_number or "").strip()
    if len(_new_reg) > 50:
        raise HTTPException(status_code=400, detail="Registration number is too long")
    _old_reg = (current_doctor.registration_number or "").strip()
    if current_doctor.role.value == "doctor" and _old_reg and not _new_reg:
        raise HTTPException(status_code=400, detail="Registration number can't be removed once set. It prints on prescriptions.")
    _before = f"name={current_doctor.name!r}, phone={current_doctor.phone!r}, reg={_old_reg!r}"

    current_doctor.name = name
    current_doctor.phone = phone
    current_doctor.registration_number = _new_reg
    if current_doctor.role.value == "doctor" or (current_doctor.role.value == "admin" and current_doctor.is_main_doctor):
        current_doctor.title = "Dr."
    elif payload.title in ("Dr.", "Mr.", "Ms."):
        current_doctor.title = payload.title
    db.commit()
    db.refresh(current_doctor)

    log_action(
        db, current_doctor,
        action="self_details_updated",
        target_type="doctor",
        target_id=current_doctor.id,
        target_label=f"{current_doctor.title} {current_doctor.name}",
        hospital_id=current_doctor.hospital_id,
        details=f"Before: {_before}. After: name={name!r}, phone={phone!r}, reg={_new_reg!r}"
    )
    return current_doctor

MAX_SESSION_HOURS = 12  # one shift; after this the person signs in again


@router.post("/refresh")
@limiter.limit("30/minute")
def refresh_session(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    current_doctor: Doctor = Depends(get_current_doctor),
):
    """Sliding session: swaps a still-valid token for a fresh 60-minute one.
    The original sign-in time travels with it ("oiat") so a session can never
    be stretched past MAX_SESSION_HOURS."""
    payload = decode_access_token(credentials.credentials) or {}
    started = payload.get("oiat") or payload.get("iat")
    if not started or datetime.utcnow().timestamp() - float(started) > MAX_SESSION_HOURS * 3600:
        raise HTTPException(status_code=401, detail="Session ended. Please sign in again.")
    token = create_access_token({
        "sub": str(current_doctor.id),
        "role": current_doctor.role.value,
        "oiat": int(started),
    })
    return {"access_token": token}


@router.post("/logout")
def logout(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    current_doctor: Doctor = Depends(get_current_doctor),
    db: Session = Depends(get_db)
):
    blacklist_token(credentials.credentials, db)
    log_action(db, current_doctor, action="logout", target_type="doctor", target_id=current_doctor.id,
               target_label=current_doctor.email, details=f"ip={client_ip(request)}",
               hospital_id=current_doctor.hospital_id)
    return {"message": "Logged out successfully"}