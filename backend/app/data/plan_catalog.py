"""Source of truth for plans, prices, features, roles, limits and top-up packs (Rs, excluding GST).
Edit this file, restart, and the database follows (see app/utils/plan_seed.py)."""

LIMITS = {
    "clinic":       dict(label="Clinic",       included_doctors=1, max_doctors=2, max_beds=0,    max_staff_users=None, storage_gb=5,   max_file_mb=10),
    "nursing_home": dict(label="Nursing Home", included_doctors=3, max_doctors=4, max_beds=15,   max_staff_users=None, storage_gb=25,  max_file_mb=10),
    "hospital":     dict(label="Hospital",     included_doctors=6, max_doctors=7, max_beds=None, max_staff_users=35,   storage_gb=100, max_file_mb=10),
}

CLINIC_BASIC = ["receptionist_portal", "doctor_portal", "nurse_portal", "whatsapp", "patient_portal",
                "clinic_analytics", "staff_attendance"]
CLINIC_PLUS = CLINIC_BASIC + ["lab", "pharmacy", "staff_chat"]
NH_BASIC = CLINIC_PLUS + ["ipd", "assistant_portal", "referral", "templates", "discharge_whatsapp",
                          "radiology_soon", "maternity_soon", "ot_soon", "bloodbank_soon"]
HOSPITAL_BASIC = NH_BASIC + ["setup_support"]

ROLES_CLINIC_BASIC = ["admin", "doctor", "receptionist", "nurse"]
ROLES_CLINIC_PLUS = ROLES_CLINIC_BASIC + ["lab", "pharmacy"]
ROLES_NH = ROLES_CLINIC_PLUS + ["assistant"]

# 1 credit = 60 units. Dictation: 5 units/s (7 after the monthly allowance), Consultation: 1 unit/s.
SCRIBE = {
    "none":         dict(),
    "dictation":    dict(monthly_credits_per_doctor=6000, yearly_credits_per_doctor=72000,
                         rate_units_per_sec=5, overage_units_per_sec=7, display_step_units=60,
                         trial_credits=1000, trial_days=7),
    "consultation": dict(rate_units_per_sec=1, display_step_units=30),
}

# (facility_type, code, name, scribe_mode, features, roles, [(doctors, price_y1, price_y2, yearly_credits)])
PLANS = [
    ("clinic", "basic", "Clinic Basic", "none", CLINIC_BASIC, ROLES_CLINIC_BASIC,
     [(1, 18999, 16999, 0), (2, 28999, 26999, 0)]),
    ("clinic", "plus", "Clinic Plus", "none", CLINIC_PLUS, ROLES_CLINIC_PLUS,
     [(1, 30999, 28999, 0), (2, 40999, 38999, 0)]),
    ("clinic", "dictation", "Clinic Dictation", "dictation", CLINIC_PLUS + ["scribe_dictation"], ROLES_CLINIC_PLUS,
     [(1, 48999, 46999, 72000), (2, 82999, 79999, 144000)]),
    ("clinic", "consultation", "Clinic Consultation", "consultation", CLINIC_PLUS + ["scribe_consultation"], ROLES_CLINIC_PLUS,
     [(1, 75999, 73999, 30000), (2, 91999, 89999, 35000)]),

    ("nursing_home", "basic", "Nursing Home Basic", "none", NH_BASIC, ROLES_NH,
     [(3, 64999, 59999, 0), (4, 74999, 69999, 0)]),
    ("nursing_home", "dictation", "Nursing Home Dictation", "dictation", NH_BASIC + ["scribe_dictation"], ROLES_NH,
     [(3, 118999, 113999, 216000), (4, 146999, 141999, 288000)]),
    ("nursing_home", "consultation", "Nursing Home Consultation", "consultation", NH_BASIC + ["scribe_consultation"], ROLES_NH,
     [(3, 169999, 164999, 70000), (4, 194999, 189999, 80000)]),

    ("hospital", "basic", "Hospital Basic", "none", HOSPITAL_BASIC, ROLES_NH,
     [(6, 184999, 174999, 0), (7, 199999, 189999, 0)]),
    ("hospital", "dictation", "Hospital Dictation", "dictation", HOSPITAL_BASIC + ["scribe_dictation"], ROLES_NH,
     [(6, 292999, 282999, 432000), (7, 325999, 315999, 504000)]),
    ("hospital", "consultation", "Hospital Consultation", "consultation", HOSPITAL_BASIC + ["scribe_consultation"], ROLES_NH,
     [(6, 359999, 349999, 130000), (7, 389999, 379999, 140000)]),
]

TOPUP_PACKS = [
    ("dictation", "small", 2000, 1000), ("dictation", "medium", 5000, 2000), ("dictation", "large", 10000, 3800),
    ("consultation", "small", 2000, 4000), ("consultation", "medium", 5000, 8750), ("consultation", "large", 10000, 16000),
]