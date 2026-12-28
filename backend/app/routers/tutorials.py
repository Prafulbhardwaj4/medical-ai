from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from app.database import get_db
from app.models.doctor import Doctor
from app.models.tutorial_step import TutorialStep
from app.models.tutorial_progress import TutorialProgress
from app.schemas.tutorial import TutorialStepOut, TutorialStatusOut
from app.utils.auth import get_current_doctor
from app.utils.timezone import now_ist_naive
try:
    from app.utils.portal_auth import get_current_patient_account
except ImportError:
    get_current_patient_account = None  # swap the import above to your actual dependency name

router = APIRouter(prefix="/tutorials", tags=["tutorials"])


# NOTE: the literal /status/... routes MUST be declared before the
# parameterized /{role}/{page} route below. Starlette matches routes in
# declaration order, and "/status/staff" structurally matches
# "/{role}/{page}" too (role="status", page="staff") — so if the generic
# route came first, it would silently swallow every /status/* request,
# returning an empty steps list instead of a real completion flag. That
# was the actual cause of the tutorial re-showing on every reload: the
# frontend read `.completed` off an array (always undefined/falsy), not a
# real status object.
@router.get("/status/staff", response_model=TutorialStatusOut)
def get_staff_tutorial_status(page: Optional[str] = None, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    role = current_doctor.role.value
    q = db.query(TutorialProgress).filter(
        TutorialProgress.subject_type == "doctor",
        TutorialProgress.subject_id == current_doctor.id,
        TutorialProgress.role == role,
    )
    q = q.filter(TutorialProgress.page == page) if page else q.filter(TutorialProgress.page.is_(None))
    done = q.first()
    return {"role": role, "completed": bool(done)}


@router.post("/status/staff/complete")
def complete_staff_tutorial(page: Optional[str] = None, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Skip and finish both call this — there is no distinction between
    them once acted on. Idempotent: calling it again is a no-op, not an
    error, since a user might replay the tutorial from Settings and finish
    it again. Scoped by page now, not just role — each tab gets its own
    completion flag."""
    role = current_doctor.role.value
    q = db.query(TutorialProgress).filter(
        TutorialProgress.subject_type == "doctor",
        TutorialProgress.subject_id == current_doctor.id,
        TutorialProgress.role == role,
    )
    q = q.filter(TutorialProgress.page == page) if page else q.filter(TutorialProgress.page.is_(None))
    existing = q.first()
    if not existing:
        db.add(TutorialProgress(subject_type="doctor", subject_id=current_doctor.id, role=role, page=page, completed_at=now_ist_naive()))
        db.commit()
    return {"message": "Tutorial marked complete"}


def get_tutorial_steps(role: str, page: str, db: Session = Depends(get_db)):
    """No auth requirement beyond just being logged in somewhere — tutorial
    content itself isn't hospital-scoped or sensitive, it's the same
    static walkthrough content for every account of a given role."""
    steps = (
        db.query(TutorialStep)
        .filter(TutorialStep.role == role, TutorialStep.page == page, TutorialStep.is_active == True)  # noqa: E712
        .order_by(TutorialStep.step_order.asc())
        .all()
    )
    return steps


if get_current_patient_account:
    def _patient_progress(db: Session, account_id: int, page: Optional[str]):
        q = db.query(TutorialProgress).filter(
            TutorialProgress.subject_type == "patient_account",
            TutorialProgress.subject_id == account_id,
            TutorialProgress.role == "patient",
        )
        return (q.filter(TutorialProgress.page == page) if page else q.filter(TutorialProgress.page.is_(None))).first()

    # Scoped by page, like staff: finishing the Home tour must not mark the Appointments tour as seen
    @router.get("/status/patient", response_model=TutorialStatusOut)
    def get_patient_tutorial_status(page: Optional[str] = None, account=Depends(get_current_patient_account), db: Session = Depends(get_db)):
        return {"role": "patient", "completed": bool(_patient_progress(db, account.id, page))}

    @router.post("/status/patient/complete")
    def complete_patient_tutorial(page: Optional[str] = None, account=Depends(get_current_patient_account), db: Session = Depends(get_db)):
        if not _patient_progress(db, account.id, page):
            db.add(TutorialProgress(subject_type="patient_account", subject_id=account.id, role="patient", page=page, completed_at=now_ist_naive()))
            db.commit()
        return {"message": "Tutorial marked complete"}


# Registered last on purpose: "/{role}/{page}" would otherwise swallow "/status/patient".
router.add_api_route("/{role}/{page}", get_tutorial_steps, methods=["GET"], response_model=List[TutorialStepOut])