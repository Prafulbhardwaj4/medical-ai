"""Platform + 10 hospitals (one per plan) with the maximum doctors, staff and their catalogues, created through the real API."""
import re
from datetime import timedelta

from sqlalchemy import func

from app.models.attendance import AttendanceRecord
from app.models.doctor import Doctor, UserRole
from app.models.hospital import Hospital
from app.models.plan import Plan, PlanRole
from app.models.test_catalog import TestCatalogItem
from app.utils.auth import hash_password

from . import clock
from .client import Api

PASSWORD = "Demo@1234"
SUPERADMIN_EMAIL = "superadmin@scribekare.in"
_HASH = {}

# slug, name, facility_type, plan_code, city, state, street
HOSPITALS = [
    ("sharmaclinic", "Sharma Family Clinic", "clinic", "basic", "Ambala", "Haryana", "Model Town, Ambala City"),
    ("dhillonclinic", "Dhillon Health Clinic", "clinic", "plus", "Ludhiana", "Punjab", "Sarabha Nagar, Ludhiana"),
    ("kapoormedical", "Kapoor Medical Centre", "clinic", "dictation", "Jaipur", "Rajasthan", "C-Scheme, Jaipur"),
    ("iyercare", "Iyer Care Clinic", "clinic", "consultation", "Bengaluru", "Karnataka", "Jayanagar 4th Block, Bengaluru"),
    ("shantinh", "Shanti Nursing Home", "nursing_home", "basic", "Karnal", "Haryana", "Sector 13, Karnal"),
    ("lifelinenh", "Lifeline Nursing Home", "nursing_home", "dictation", "Pune", "Maharashtra", "Kothrud, Pune"),
    ("saikrupanh", "Sai Krupa Nursing Home", "nursing_home", "consultation", "Hyderabad", "Telangana", "Kukatpally, Hyderabad"),
    ("citycarehospital", "City Care Hospital", "hospital", "basic", "Lucknow", "Uttar Pradesh", "Gomti Nagar, Lucknow"),
    ("gangamemorial", "Ganga Memorial Hospital", "hospital", "dictation", "Indore", "Madhya Pradesh", "Vijay Nagar, Indore"),
    ("apexhospital", "Apex Super Speciality Hospital", "hospital", "consultation", "Gurugram", "Haryana", "Sector 44, Gurugram"),
]
# plan start = this many days before today (all before the simulation starts)
START_DAYS_AGO = [118, 104, 96, 88, 110, 92, 84, 100, 78, 70]

SPECIALITIES = ["General Medicine", "Paediatrics", "Gynaecology", "Orthopaedics", "ENT", "Cardiology",
                "Dermatology", "General Surgery"]
# staff headcount per role by facility type (non-doctor staff; hospital stays under the 35 cap)
STAFF_COUNT = {
    "clinic": {"receptionist": 1, "nurse": 1, "lab": 1, "pharmacy": 1},
    "nursing_home": {"receptionist": 2, "nurse": 4, "assistant": 2, "lab": 1, "pharmacy": 1},
    "hospital": {"receptionist": 3, "nurse": 8, "assistant": 4, "lab": 2, "pharmacy": 2},
}
TITLE = {"Male": "Mr.", "Female": "Ms."}
TEST_PRICES = {
    "Complete Blood Count (CBC)": 350, "Lipid Profile": 700, "Liver Function Test (LFT)": 650, "Kidney Function Test (KFT)": 700,
    "Thyroid Profile (T3, T4, TSH)": 600, "Blood Sugar (Fasting)": 80, "Blood Sugar (Post Prandial)": 80, "Blood Sugar (Random)": 80,
    "HbA1c": 500, "Serum Creatinine": 200, "Blood Urea": 180, "Serum Uric Acid": 250, "SGPT (ALT)": 220,
    "Thyroid Stimulating Hormone (TSH)": 350, "Vitamin D (25-OH)": 1200, "Vitamin B12": 900,
    "Erythrocyte Sedimentation Rate (ESR)": 120, "Urine Routine": 150, "Widal Test": 300, "Dengue NS1 Antigen": 700,
}


def shared_hash():
    if "h" not in _HASH:
        _HASH["h"] = hash_password(PASSWORD)
    return _HASH["h"]


def fast_hashing():
    """bcrypt is deliberately slow and every demo account gets the same password anyway: hash it once."""
    import app.routers.admin as admin_router
    admin_router.hash_password = lambda _plain: shared_hash()
    import app.utils.auth as auth_mod
    auth_mod.hash_password = lambda _plain: shared_hash()
    import app.utils.portal_auth as portal_mod
    portal_mod.hash_password = lambda _plain: shared_hash()
    try:
        import app.services.whatsapp_flows as wf
        wf.hash_password = lambda _plain: shared_hash()
    except Exception:
        pass


def make_superadmin(db):
    sa = db.query(Doctor).filter(Doctor.email == SUPERADMIN_EMAIL).first()
    if sa:
        return sa
    sa = Doctor(title="Mr.", name="Praful Bhardwaj", email=SUPERADMIN_EMAIL, phone="9815027364",
                specialization="Platform", clinic_name="ScribeKare", hashed_password=shared_hash(),
                role=UserRole.super_admin, hospital_id=None, is_active=True, must_change_password=False)
    db.add(sa)
    db.commit()
    db.refresh(sa)
    return sa


def set_company(sa_api):
    sa_api.put("/admin/sa/billing/company-settings", {
        "company_name": "ScribeKare Health Technologies", "company_address": "Plot 21, Sector 8, Panchkula, Haryana 134109",
        "company_state": "Haryana", "company_pan": "AAKCS4821M", "company_email": "billing@scribekare.in",
        "company_phone": "9815027364", "gst_registered": False, "doc_prefix": "SK"})


class HospitalCtx:
    """Everything the simulation needs about one hospital."""
    def __init__(self, hospital, spec):
        self.id = hospital.id
        self.code = hospital.hospital_code
        self.name = hospital.name
        self.facility = hospital.facility_type
        self.plan_code = spec[3]
        self.slug = spec[0]
        self.city, self.state = spec[4], spec[5]
        self.admin = None
        self.doctors = []      # Api objects; admin first (admin is the main doctor, acts as doctor)
        self.doctor_rows = []
        self.staff = {}        # role -> [Doctor rows]
        self.apis = {}         # role -> [Api]
        self.all_rows = []
        self.roles_allowed = set()
        self.scribe_mode = "none"
        self.plan_start = None
        self.test_map = {}
        self.active_admissions = []


def _email(slug, local):
    return f"{local}@{slug}.in"


def create_hospitals(db, sa, people, today):
    sa_api = Api(sa, label="superadmin")
    out = []
    order = sorted(range(len(HOSPITALS)), key=lambda i: -START_DAYS_AGO[i])   # earliest plan start first
    for i in order:
        slug, name, ft, plan_code, city, state, street = HOSPITALS[i]
        existing = db.query(Hospital).filter(Hospital.name == name).first()
        start = (today - timedelta(days=START_DAYS_AGO[i])).replace(hour=10, minute=30)
        clock.set_time(start)
        max_docs = {"clinic": 2, "nursing_home": 4, "hospital": 7}[ft]
        if existing is None:
            r = sa_api.post("/admin/sa/hospitals", {
                "name": name, "facility_type": ft, "state": state, "city": city, "address": street,
                "plan_code": plan_code, "doctors": max_docs, "plan_start_date": start.date().isoformat(),
                "payment_mode": ["bank_transfer", "upi", "cheque"][i % 3],
                "payment_reference": f"UTR{4120000000 + i * 7919:d}", "paid_on": start.date().isoformat()})
            if not r:
                raise SystemExit(f"Could not create {name}")
            existing = db.query(Hospital).get(r["id"])
        db.refresh(existing)
        ctx = HospitalCtx(existing, HOSPITALS[i])
        ctx.plan_start = start
        out.append((i, ctx))
    out.sort(key=lambda t: t[0])
    return [c for _, c in out]


def _add_account(db, ctx, sa_api, admin_api, role, name, gender, spec, start, people, index):
    first = name.split()[0].lower()
    last = name.split()[-1].lower()
    local = {"admin": "admin", "doctor": f"dr.{first}.{last}"}.get(role, f"{role}{index}" if index else role)
    email = _email(ctx.slug, local)
    row = db.query(Doctor).filter(Doctor.email == email).first()
    if row:
        return row
    body = {"hospital_id": ctx.id, "name": name, "email": email, "phone": people.phone(),
            "title": ("Dr." if role in ("doctor", "admin") else TITLE[gender]), "specialization": spec}
    if role == "admin":
        r = sa_api.post("/admin/create-admin-jwt", body)
    else:
        body["role"] = role
        if role == "doctor":
            body.update(registration_number=f"{ctx.state[:3].upper()}/{people.rng.randint(2004, 2019)}/{people.rng.randint(10000, 99999)}",
                        consultation_fee=float(people.rng.choice([300, 400, 500, 600, 700, 800])),
                        room_number=str(100 + index), professional_fee_per_admission=float(people.rng.choice([1500, 2000, 2500, 3000])))
        r = admin_api.post("/admin/doctors", body)
    if not r:
        raise SystemExit(f"Could not create {role} {email}")
    row = db.query(Doctor).get(r["id"])
    row.hashed_password = shared_hash()
    row.must_change_password = False
    row.temp_password_expires_at = None
    if role == "admin":
        row.registration_number = f"{ctx.state[:3].upper()}/{people.rng.randint(2000, 2012)}/{people.rng.randint(10000, 99999)}"
        row.consultation_fee = float(people.rng.choice([400, 500, 600]))
        row.room_number = "100"
        row.professional_fee_per_admission = 2500.0
    db.commit()
    return row


def create_staff(db, sa, ctx, people):
    sa_api = Api(sa, label="superadmin")
    clock.set_time(ctx.plan_start + timedelta(hours=1))
    h = db.query(Hospital).get(ctx.id)
    ctx.roles_allowed = {r for (r,) in db.query(PlanRole.role).filter(PlanRole.plan_id == h.plan_id).all()}
    ctx.scribe_mode = db.query(Plan).get(h.plan_id).scribe_mode
    # hospital details printed on documents
    h.billing_enabled = True
    h.default_consultation_fee = 400.0
    h.clinical_establishment_reg_no = f"CEA/{ctx.state[:2].upper()}/{people.rng.randint(2012, 2022)}/{people.rng.randint(1000, 9999)}"
    h.phone = people.phone()
    db.commit()

    g = lambda: people.rng.choice(["Male", "Female"])
    admin_gender = g()
    admin = _add_account(db, ctx, sa_api, None, "admin", people.name(admin_gender), admin_gender, "General Medicine", ctx.plan_start, people, 0)
    ctx.admin = admin
    admin_api = Api(admin, label=f"{ctx.code}-admin")
    ctx.apis["admin"] = [admin_api]
    ctx.doctor_rows = [admin]
    ctx.doctors = [Api(admin, act_as="doctor", label=f"{ctx.code}-doctor0(admin)")]
    n_docs = {"clinic": 2, "nursing_home": 4, "hospital": 7}[ctx.facility]
    for k in range(1, n_docs):
        gender = g()
        row = _add_account(db, ctx, sa_api, admin_api, "doctor", people.name(gender), gender, SPECIALITIES[k % len(SPECIALITIES)], ctx.plan_start, people, k)
        ctx.doctor_rows.append(row)
        ctx.doctors.append(Api(row, label=f"{ctx.code}-doctor{k}"))
    for role, n in STAFF_COUNT[ctx.facility].items():
        if role not in ctx.roles_allowed:
            continue
        ctx.staff[role], ctx.apis[role] = [], []
        for k in range(1, n + 1):
            gender = "Female" if role in ("nurse", "receptionist") and people.rng.random() < .75 else g()
            spec = {"receptionist": "Front Desk", "nurse": "Nursing", "assistant": "Ward Assistant",
                    "lab": "Pathology", "pharmacy": "Pharmacy"}[role]
            row = _add_account(db, ctx, sa_api, admin_api, role, people.name(gender), gender, spec, ctx.plan_start, people, k if n > 1 else 0)
            ctx.staff[role].append(row)
            ctx.apis[role].append(Api(row, label=f"{ctx.code}-{role}{k}"))
    ctx.all_rows = ctx.doctor_rows + [r for rows in ctx.staff.values() for r in rows]


def load_catalogue(db, ctx, today):
    """The admin picks tests and medicines from the platform master lists and adds opening stock (pharmacy plans)."""
    admin = ctx.apis["admin"][0]
    tests = admin.get("/admin/master-select/tests/list") or {}
    items = tests.get("items") or tests.get("tests") or []
    picked = [{"master_test_id": t["id"], "price": float(TEST_PRICES.get(t.get("name") or t.get("test_name"), 250))}
              for t in items if not t.get("already_added")][:20]
    if picked and "lab" in ctx.roles_allowed:
        admin.post("/admin/master-select/tests/add", {"items": picked})
    meds = admin.get("/admin/master-select/medicines/list") or {}
    mitems = meds.get("items") or meds.get("medicines") or []
    stock = []
    for k, m in enumerate(x for x in mitems if not x.get("already_added")):
        stock.append({"master_medicine_id": m["id"], "price_per_pack": float(10 + (k * 37) % 190),
                      "stock": [{"packs": 300 + (k * 13) % 200, "expiry_date": (today + timedelta(days=300 + (k * 29) % 400)).date().isoformat(),
                                 "batch_number": f"B{ctx.code[-2:]}{k:02d}{(k * 7) % 90 + 10}"}]})
    if stock:
        admin.post("/admin/master-select/medicines/add", {"items": stock})
    from types import SimpleNamespace
    ctx.test_map = {t.name: SimpleNamespace(id=t.id, name=t.name) for t in db.query(TestCatalogItem).filter(TestCatalogItem.hospital_id == ctx.id).all()}


def plan_features(db, ctx):
    from app.models.plan import PlanFeature
    h = db.query(Hospital).get(ctx.id)
    return {f for (f,) in db.query(PlanFeature.feature_key).filter(PlanFeature.plan_id == h.plan_id).all()}


def mark_attendance(db, ctx, day, skip_ids=()):
    """Everyone who works that day is marked present from the morning (what staff do when they start their shift)."""
    for row in ctx.all_rows:
        if row.id in skip_ids:
            continue
        if db.query(AttendanceRecord.id).filter(AttendanceRecord.doctor_id == row.id, AttendanceRecord.date == day.date()).first():
            continue
        t = day.replace(hour=8, minute=45) + timedelta(minutes=(row.id * 7) % 40)
        db.add(AttendanceRecord(doctor_id=row.id, hospital_id=ctx.id, date=day.date(), status="present",
                                doctor_location="in_cabin" if row.role == UserRole.doctor or row.role == UserRole.admin else None,
                                marked_by=row.id, room_number=row.room_number, shift_started_at=t))
    db.commit()