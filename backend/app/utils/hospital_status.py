"""Trial and plan lifecycle. One place decides if a hospital is still allowed to work.

Trial: ends after trial_ends_at OR when the 1,000-credit pool is used up, whichever is first -> deactivated.
Paid plan (current rule kept): the scribe stops at plan end, everything else works for GRACE_DAYS, then deactivated.
Data is never erased."""
from datetime import timedelta

from app.models.credits import HospitalWallet
from app.models.hospital import Hospital
from app.utils.audit import stage_action
from app.utils.superadmin_events import record_superadmin_event
from app.utils.timezone import now_ist_naive

GRACE_DAYS = 3        # days after plan end that non-scribe features keep working
NOTICE_DAYS = 15      # banner for the hospital admin, notification for the super admin


def plan_phase(hospital, now=None) -> str:
    """trial | not_started | active | grace | ended"""
    now = now or now_ist_naive()
    if hospital.is_trial:
        return "ended" if (hospital.trial_ends_at and now >= hospital.trial_ends_at) else "trial"
    if hospital.plan_start_date and now < hospital.plan_start_date:
        return "not_started"
    end = hospital.plan_end_date
    if end is None or now < end:
        return "active"
    if now < end + timedelta(days=GRACE_DAYS + 1):
        return "grace"
    return "ended"


def scribe_period_active(hospital, now=None) -> bool:
    """The scribe stops the moment the trial or the plan year ends (no grace for the scribe)."""
    now = now or now_ist_naive()
    if hospital.is_trial:
        return bool(hospital.trial_ends_at) and now < hospital.trial_ends_at
    if hospital.plan_start_date and now < hospital.plan_start_date:
        return False
    return hospital.plan_end_date is not None and now < hospital.plan_end_date


def days_to_plan_end(hospital, now=None):
    now = now or now_ist_naive()
    end = hospital.trial_ends_at if hospital.is_trial else hospital.plan_end_date
    return None if end is None else (end.date() - now.date()).days


def plan_end_banner(hospital, now=None) -> bool:
    """True for the hospital admin's banner: a paid plan ending within 15 days (or in its grace days)."""
    if hospital.is_trial:
        return False
    days = days_to_plan_end(hospital, now)
    return days is not None and days <= NOTICE_DAYS and plan_phase(hospital, now) in ("active", "grace")


def _trial_credits_exhausted(db, hospital) -> bool:
    wallet = db.query(HospitalWallet).filter(HospitalWallet.hospital_id == hospital.id).first()
    return bool(wallet and wallet.scribe_mode != "none" and (wallet.pool_remaining_units or 0) <= 0)


def deactivate_hospital(db, hospital, reason: str, now=None):
    now = now or now_ist_naive()
    hospital.is_active = False
    hospital.deactivation_reason = reason
    hospital.deactivated_at = now
    stage_action(db, None, "hospital_auto_deactivated" if reason != "manual" else "hospital_deactivated",
                 "hospital", hospital.id, hospital.name, f"Reason: {reason}", hospital_id=hospital.id)
    record_superadmin_event(db, hospital, "hospital_deactivated", f"deactivated:{hospital.id}:{now:%Y-%m-%d}",
                            "Hospital deactivated", f"{hospital.name} was deactivated ({reason.replace('_', ' ')}).",
                            severity="warning")
    db.commit()


def ensure_hospital_status(db, hospital, now=None) -> bool:
    """True = treat this hospital as deactivated. Deactivates it on the spot when a trial or plan has ended.
    Called at login, on every authenticated request, on credit use and by the nightly sweep."""
    if hospital is None or not hospital.is_active:
        return True
    now = now or now_ist_naive()
    phase = plan_phase(hospital, now)
    reason = None
    if hospital.is_trial:
        if phase == "ended" or _trial_credits_exhausted(db, hospital):
            reason = "trial_ended"
    elif phase == "ended":
        reason = "plan_ended"
    if reason is None:
        return False
    deactivate_hospital(db, hospital, reason, now)
    return True


def run_status_sweep(db, now=None) -> dict:
    """Nightly: deactivate ended trials/plans, and tell the super admin once when a plan is 15 days from its end."""
    now = now or now_ist_naive()
    deactivated = notified = 0
    for hospital in db.query(Hospital).filter(Hospital.is_active == True).all():  # noqa: E712
        if ensure_hospital_status(db, hospital, now):
            deactivated += 1
            continue
        if hospital.is_trial or hospital.plan_end_date is None:
            continue
        days = days_to_plan_end(hospital, now)
        if days is not None and 0 <= days <= NOTICE_DAYS:
            stored = record_superadmin_event(
                db, hospital, "plan_ending", f"plan_end_15:{hospital.id}:{hospital.plan_end_date:%Y-%m-%d}",
                "Plan ending soon", f"{hospital.name}: plan ends on {hospital.plan_end_date:%d %b %Y} ({days} days left).")
            if stored:
                hospital.plan_end_notice_sent_at = now
                db.commit()
                notified += 1
    return {"deactivated": deactivated, "notified": notified}