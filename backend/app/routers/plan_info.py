from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.utils.auth import get_current_doctor
from app.utils.hospital_status import days_to_plan_end, plan_end_banner, plan_phase
from app.utils.plan_gate import plan_usage

router = APIRouter(prefix="/plan", tags=["plan"])


@router.get("/me")
def my_plan(db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    """Everything the frontend needs to show only what this hospital's plan includes."""
    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first() if current_doctor.hospital_id else None
    if not hospital:
        raise HTTPException(status_code=400, detail="No hospital for this account")
    data = plan_usage(db, hospital)
    data.update({
        "is_trial": bool(hospital.is_trial),
        "trial_ends_at": hospital.trial_ends_at.isoformat() if hospital.trial_ends_at else None,
        "plan_start_date": hospital.plan_start_date.isoformat() if hospital.plan_start_date else None,
        "plan_end_date": hospital.plan_end_date.isoformat() if hospital.plan_end_date else None,
        "phase": plan_phase(hospital),
        "days_to_plan_end": days_to_plan_end(hospital),
        "show_plan_end_banner": plan_end_banner(hospital),
        "chat_retention_days": hospital.chat_retention_days,
    })
    return data