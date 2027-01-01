"""Once a day: trial alerts from day 80 until switched off, and clean-up of old signup codes."""
from datetime import timedelta

from app.models.hospital import Hospital
from app.models.notification import Notification
from app.models.pharmacy import PharmacyProfile, PharmacySignup
from app.utils.superadmin_events import record_superadmin_event
from app.utils.timezone import now_ist_naive


def run(db, now=None) -> int:
    now = now or now_ist_naive()
    sent = 0
    rows = db.query(PharmacyProfile, Hospital).join(Hospital, Hospital.id == PharmacyProfile.hospital_id).filter(
        Hospital.is_active == True, PharmacyProfile.status.in_(("trial", "grace")),  # noqa: E712
        PharmacyProfile.trial_banner_off == False,  # noqa: E712
        PharmacyProfile.trial_start <= now - timedelta(days=79)).all()
    for p, h in rows:
        left = max((p.trial_end - now).days, 0) if p.trial_end else 0
        key = f"pharmacy_trial:{h.id}:{now.date().isoformat()}"
        english = f"Free trial: {left} days left." if left else "Free trial has ended."
        hindi = f"Free trial के {left} दिन बाकी हैं।" if left else "Free trial खत्म हो गया है।"
        if record_superadmin_event(db, h, "pharmacy_trial", key, f"Pharmacy trial: {h.name}",
                                   f"{english} Contact: {p.mobile}"):
            db.add(Notification(hospital_id=h.id, source_key=key, type="pharmacy_trial", severity="warning",
                                title="Free trial", message=f"{english} / {hindi}"))
            sent += 1
    db.query(PharmacySignup).filter(
        PharmacySignup.used_at.is_(None), PharmacySignup.created_at < now - timedelta(days=2)
    ).delete(synchronize_session=False)
    db.commit()
    return sent