"""Server-side plan enforcement. The UI hides things; this is the real gate (403 with a clear message)."""
from fastapi import Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.admission_room import AdmissionRoom
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.plan import FacilityLimit, Plan, PlanFeature, PlanRole
from app.utils.auth import get_current_doctor

MB = 1024 * 1024
GB = 1024 * MB
DOCTOR_ROLES = ("admin", "doctor")                 # the admin is doctor 1 and counts toward the doctor limit
NON_STAFF_ROLES = ("admin", "doctor", "super_admin")


def _forbid(message: str):
    raise HTTPException(status_code=403, detail=message)


def _hospital(db: Session, hospital_id):
    return db.query(Hospital).filter(Hospital.id == hospital_id).first() if hospital_id else None


def plan_features(db: Session, hospital) -> set:
    if hospital and hospital.facility_type == "pharmacy" and not hospital.plan_id:
        return {"pharmacy"}  # pharmacy plans are not decided yet; lifecycle rules limit access instead
    if not hospital or not hospital.plan_id:
        return set()  # no plan = nothing is allowed (fails closed)
    rows = db.query(PlanFeature.feature_key).filter(PlanFeature.plan_id == hospital.plan_id).all()
    return {r[0] for r in rows}


def plan_roles(db: Session, hospital) -> set:
    if hospital and hospital.facility_type == "pharmacy" and not hospital.plan_id:
        return {"pharmacy"}  # pharmacists only, with no login limit
    if not hospital or not hospital.plan_id:
        return set()
    rows = db.query(PlanRole.role).filter(PlanRole.plan_id == hospital.plan_id).all()
    return {r[0] for r in rows}


def creatable_roles(db: Session, hospital) -> list:
    """Roles a hospital admin may create (admins are only ever created by the super admin)."""
    return sorted(r for r in plan_roles(db, hospital) if r != "admin")


def facility_limits(db: Session, hospital):
    if not hospital:
        return None
    return db.query(FacilityLimit).filter(FacilityLimit.facility_type == hospital.facility_type).first()


def hospital_has_feature(db: Session, hospital_id, feature_key: str) -> bool:
    """Non-raising check, for places that must silently skip a feature instead of returning 403."""
    return feature_key in plan_features(db, _hospital(db, hospital_id))


def radiology_enabled() -> bool:
    from app.config import settings
    return bool(settings.RADIOLOGY_ENABLED)


def require_radiology_enabled(current_doctor: Doctor = Depends(get_current_doctor)):
    """Runs after login (anonymous callers still get 401). 404 while RADIOLOGY_ENABLED is false."""
    if not radiology_enabled():
        raise HTTPException(status_code=404, detail="Radiology is not enabled")


def require_feature(feature_key: str, label: str):
    """Use as Depends(require_feature("ipd", "IPD / Admissions")), on a route or a whole router."""
    def _dependency(current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
        if not hospital_has_feature(db, current_doctor.hospital_id, feature_key):
            _forbid(f"{label} is not included in your plan.")
    return _dependency


# ---------- accounts ----------

def count_doctors(db: Session, hospital_id: int, exclude_id=None) -> int:
    q = db.query(func.count(Doctor.id)).filter(
        Doctor.hospital_id == hospital_id, Doctor.is_active == True,  # noqa: E712
        Doctor.role.in_(["admin", "doctor"]),
    )
    if exclude_id:
        q = q.filter(Doctor.id != exclude_id)
    return q.scalar() or 0


def count_staff_users(db: Session, hospital_id: int, exclude_id=None) -> int:
    """All active accounts of the hospital except doctors (and the admin, who is doctor 1)."""
    q = db.query(func.count(Doctor.id)).filter(
        Doctor.hospital_id == hospital_id, Doctor.is_active == True,  # noqa: E712
        ~Doctor.role.in_(list(NON_STAFF_ROLES)),
    )
    if exclude_id:
        q = q.filter(Doctor.id != exclude_id)
    return q.scalar() or 0


def check_role_allowed(db: Session, hospital, role: str, actor_role: str):
    """Is this role creatable here, by this actor? Admin hospital creators only get roles their plan includes."""
    if role == "super_admin":
        _forbid("This role cannot be created here.")
    if role == "admin":
        if actor_role != "super_admin":
            _forbid("Only the super admin can create admin accounts.")
        taken = db.query(Doctor.id).filter(
            Doctor.hospital_id == hospital.id, Doctor.role == "admin", Doctor.is_active == True,  # noqa: E712
        ).first()
        if taken:
            raise HTTPException(status_code=400, detail="This hospital already has an active admin. Deactivate it first.")
        return
    if role not in plan_roles(db, hospital):
        _forbid(f"{role.replace('_', ' ').title()} accounts are not included in your plan.")


def check_capacity(db: Session, hospital, role: str, exclude_id=None):
    """Doctor-count and staff-user limits. Also used when a deactivated account is switched back on."""
    if role in DOCTOR_ROLES:
        allowed = hospital.doctors_allowed or 0
        if count_doctors(db, hospital.id, exclude_id) + 1 > allowed:
            _forbid(f"Your plan includes {allowed} doctor{'s' if allowed != 1 else ''}. "
                    "Ask the super admin to add a doctor to your plan.")
        return
    limits = facility_limits(db, hospital)
    cap = limits.max_staff_users if limits else None
    if cap is not None and count_staff_users(db, hospital.id, exclude_id) + 1 > cap:
        _forbid(f"Your plan allows up to {cap} staff users.")


def check_can_add_account(db: Session, hospital, role: str, actor_role: str):
    check_role_allowed(db, hospital, role, actor_role)
    check_capacity(db, hospital, role)


def validate_doctors_allowed(db: Session, facility_type: str, n: int):
    """Number of doctors set by the super admin: the type's included count, or one more."""
    lim = db.query(FacilityLimit).filter(FacilityLimit.facility_type == facility_type).first()
    if not lim or n < lim.included_doctors or n > lim.max_doctors:
        raise HTTPException(status_code=400, detail=f"Doctors must be between {lim.included_doctors} and {lim.max_doctors} for this hospital type.")


# ---------- beds, storage, file size ----------

def beds_in_use(db: Session, hospital_id: int) -> int:
    return db.query(func.coalesce(func.sum(AdmissionRoom.beds_count), 0)).filter(
        AdmissionRoom.hospital_id == hospital_id).scalar() or 0


def check_beds(db: Session, hospital_id: int, delta: int):
    """delta = beds being added (new room: its beds; edited room: new minus old)."""
    if delta <= 0:
        return
    hospital = _hospital(db, hospital_id)
    limits = facility_limits(db, hospital)
    cap = limits.max_beds if limits else 0
    if cap is None:
        return  # unlimited
    used = beds_in_use(db, hospital_id)
    if used + delta > cap:
        _forbid(f"Your plan allows up to {cap} beds. You already have {used}.")


def check_upload(db: Session, hospital_id: int, size_bytes: int, record: bool = False):
    """10 MB per file and the plan's total storage. record=True also adds the size to the hospital's usage."""
    hospital = _hospital(db, hospital_id)
    limits = facility_limits(db, hospital)
    if not hospital or not limits:
        _forbid("Uploads are not available.")
    if size_bytes > limits.max_file_mb * MB:
        _forbid(f"File is too large. The limit is {limits.max_file_mb} MB per file.")
    if (hospital.storage_used_bytes or 0) + size_bytes > limits.storage_gb * GB:
        _forbid(f"Your plan's {limits.storage_gb} GB storage is full.")
    if record:
        hospital.storage_used_bytes = (hospital.storage_used_bytes or 0) + size_bytes


# ---------- one summary for the UI ----------

def plan_usage(db: Session, hospital) -> dict:
    limits = facility_limits(db, hospital)
    plan = db.query(Plan).filter(Plan.id == hospital.plan_id).first() if hospital.plan_id else None
    return {
        "facility_type": hospital.facility_type,
        "facility_label": limits.label if limits else hospital.facility_type,
        "plan": {"code": plan.code, "name": plan.name, "scribe_mode": plan.scribe_mode} if plan else None,
        "features": sorted(plan_features(db, hospital)),
        "creatable_roles": creatable_roles(db, hospital),
        "limits": {
            "doctors": hospital.doctors_allowed,
            "beds": limits.max_beds if limits else 0,
            "staff_users": limits.max_staff_users if limits else None,
            "storage_gb": limits.storage_gb if limits else 0,
            "max_file_mb": limits.max_file_mb if limits else 10,
        },
        "usage": {
            "doctors": count_doctors(db, hospital.id),
            "staff_users": count_staff_users(db, hospital.id),
            "beds": beds_in_use(db, hospital.id),
            "storage_bytes": hospital.storage_used_bytes or 0,
        },
    }