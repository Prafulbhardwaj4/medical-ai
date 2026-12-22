from contextvars import ContextVar

from fastapi import Depends, HTTPException
from app.utils.auth import get_current_doctor


# "Switch to Doctor": the admin account is the hospital's main doctor. The browser sends X-Act-As: doctor while the
# admin works in doctor view; main.py's middleware turns that header into this per-request flag.
# The flag grants nothing by itself: effective_role() only honours it for the admin role.
ACTING_AS_DOCTOR = ContextVar("acting_as_doctor", default=False)


def effective_role(account) -> str:
    """Role to use for permission checks: the account's role, except an admin working in doctor view."""
    role = account.role.value
    if role == "admin" and ACTING_AS_DOCTOR.get():
        return "doctor"
    return role


def require_roles(*roles):
    """Shared role gate. Use as Depends(require_roles("admin")), or call
    inline as require_roles("admin")(current_doctor). Same 403 as the old inline checks."""
    allowed = set(roles)

    def _dependency(current_doctor=Depends(get_current_doctor)):
        if current_doctor.role.value not in allowed and effective_role(current_doctor) not in allowed:
            raise HTTPException(status_code=403, detail="Not authorized")
        return current_doctor

    return _dependency


require_super_admin = require_roles("super_admin")

# Staff who may see admitted-patient (IPD) records. Lab, pharmacy and radiology screens never open these.
ADMISSION_ROLES = ("doctor", "nurse", "receptionist", "assistant", "admin")