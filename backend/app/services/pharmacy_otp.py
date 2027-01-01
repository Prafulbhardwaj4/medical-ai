"""OTP to the pharmacy's registered mobile, required before its address changes. Uses the phone-change codes."""
import secrets
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func

from app.models.phone_change_code import PhoneChangeCode
from app.services import phone_change as pc
from app.utils.timezone import now_ist_naive


def send_to_registered(db, user, mobile) -> int:
    phone, now = pc.clean_new_phone(mobile), now_ist_naive()
    recent = db.query(func.count(PhoneChangeCode.id)).filter(
        PhoneChangeCode.requested_by_id == user.id, PhoneChangeCode.created_at >= now - timedelta(hours=1)).scalar()
    if recent >= pc.MAX_CODES_PER_HOUR:
        raise HTTPException(status_code=429, detail="otp_limit")
    code = f"{secrets.randbelow(1_000_000):06d}"
    expires = now + timedelta(minutes=pc.wa.OTP_VALID_MINUTES)
    full, masked = pc.wa.build_forgot_otp(code)
    try:
        pc.wa.enqueue_message(
            db, template_key=pc.wa.T_FORGOT_OTP, text=full, masked_text=masked, secret=True,
            visibility=pc.wa.VIS_ADMIN_SUPER, expires_at=expires, hospital_id=user.hospital_id,
            recipient_kind="staff", recipient_id=user.id, recipient_name=user.name,
            recipient_role=user.role.value, recipient_phone=phone, created_by=user.id)
        row = PhoneChangeCode(requested_by_id=user.id, subject_kind="staff", subject_id=user.id, new_phone=phone,
                              code_hash=pc.hash_code(user.id, code), expires_at=expires, created_at=now)
        db.add(row)
        db.commit()
    except pc.wa.SecretKeyMissing:
        db.rollback()
        raise HTTPException(status_code=503, detail="otp_unavailable")
    return row.id