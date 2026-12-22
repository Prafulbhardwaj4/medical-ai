"""Readable names for what a hospital asked about (hospital type + plan code), used by the super admin lists."""
TYPE_LABELS = {"clinic": "Clinic", "nursing_home": "Nursing Home", "hospital": "Hospital", "enterprise": "Enterprise"}


def plan_label(facility_type, plan_code=None) -> str:
    base = TYPE_LABELS.get(facility_type or "", (facility_type or "").replace("_", " ").title())
    return f"{base} {plan_code.title()}" if plan_code else base