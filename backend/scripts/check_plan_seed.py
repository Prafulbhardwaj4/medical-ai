"""Step 1 check: builds every table in memory, seeds plans twice, prints a summary. Exits 1 on any mismatch."""
import importlib, os, pkgutil, sys

os.environ["DATABASE_URL"] = "sqlite://"
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SECRET_KEY", "check-plan-seed-secret-key-0123456789abcdef")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.models as pkg
for m in pkgutil.iter_modules(pkg.__path__):
    importlib.import_module(f"app.models.{m.name}")
from app.database import Base, engine, SessionLocal
from app.models.plan import Plan, PlanVariant, PlanFeature, PlanRole
from app.models.doctor import UserRole
from app.utils.plan_seed import seed_plans

Base.metadata.create_all(bind=engine)
db = SessionLocal()
seed_plans(db)
counts = seed_plans(db)  # second run must not duplicate
assert counts == {"plans": 10, "variants": 20, "packs": 6, "limits": 3}, counts
assert "sub_admin" not in [r.value for r in UserRole]
for t in ("hospitals", "consultations", "invoices", "subscription_payments"):
    cols = {c.name for c in Base.metadata.tables[t].columns}
    assert not ({"tier", "pdf_path", "pilot_start_date"} & cols), t

def variant(ft, code, doctors):
    p = db.query(Plan).filter_by(facility_type=ft, code=code).one()
    return p, db.query(PlanVariant).filter_by(plan_id=p.id, doctors=doctors).one()

p, v = variant("nursing_home", "consultation", 4)
assert (v.price_year1, v.price_year2, v.yearly_credits) == (194999, 189999, 80000)
p, v = variant("clinic", "dictation", 2)
assert (v.price_year1, v.price_year2, v.yearly_credits) == (82999, 79999, 144000)
p, v = variant("hospital", "basic", 7)
assert (v.price_year1, v.price_year2) == (199999, 189999)

def feats(ft, code):
    p = db.query(Plan).filter_by(facility_type=ft, code=code).one()
    return {f.feature_key for f in db.query(PlanFeature).filter_by(plan_id=p.id)}
assert "lab" not in feats("clinic", "basic") and "lab" in feats("clinic", "plus")
assert "ipd" not in feats("clinic", "consultation") and "ipd" in feats("nursing_home", "basic")
assert "scribe_dictation" not in feats("hospital", "basic")
p = db.query(Plan).filter_by(facility_type="hospital", code="basic").one()
assert "assistant" in {r.role for r in db.query(PlanRole).filter_by(plan_id=p.id)}
print("STEP 1 OK", counts)