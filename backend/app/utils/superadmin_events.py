"""Stores Super Admin notifications once each (unique dedupe key). The caller commits."""
from sqlalchemy.exc import IntegrityError

from app.models.superadmin_event import SuperAdminEvent


def record_superadmin_event(db, hospital, event_type, dedupe_key, title, message, severity="warning") -> bool:
    """True if newly stored, False if this dedupe key already exists."""
    if db.query(SuperAdminEvent.id).filter(SuperAdminEvent.dedupe_key == dedupe_key).first():
        return False
    try:
        with db.begin_nested():
            db.add(SuperAdminEvent(hospital_id=hospital.id, dedupe_key=dedupe_key, event_type=event_type,
                                   severity=severity, title=title, message=message))
            db.flush()
    except IntegrityError:
        return False
    return True