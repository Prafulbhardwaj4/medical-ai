"""
LOCAL ONLY - builds ONE clean "Demo Hospital" (Ambala, Haryana) for recording demo videos.

It uses its OWN database file (backend/medscribe_demo.db), so it never touches your normal
local dev DB (medscribe.db) and can never touch production (Render Postgres).

Run from the backend folder:

    python scripts/seed_demo.py            # add what is missing (safe to re-run)
    python scripts/seed_demo.py --reset    # delete the demo DB and rebuild from scratch (do this before each take)

Start the API on the demo DB (PowerShell):

    $env:DATABASE_URL="sqlite:///./medscribe_demo.db"; uvicorn app.main:app --reload

Same one password for every account (staff, super admin, patient portal).
Captcha: type whatever DEV_CAPTCHA_ANSWER is in your backend/.env (local1 in .env.local.example).
Names are random from the pools below, but fixed by NAME_SEED so re-runs give the same names.
Change NAME_SEED to get a different set. Phones of the 10 patients are fixed (PATIENT_PHONES).
"""
import os
import random
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR / "scripts"))

# ---- Separate database. Must be set BEFORE app.config is imported. ----
DEMO_DB_FILE = "medscribe_demo.db"
os.environ["DATABASE_URL"] = f"sqlite:///./{DEMO_DB_FILE}"

if os.getenv("RENDER") or os.getenv("ENVIRONMENT", "").lower() == "production":
    sys.exit("REFUSING TO RUN: this looks like a production environment.")

if "--reset" in sys.argv:
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = BACKEND_DIR / (DEMO_DB_FILE + suffix)
        if p.exists():
            p.unlink()
    print(f"Deleted {DEMO_DB_FILE}; rebuilding.")

# ---------------------------------------------------------------------------
# Settings you may want to change
# ---------------------------------------------------------------------------
PASSWORD = "Demo@1234"            # one password for everyone
NAME_SEED = 7                     # change to reshuffle the random names
HOSPITAL_CODE = "DEMO"
HOSPITAL_NAME = "Demo Hospital"
HOSPITAL_CITY = "Ambala"
HOSPITAL_STATE = "Haryana"
HOSPITAL_ADDRESS = "Ambala, Haryana"
TIER = "growth"                   # "foundation" or "growth". Growth shows IPD/Admissions and everything else you can demo.

# The 10 patients. Each phone is also that patient's patient-portal login.
PATIENT_PHONES = [
    "1111111111", "2222222222", "3333333333", "4444444444", "5555555555",
    "6666666666", "7777777777", "8888888888", "9999999999", "1234567890",
]

# ---------------------------------------------------------------------------
from app.config import settings  # noqa: E402

if not settings.DATABASE_URL.startswith("sqlite"):
    sys.exit("REFUSING TO RUN: DATABASE_URL is not a local SQLite database.")

import seed_local as sl  # noqa: E402  (reuses its master catalog + attendance helpers)
from app.database import SessionLocal  # noqa: E402
from app.models.doctor import Doctor, UserRole  # noqa: E402
from app.models.hospital import Hospital  # noqa: E402
from app.models.patient import Patient  # noqa: E402
from app.models.portal import PatientAccount, PatientProfileLink  # noqa: E402
from app.routers.admin import generate_doctor_uid  # noqa: E402
from app.routers.patients import generate_patient_uid, generate_url_token  # noqa: E402
from app.utils.auth import hash_password  # noqa: E402
from app.utils.portal_auth import hash_password as hash_portal_password  # noqa: E402
from app.utils.timezone import now_ist_naive  # noqa: E402

MALE_FIRST = ["Aman", "Vikram", "Harpreet", "Gurpreet", "Rajesh", "Sandeep", "Manish", "Naveen", "Deepak",
              "Rohan", "Karan", "Ankit", "Suresh", "Mohit", "Pankaj", "Jatin", "Sahil", "Arjun", "Kunal", "Tarun"]
FEMALE_FIRST = ["Priya", "Simran", "Anjali", "Kavita", "Sunita", "Meena", "Ritu", "Pooja", "Neetu", "Komal",
                "Harleen", "Swati", "Nisha", "Jyoti", "Manpreet", "Divya", "Shweta", "Rekha", "Tanvi", "Isha"]
SURNAMES = ["Sharma", "Verma", "Singh", "Gill", "Malik", "Chauhan", "Bansal", "Kapoor", "Sethi", "Arora",
            "Dhillon", "Saini", "Rana", "Khanna", "Mittal", "Bhatia", "Walia", "Tuteja", "Goyal", "Sandhu"]
LOCALITIES = ["Ambala Cantt", "Model Town, Ambala", "Baldev Nagar, Ambala", "Mahesh Nagar, Ambala",
              "Naraingarh Road, Ambala", "Barara, Ambala", "Ambala City", "Jagadhri Road, Ambala"]
BLOOD_GROUPS = ["A+", "B+", "O+", "AB+", "O-", "B-", "A-"]

rng = random.Random(NAME_SEED)
_used_names = set()


def random_person(gender):
    """Unique random full name for the given gender ('Male' or 'Female')."""
    pool = MALE_FIRST if gender == "Male" else FEMALE_FIRST
    while True:
        name = f"{rng.choice(pool)} {rng.choice(SURNAMES)}"
        if name not in _used_names:
            _used_names.add(name)
            return name


# (email local-part, role, specialization, gender)
STAFF = [
    ("admin", UserRole.admin, "Administration", "Male"),
    ("subadmin", UserRole.sub_admin, "Administration", "Female"),
    ("doctor", UserRole.doctor, "General Medicine", "Male"),
    ("doctor2", UserRole.doctor, "Paediatrics", "Female"),
    ("receptionist", UserRole.receptionist, "Front Desk", "Female"),
    ("nurse", UserRole.nurse, "Nursing", "Female"),
    ("pharmacy", UserRole.pharmacy, "Pharmacy", "Male"),
    ("lab", UserRole.lab, "Pathology", "Male"),
]

# Clean, healthy stock for demos (no expired lots). Same tuple shape seed_local expects:
# generic, strength, form, schedule, pack_size, price_per_pack, billing_mode, gst, [(lot, qty, days_to_expiry)]
MEDICINES = [
    ("Paracetamol", "500mg", "Tablet", "otc", 15, 100.0, "per_pack", 12.0, [("PCM-D1", 200, 500)]),
    ("Paracetamol", "125mg/5ml", "Syrup", "otc", 1, 60.0, "per_unit", 12.0, [("PCS-D1", 60, 450)]),
    ("Cetirizine", "10mg", "Tablet", "otc", 10, 33.33, "per_pack", 12.0, [("CTZ-D1", 120, 400)]),
    ("Ibuprofen", "400mg", "Tablet", "otc", 10, 40.0, "per_pack", 12.0, [("IBU-D1", 150, 480)]),
    ("Amoxicillin", "500mg", "Capsule", "h", 10, 120.0, "per_pack", 12.0, [("AMX-D1", 100, 420)]),
    ("Azithromycin", "500mg", "Tablet", "h", 3, 90.0, "per_pack", 12.0, [("AZI-D1", 60, 430)]),
    ("Metformin", "500mg", "Tablet", "h", 10, 25.0, "per_pack", 5.0, [("MET-D1", 200, 520)]),
    ("Amlodipine", "5mg", "Tablet", "h", 10, 30.0, "per_pack", 12.0, [("AML-D1", 150, 510)]),
    ("Pantoprazole", "40mg", "Tablet", "h", 15, 110.0, "per_pack", 12.0, [("PAN-D1", 150, 470)]),
    ("Ceftriaxone", "1g", "Injection", "h", 1, 55.0, "per_unit", 12.0, [("CEF-D1", 80, 400)]),
    ("Salbutamol", "100mcg", "Inhaler", "h", 1, 140.0, "per_unit", 12.0, [("SAL-D1", 40, 460)]),
]

# name, fee, category
TESTS = [
    ("Complete Blood Count (CBC)", 300.0, "Haematology"),
    ("Blood Sugar (Fasting)", 100.0, "Biochemistry"),
    ("Lipid Profile", 600.0, "Biochemistry"),
    ("HbA1c", 450.0, "Biochemistry"),
    ("Serum Creatinine", 200.0, "Biochemistry"),
    ("Thyroid Stimulating Hormone (TSH)", 350.0, "Biochemistry"),
    ("Urine Routine", 150.0, "Clinical Pathology"),
]


def get_or_create_hospital(db):
    h = db.query(Hospital).filter(Hospital.hospital_code == HOSPITAL_CODE).first()
    if h:
        return h
    h = Hospital(
        name=HOSPITAL_NAME, hospital_code=HOSPITAL_CODE, tier=TIER, city=HOSPITAL_CITY,
        state=HOSPITAL_STATE, address=HOSPITAL_ADDRESS, hospital_type="private",
        billing_enabled=True, default_consultation_fee=300.0, is_active=True,
    )
    db.add(h)
    db.commit()
    db.refresh(h)
    return h


def get_or_create_staff(db, hospital, key, role, spec, gender):
    email = f"{key}@{HOSPITAL_CODE.lower()}.example.com"
    d = db.query(Doctor).filter(Doctor.email == email).first()
    if d:
        return d
    is_doc = role == UserRole.doctor
    title = "Dr." if is_doc else ("Mr." if gender == "Male" else "Ms.")
    d = Doctor(
        doctor_uid=generate_doctor_uid(db, hospital.hospital_code),
        title=title, name=random_person(gender), email=email, phone="9876543210",
        specialization=spec, registration_number="HRY-DEMO-001" if is_doc else None,
        clinic_name=hospital.name, hashed_password=hash_password(PASSWORD),
        role=role, hospital_id=hospital.id, is_active=True, must_change_password=False,
        consultation_fee=300.0 if is_doc else None, room_number="1" if is_doc else None,
    )
    db.add(d)
    db.commit()
    db.refresh(d)
    return d


def seed_superadmin(db):
    email = "superadmin@example.com"
    d = db.query(Doctor).filter(Doctor.email == email).first()
    if d:
        return d
    d = Doctor(
        title="Mr.", name="Platform Admin", email=email, phone="9000000000",
        specialization="Platform", clinic_name="ScribeKare Platform",
        hashed_password=hash_password(PASSWORD), role=UserRole.super_admin,
        hospital_id=None, is_active=True, must_change_password=False,
    )
    db.add(d)
    db.commit()
    db.refresh(d)
    return d


def seed_patients_and_portal(db, hospital, doctor):
    rows = []
    for i, phone in enumerate(PATIENT_PHONES):
        gender = "Male" if i % 2 == 0 else "Female"
        patient = db.query(Patient).filter(Patient.hospital_id == hospital.id, Patient.phone == phone).first()
        if not patient:
            age = [34, 28, 52, 41, 7, 63, 19, 47, 35, 58][i]
            patient = Patient(
                patient_uid=generate_patient_uid(db, hospital.id, hospital.hospital_code),
                url_token=generate_url_token(db), name=random_person(gender), phone=phone,
                age=age, gender=gender, blood_group=rng.choice(BLOOD_GROUPS),
                address=rng.choice(LOCALITIES), hospital_id=hospital.id,
                doctor_id=doctor.id, created_by=doctor.id,
            )
            db.add(patient)
            db.commit()
            db.refresh(patient)
        account = db.query(PatientAccount).filter(PatientAccount.phone == phone).first()
        if not account:
            account = PatientAccount(
                phone=phone, password_hash=hash_portal_password(PASSWORD),
                address=patient.address, is_active=True, must_change_password=False,
            )
            db.add(account)
            db.commit()
            db.refresh(account)
        if not db.query(PatientProfileLink).filter(PatientProfileLink.patient_id == patient.id).first():
            db.add(PatientProfileLink(
                account_id=account.id, patient_id=patient.id, relation="self", linked_at=now_ist_naive(),
            ))
            db.commit()
        rows.append((patient.name, phone, patient.age, patient.gender))
    return rows


def main():
    db = SessionLocal()
    try:
        seed_superadmin(db)
        sl.seed_master_catalog(db)
        hospital = get_or_create_hospital(db)
        staff = [get_or_create_staff(db, hospital, *s) for s in STAFF]
        doctor = next(s for s in staff if s.role == UserRole.doctor)
        # seed_local's helpers read these module-level lists, so point them at the demo lists.
        sl.MEDICINES, sl.TESTS = MEDICINES, TESTS
        sl.seed_medicines(db, hospital)
        sl.seed_tests(db, hospital)
        patients = seed_patients_and_portal(db, hospital, doctor)
        sl.mark_present_today(db, staff)
        staff_rows = [(d.email, d.title, d.name, d.role.value) for d in staff]
    finally:
        db.close()

    cap = settings.DEV_CAPTCHA_ANSWER or "(DEV_CAPTCHA_ANSWER not set in .env - add DEV_CAPTCHA_ANSWER=local1)"
    print(f"\nDemo ready in {DEMO_DB_FILE}  ({HOSPITAL_NAME}, {HOSPITAL_CITY}, {HOSPITAL_STATE}, {TIER} tier)")
    print(f"Password for EVERY account: {PASSWORD}")
    print(f"Captcha: {cap}\n")
    print("Super admin:  superadmin@example.com")
    print("Staff:")
    for email, title, name, role in staff_rows:
        print(f"   {email:<30} {title} {name:<22} ({role})")
    print("\nPatients (patient portal login = phone + same password):")
    for name, phone, age, gender in patients:
        print(f"   {phone}   {name:<22} {age}/{gender[0]}")
    print("\nStart API:  $env:DATABASE_URL=\"sqlite:///./medscribe_demo.db\"; uvicorn app.main:app --reload\n")


if __name__ == "__main__":
    main()