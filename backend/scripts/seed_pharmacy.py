"""Demo pharmacies for a LOCAL database only:  python scripts/seed_pharmacy.py"""
import importlib
import os
import pkgutil
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.models as models_pkg  # noqa: E402

for _m in pkgutil.iter_modules(models_pkg.__path__):
    importlib.import_module(f"app.models.{_m.name}")

from app.config import settings, _is_production  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.models.doctor import Doctor, UserRole  # noqa: E402
from app.models.hospital import Hospital  # noqa: E402
from app.models.hospital_medicine import HospitalMedicine  # noqa: E402
from app.models.medicine_batch import MedicineBatch  # noqa: E402
from app.models.pharmacy import PharmacyProfile  # noqa: E402
from app.services.hospital_admin import next_hospital_code  # noqa: E402
from app.utils.auth import generate_temp_password, hash_password  # noqa: E402
from app.utils.timezone import ist_today, now_ist_naive  # noqa: E402

PHARMACIES = [  # username, name, type, status
    ("sharma-medicos", "Sharma Medicos", "retail", "active"),
    ("gupta-pharma", "Gupta Pharmacy", "retail", "grace"),
    ("verma-wholesale", "Verma Wholesale", "wholesale", "trial"),
]
MEDICINES = [  # generic, brand, schedule, price per strip, [(batch, qty, days to expiry)]
    ("Paracetamol", "Dolo", "otc", 30.0, [("P1", 200, 365)]),
    ("Cetirizine", "Cetzine", "otc", 18.0, [("C1", 50, -10)]),      # expired only
    ("Amoxicillin", "Mox", "h", 75.0, [("A1", 0, 200)]),            # out of stock
    ("Alprazolam", "Alprax", "h1", 40.0, [("Z1", 30, 300)]),        # hidden from public lists
]


def seed(db) -> list:
    """Returns [(username, login email, temporary password)] for the pharmacies created now."""
    created = []
    now = now_ist_naive()
    for n, (username, name, business_type, status) in enumerate(PHARMACIES, start=1):
        if db.query(PharmacyProfile).filter(PharmacyProfile.username == username).first():
            continue
        licence, mobile = f"UP-DEMO-{n:04d}", f"900000000{n}"
        email, password = f"owner.{username}@example.com", generate_temp_password()
        h = Hospital(name=name, address="Civil Lines", city="Bijnor", state="Uttar Pradesh",
                     hospital_code=next_hospital_code(db), facility_type="pharmacy",
                     phone=mobile, drug_licence_no=licence)
        db.add(h)
        db.flush()
        start = now - timedelta(days=100 if status != "trial" else 1)
        db.add(PharmacyProfile(
            hospital_id=h.id, business_type=business_type, username=username, licence_no=licence,
            licence_holder="Demo Holder", owner_name="Demo Owner", mobile=mobile, email=email,
            pharmacist_name="Demo Pharmacist", pharmacist_reg_no=f"UPPC-{n:05d}", status=status,
            trial_start=start, trial_end=start + timedelta(days=90),
            documents_due_at=now + timedelta(days=7), last_stock_updated_at=now))
        db.add(Doctor(title="Mr", name=f"{name} Owner", email=email, phone=mobile, specialization="Pharmacy",
                      clinic_name=name, hashed_password=hash_password(password), role=UserRole.admin,
                      hospital_id=h.id, must_change_password=True))
        for generic, brand, schedule, price, batches in MEDICINES:
            med = HospitalMedicine(
                hospital_id=h.id, generic_name=generic, brand_name=brand, strength="500mg",
                dosage_forms="Tablet", schedule=schedule, pack_size=10, price_per_pack=price,
                price=price / 10, billing_mode="per_pack", stock_quantity=sum(b[1] for b in batches))
            db.add(med)
            db.flush()
            for batch, qty, days in batches:
                db.add(MedicineBatch(medicine_id=med.id, hospital_id=h.id, batch_number=batch, quantity=qty,
                                     expiry_date=ist_today() + timedelta(days=days), received_date=ist_today()))
        db.commit()
        created.append((username, email, password))
    return created


if __name__ == "__main__":
    if _is_production(settings) or engine.url.host not in (None, "localhost", "127.0.0.1"):
        sys.exit("Refusing: this seed is for a local database only.")
    session = SessionLocal()
    try:
        for row in seed(session):
            print(*row)
    finally:
        session.close()