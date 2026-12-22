"""Writes frontend-tests/plans.json (every plan's features and roles, straight from the seed data) for the Node tests.
Run by scripts/check_all.py before the frontend tests."""
import json, os, sys

os.environ["DATABASE_URL"] = "sqlite://"
os.environ.setdefault("ENVIRONMENT", "test")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import importlib, pkgutil

import app.models as pkg
for m in pkgutil.iter_modules(pkg.__path__):
    importlib.import_module(f"app.models.{m.name}")
from app.database import Base, engine, SessionLocal
from app.models.plan import Plan, PlanFeature, PlanRole
from app.utils.plan_seed import seed_plans

Base.metadata.create_all(bind=engine)
db = SessionLocal()
seed_plans(db)
out = {}
for p in db.query(Plan).order_by(Plan.id).all():
    out[f"{p.facility_type}:{p.code}"] = {
        "facility_type": p.facility_type, "code": p.code, "scribe_mode": p.scribe_mode,
        "features": sorted(r[0] for r in db.query(PlanFeature.feature_key).filter(PlanFeature.plan_id == p.id)),
        "roles": sorted(r[0] for r in db.query(PlanRole.role).filter(PlanRole.plan_id == p.id)),
    }
target = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend-tests", "plans.json"))
os.makedirs(os.path.dirname(target), exist_ok=True)
with open(target, "w", encoding="utf-8") as f:
    json.dump(out, f, indent=1, sort_keys=True)
print("OK", len(out), "plans ->", target)