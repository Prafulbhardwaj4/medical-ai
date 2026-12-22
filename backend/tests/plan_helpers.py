"""Shared helpers for tests that build a hospital with a real plan (plans are data, so seed them first)."""
from app.models.plan import FacilityLimit, Plan
from app.utils.plan_seed import seed_plans


def plan_kwargs(db, facility_type="hospital", code="consultation", doctors=None):
    """Hospital(...) keyword arguments for a hospital on a seeded plan. Default: the biggest plan (everything allowed)."""
    seed_plans(db)
    plan = db.query(Plan).filter(Plan.facility_type == facility_type, Plan.code == code).one()
    lim = db.query(FacilityLimit).filter(FacilityLimit.facility_type == facility_type).one()
    return dict(facility_type=facility_type, plan_id=plan.id, doctors_allowed=doctors or lim.max_doctors)


def scribe_hospital(db, make_hospital, facility_type="clinic", code="dictation", doctors=None, name="Scribe H"):
    """A hospital on a scribe plan, with the plan year running and the credit pool granted."""
    from app.utils import credit_engine as ce
    from app.utils.timezone import now_ist_naive
    from datetime import timedelta
    start = now_ist_naive()
    kw = plan_kwargs(db, facility_type, code, doctors)
    h = make_hospital(name, plan_start_date=start, plan_end_date=start + timedelta(days=365), **kw)
    ce.grant_plan_credits(db, h, now=start)
    return h