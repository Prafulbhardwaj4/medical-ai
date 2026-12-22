"""Phone-number change codes (see services/phone_change.py)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.doctor import Doctor
from app.services import phone_change as pc
from app.utils.auth import get_current_doctor
from app.utils.rate_limit import limiter
from app.utils.text_safety import SafeTextModel

router = APIRouter(prefix="/phone-change", tags=["phone-change"])


class PhoneChangeSendIn(SafeTextModel):
    subject_kind: Literal["staff", "patient"]
    subject_id: int
    new_phone: str = Field(max_length=20)


class PhoneChangeVerifyIn(SafeTextModel):
    request_id: int
    code: str = Field(max_length=10)


@router.post("/send")
@limiter.limit("10/hour")
def send_code(request: Request, body: PhoneChangeSendIn, db: Session = Depends(get_db),
              current_doctor: Doctor = Depends(get_current_doctor)):
    row = pc.send_code(db, current_doctor, body.subject_kind, body.subject_id, body.new_phone)
    return {"request_id": row.id, "valid_minutes": pc.wa.OTP_VALID_MINUTES}


@router.post("/verify")
@limiter.limit("30/hour")
def verify_code(request: Request, body: PhoneChangeVerifyIn, db: Session = Depends(get_db),
                current_doctor: Doctor = Depends(get_current_doctor)):
    if not pc.verify_code(db, current_doctor, body.request_id, body.code):
        raise HTTPException(status_code=400, detail="That code is not right or has expired.")
    return {"verified": True, "phone_change_id": body.request_id}