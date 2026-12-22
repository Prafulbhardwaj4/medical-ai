"""Phone-number change check. A phone number (a staff account's or a patient's) changes only after a 6-digit
code, sent by WhatsApp to the NEW number with the existing verification-code template, is entered.

Flow: POST /phone-change/send  ->  POST /phone-change/verify  ->  the edit request carries `phone_change_id`.
The code is valid 10 minutes with 5 tries. A verified code can be used once, within 20 minutes. Only an HMAC of
the code is stored; the readable code exists only in the encrypted WhatsApp message and is deleted once verified."""
import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.models.phone_change_code import PhoneChangeCode
from app.services import whatsapp_messages as wa
from app.utils.phone import normalize_phone
from app.utils.roles import effective_role
from app.utils.timezone import now_ist_naive

MAX_ATTEMPTS = 5
MAX_CODES_PER_HOUR = 6
USE_WITHIN_MINUTES = 20
PATIENT_EDIT_ROLES = ("receptionist", "doctor", "nurse", "assistant")  # same people who may edit a patient


def hash_code(requester_id: int, code: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"phone-change-v1:{requester_id}:{code}".encode(), hashlib.sha256).hexdigest()


def clean_new_phone(phone) -> str:
    p = normalize_phone(phone or "")
    if len(p) != 10 or p[0] not in "6789":
        raise HTTPException(status_code=400, detail="Enter a valid 10-digit mobile number")
    return p


def load_subject(db: Session, actor: Doctor, kind: str, subject_id: int):
    """Returns the Doctor or Patient whose number changes, after checking that `actor` may edit it."""
    role = actor.role.value
    if kind == "staff":
        subject = db.query(Doctor).filter(Doctor.id == subject_id).first()
        if not subject:
            raise HTTPException(status_code=404, detail="Account not found")
        if subject.id == actor.id:
            return subject
        if role == "super_admin" and subject.role.value != "super_admin":
            return subject
        if role == "admin" and subject.hospital_id == actor.hospital_id and subject.role.value != "super_admin":
            return subject
        raise HTTPException(status_code=403, detail="Not authorized for this action")
    if kind == "patient":
        if effective_role(actor) not in PATIENT_EDIT_ROLES:
            raise HTTPException(status_code=403, detail="Patient details are edited by doctors. Admins can switch to Doctor view.")
        subject = db.query(Patient).filter(Patient.id == subject_id, Patient.hospital_id == actor.hospital_id).first()
        if not subject:
            raise HTTPException(status_code=404, detail="Patient not found")
        return subject
    raise HTTPException(status_code=400, detail="Invalid request")


def send_code(db: Session, actor: Doctor, kind: str, subject_id: int, new_phone) -> PhoneChangeCode:
    subject = load_subject(db, actor, kind, subject_id)
    phone = clean_new_phone(new_phone)
    if normalize_phone(subject.phone or "") == phone:
        raise HTTPException(status_code=400, detail="That is already the current number")
    if kind == "staff" and subject.hospital_id and db.query(Doctor.id).filter(
        Doctor.hospital_id == subject.hospital_id, Doctor.id != subject.id, Doctor.phone.like(f"%{phone}"),
    ).first():
        raise HTTPException(status_code=400, detail="Another account at this hospital already uses that phone number")
    now = now_ist_naive()
    recent = db.query(func.count(PhoneChangeCode.id)).filter(
        PhoneChangeCode.requested_by_id == actor.id, PhoneChangeCode.created_at >= now - timedelta(hours=1)
    ).scalar() or 0
    if recent >= MAX_CODES_PER_HOUR:
        raise HTTPException(status_code=429, detail="Too many codes requested. Please try again in an hour.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    expires = now + timedelta(minutes=wa.OTP_VALID_MINUTES)
    try:
        with db.begin_nested():
            wa.wipe_secrets_for_recipient(db, recipient_kind=kind, recipient_id=subject.id, template_keys=[wa.T_FORGOT_OTP])
            db.query(PhoneChangeCode).filter(
                PhoneChangeCode.requested_by_id == actor.id, PhoneChangeCode.subject_kind == kind,
                PhoneChangeCode.subject_id == subject.id, PhoneChangeCode.used == False,  # noqa: E712
            ).update({PhoneChangeCode.used: True}, synchronize_session=False)
            full, masked = wa.build_forgot_otp(code)
            wa.enqueue_message(
                db, template_key=wa.T_FORGOT_OTP, text=full, masked_text=masked, secret=True,
                visibility=wa.VIS_ADMIN_SUPER, expires_at=expires, hospital_id=subject.hospital_id,
                recipient_kind=kind, recipient_id=subject.id,
                recipient_name=(f"{getattr(subject, 'title', '') or ''} {subject.name}").strip(),
                recipient_role=(subject.role.value if kind == "staff" else "patient"), recipient_phone=phone,
                created_by=actor.id,
            )
            row = PhoneChangeCode(
                requested_by_id=actor.id, subject_kind=kind, subject_id=subject.id, new_phone=phone,
                code_hash=hash_code(actor.id, code), expires_at=expires, created_at=now,
            )
            db.add(row)
        db.commit()
    except wa.SecretKeyMissing:
        db.rollback()
        raise HTTPException(status_code=503, detail="We cannot send the code right now. Please try again later.")
    return row


def verify_code(db: Session, actor: Doctor, change_id: int, code) -> bool:
    """True only for the right, unexpired code of this person's own request. Every try is counted BEFORE it
    is compared, so parallel guesses cannot get past 5."""
    code = (code or "").strip()
    if not re.fullmatch(r"\d{6}", code):
        return False
    now = now_ist_naive()
    row = db.query(PhoneChangeCode).filter(
        PhoneChangeCode.id == change_id, PhoneChangeCode.requested_by_id == actor.id,
        PhoneChangeCode.used == False, PhoneChangeCode.verified == False,  # noqa: E712
        PhoneChangeCode.expires_at > now,
    ).first()
    if row is None:
        return False
    counted = db.query(PhoneChangeCode).filter(
        PhoneChangeCode.id == row.id, PhoneChangeCode.verified == False,  # noqa: E712
        PhoneChangeCode.attempts < MAX_ATTEMPTS,
    ).update({PhoneChangeCode.attempts: PhoneChangeCode.attempts + 1}, synchronize_session=False)
    db.commit()
    if counted != 1:
        return False
    if not hmac.compare_digest(hash_code(actor.id, code), row.code_hash):
        return False
    row.verified = True
    wa.wipe_secrets_for_recipient(db, recipient_kind=row.subject_kind, recipient_id=row.subject_id, template_keys=[wa.T_FORGOT_OTP])
    db.commit()
    return True


def require_verified(db: Session, actor: Doctor, kind: str, subject_id: int, new_phone, change_id) -> None:
    """Call from the edit endpoint when the number changes. Raises 400 unless this exact change was verified.
    Marks the code used; the caller's commit saves it together with the edit."""
    phone = clean_new_phone(new_phone)
    row = None
    if change_id:
        row = db.query(PhoneChangeCode).filter(
            PhoneChangeCode.id == change_id, PhoneChangeCode.requested_by_id == actor.id,
            PhoneChangeCode.subject_kind == kind, PhoneChangeCode.subject_id == subject_id,
            PhoneChangeCode.new_phone == phone, PhoneChangeCode.verified == True,  # noqa: E712
            PhoneChangeCode.used == False,  # noqa: E712
            PhoneChangeCode.created_at >= now_ist_naive() - timedelta(minutes=USE_WITHIN_MINUTES),
        ).first()
    if row is None:
        raise HTTPException(status_code=400, detail="Verify the new phone number first. A 6-digit code is sent to it by WhatsApp.")
    row.used = True