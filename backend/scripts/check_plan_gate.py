"""Step 2 check (standalone, in memory): feature gates, role filter, doctor/staff/bed/storage limits, trial and plan-end rules."""
import importlib, itertools, os, pkgutil, sys
from datetime import timedelta

os.environ["DATABASE_URL"] = "sqlite://"
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SECRET_KEY", "check-plan-gate-secret-key-0123456789abcdef")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.models as pkg
for m in pkgutil.iter_modules(pkg.__path__):
    importlib.import_module(f"app.models.{m.name}")
from fastapi import HTTPException
from app.database import Base, engine, SessionLocal
from app.models.admission_room import AdmissionRoom
from app.models.credits import HospitalWallet
from app.models.doctor import Doctor, UserRole
from app.models.hospital import Hospital
from app.models.plan import FacilityLimit, Plan
from app.models.superadmin_event import SuperAdminEvent
from app.utils import plan_gate as pg
from app.utils.hospital_status import ensure_hospital_status, plan_phase, run_status_sweep, scribe_period_active, plan_end_banner
from app.utils.plan_seed import seed_plans
from app.utils.timezone import now_ist_naive

Base.metadata.create_all(bind=engine)
db = SessionLocal()
seed_plans(db)
_n = itertools.count(1)
now = now_ist_naive()


def hosp(ft, code, doctors=None, **kw):
    lim = db.query(FacilityLimit).filter_by(facility_type=ft).one()
    plan = db.query(Plan).filter_by(facility_type=ft, code=code).one()
    n = next(_n)
    h = Hospital(name=f"H{n}", hospital_code=f"H{n}", facility_type=ft, plan_id=plan.id,
                 doctors_allowed=doctors or lim.included_doctors, **kw)
    db.add(h); db.commit()
    return h


def user(h, role, active=True):
    n = next(_n)
    d = Doctor(name=f"U{n}", email=f"u{n}@x.test", phone="9999999999", specialization="", clinic_name=h.name,
               hashed_password="x", role=UserRole(role), hospital_id=h.id, is_active=active)
    db.add(d); db.commit()
    return d


def denied(fn, *a, **k):
    try:
        fn(*a, **k)
    except HTTPException as e:
        assert e.status_code in (400, 403), e.status_code
        assert e.detail
        return True
    return False


# features
clinic_basic, clinic_plus = hosp("clinic", "basic"), hosp("clinic", "plus")
nh, big = hosp("nursing_home", "basic"), hosp("hospital", "basic")
assert not pg.hospital_has_feature(db, clinic_basic.id, "lab") and pg.hospital_has_feature(db, clinic_plus.id, "lab")
assert not pg.hospital_has_feature(db, clinic_plus.id, "ipd") and pg.hospital_has_feature(db, nh.id, "ipd")
assert not pg.hospital_has_feature(db, clinic_basic.id, "staff_chat") and pg.hospital_has_feature(db, clinic_plus.id, "staff_chat")
assert not any(pg.hospital_has_feature(db, h.id, "radiology") for h in (clinic_basic, clinic_plus, nh, big))

# roles
assert denied(pg.check_role_allowed, db, clinic_basic, "lab", "admin")
assert not denied(pg.check_role_allowed, db, clinic_plus, "lab", "admin")
assert denied(pg.check_role_allowed, db, clinic_plus, "assistant", "admin")
assert not denied(pg.check_role_allowed, db, nh, "assistant", "admin")
assert denied(pg.check_role_allowed, db, nh, "radiology", "super_admin")
assert denied(pg.check_role_allowed, db, nh, "super_admin", "super_admin")
assert denied(pg.check_role_allowed, db, nh, "admin", "admin")              # only super admin makes admins
assert not denied(pg.check_role_allowed, db, nh, "admin", "super_admin")
user(nh, "admin")
assert denied(pg.check_role_allowed, db, nh, "admin", "super_admin")        # one active admin per hospital
assert "lab" not in pg.creatable_roles(db, clinic_basic) and "admin" not in pg.creatable_roles(db, nh)

# doctor count: the admin is doctor 1
user(clinic_basic, "admin")
assert pg.count_doctors(db, clinic_basic.id) == 1
assert denied(pg.check_capacity, db, clinic_basic, "doctor")
clinic_basic.doctors_allowed = 2; db.commit()
assert not denied(pg.check_capacity, db, clinic_basic, "doctor")
user(clinic_basic, "doctor")
assert denied(pg.check_capacity, db, clinic_basic, "doctor")
assert denied(pg.validate_doctors_allowed, db, "clinic", 3) and not denied(pg.validate_doctors_allowed, db, "clinic", 2)

# staff users: Hospital cap 35, doctors not counted
for _ in range(35):
    user(big, "receptionist")
assert denied(pg.check_capacity, db, big, "nurse")
assert not denied(pg.check_capacity, db, big, "doctor")
assert pg.count_staff_users(db, big.id) == 35
user(big, "nurse", active=False)
assert pg.count_staff_users(db, big.id) == 35

# beds: Nursing Home 15, Clinic none, Hospital unlimited
db.add(AdmissionRoom(hospital_id=nh.id, ward_type_id=1, room_number="1", beds_count=15)); db.commit()
assert denied(pg.check_beds, db, nh.id, 1) and not denied(pg.check_beds, db, nh.id, 0)
assert denied(pg.check_beds, db, clinic_basic.id, 1)
assert not denied(pg.check_beds, db, big.id, 500)

# file size and storage
assert denied(pg.check_upload, db, clinic_basic.id, 11 * pg.MB)
assert not denied(pg.check_upload, db, clinic_basic.id, 1 * pg.MB, record=True) and clinic_basic.storage_used_bytes == pg.MB
clinic_basic.storage_used_bytes = 5 * pg.GB - 100; db.commit()
assert denied(pg.check_upload, db, clinic_basic.id, 200)

# trial: ends by time
t = hosp("clinic", "dictation", is_trial=True, trial_started_at=now - timedelta(days=8), trial_ends_at=now - timedelta(days=1))
assert plan_phase(t) == "ended" and ensure_hospital_status(db, t) is True and t.is_active is False and t.deactivation_reason == "trial_ended"
# trial: ends when the 1,000-credit pool is used up, before day 7
t2 = hosp("clinic", "dictation", is_trial=True, trial_ends_at=now + timedelta(days=5))
db.add(HospitalWallet(hospital_id=t2.id, scribe_mode="dictation", pool_total_units=60000, pool_remaining_units=0)); db.commit()
assert ensure_hospital_status(db, t2) is True and t2.deactivation_reason == "trial_ended"
t3 = hosp("clinic", "dictation", is_trial=True, trial_ends_at=now + timedelta(days=5))
assert ensure_hospital_status(db, t3) is False and scribe_period_active(t3)

# paid plan: scribe stops at plan end, other features keep working for the grace days, then deactivation
p = hosp("clinic", "dictation", plan_start_date=now - timedelta(days=365), plan_end_date=now - timedelta(days=2))
assert plan_phase(p) == "grace" and not scribe_period_active(p) and ensure_hospital_status(db, p) is False
p.plan_end_date = now - timedelta(days=5); db.commit()
assert ensure_hospital_status(db, p) is True and p.deactivation_reason == "plan_ended"
f = hosp("clinic", "dictation", plan_start_date=now + timedelta(days=3), plan_end_date=now + timedelta(days=368))
assert plan_phase(f) == "not_started" and not scribe_period_active(f)

# 15-day banner and super-admin notice (once)
e = hosp("clinic", "plus", plan_start_date=now - timedelta(days=350), plan_end_date=now + timedelta(days=10))
far = hosp("clinic", "plus", plan_start_date=now - timedelta(days=100), plan_end_date=now + timedelta(days=200))
assert plan_end_banner(e) and not plan_end_banner(far)
before = db.query(SuperAdminEvent).filter_by(event_type="plan_ending").count()
run_status_sweep(db); run_status_sweep(db)
assert db.query(SuperAdminEvent).filter_by(event_type="plan_ending").count() == before + 1

# usage summary for the UI
u = pg.plan_usage(db, nh)
assert u["limits"]["beds"] == 15 and u["usage"]["beds"] == 15 and "ipd" in u["features"]
print("STEP 2 OK")