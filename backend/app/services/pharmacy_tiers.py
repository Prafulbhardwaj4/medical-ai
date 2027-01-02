"""Pharmacy tiers. Dates live on the profile; what a tier is lives in the pharmacy_tiers table."""
from datetime import timedelta

from app.models.pharmacy import PharmacyTier, PharmacyTierHistory

SIGNUP_TIER = "free_trial"  # what the public form gives
ALL_FEATURES = {"stock": True, "billing": True, "public_page": True, "qr": True}
DEFAULT_TIERS = (
    dict(code="free_trial", name="Free trial", name_hi="मुफ़्त trial", billing_type="trial", duration_days=90,
         price_per_period=None, sort_order=1, description="All features for 90 days. No payment.",
         description_hi="90 दिन तक सभी features। कोई भुगतान नहीं।"),
    dict(code="foundation", name="Foundation", name_hi="Foundation", billing_type="monthly", duration_days=30,
         price_per_period=1000, sort_order=2, description="All features. ₹1,000 per month, GST extra.",
         description_hi="सभी features। ₹1,000 प्रति माह, GST अलग।"),
)


def seed_tiers(db):
    """Adds the missing built-in rows. Never overwrites an edited row. The caller commits."""
    have = {code for (code,) in db.query(PharmacyTier.code)}
    for row in DEFAULT_TIERS:
        if row["code"] not in have:
            db.add(PharmacyTier(features=dict(ALL_FEATURES), **row))
    db.flush()


def get_tier(db, code):
    query = db.query(PharmacyTier).filter(PharmacyTier.code == code)
    tier = query.first()
    if not tier and any(t["code"] == code for t in DEFAULT_TIERS):
        seed_tiers(db)
        tier = query.first()
    return tier


def ends_at(p):
    """When the current period ends. None = no end date (activated by hand before tiers)."""
    return p.paid_until or (None if p.status == "active" else p.trial_end)


def assign(db, p, code, now, actor_id=None, note=None, action="tier_change"):
    """Puts one pharmacy on a tier and logs it. Documents are not touched. The caller commits."""
    tier = get_tier(db, code)
    if not tier or not tier.is_active:
        raise ValueError("tier_unknown")
    old = None if action == "created" else p.tier_code
    if old == code:
        raise ValueError("same_tier")
    inactive = p.status == "inactive"
    period = timedelta(days=tier.duration_days)
    if tier.billing_type == "trial":
        p.trial_start, p.trial_end, p.paid_until = now, now + period, None
        p.trial_banner_off = False
        status = "trial"
    else:
        # Moving to a paid tier keeps the current end date: no free days given, none taken away.
        # Never-ending "active" accounts get one period. A new pharmacy is due at once.
        p.paid_until = ends_at(p) or (now + period if p.status == "active" else now)
        status = "active"
    p.status = "inactive" if inactive else status
    p.tier_code, p.tier_started_at = code, now
    db.add(PharmacyTierHistory(hospital_id=p.hospital_id, from_tier=old, tier_code=code, action=action,
                               ends_at=ends_at(p), note=note, changed_by=actor_id, created_at=now))