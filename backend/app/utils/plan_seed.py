from app.data.plan_catalog import LIMITS, PLANS, SCRIBE, TOPUP_PACKS
from app.models.plan import FacilityLimit, Plan, PlanVariant, PlanFeature, PlanRole, TopupPack


def _upsert(db, model, keys, values):
    row = db.query(model).filter_by(**keys).first()
    if row is None:
        row = model(**keys)
        db.add(row)
    for k, v in values.items():
        setattr(row, k, v)
    return row


def seed_plans(db) -> dict:
    """Safe to run on every start: updates rows to match plan_catalog.py, never duplicates."""
    for ft, lim in LIMITS.items():
        _upsert(db, FacilityLimit, {"facility_type": ft}, lim)

    scribe_cols = ("monthly_credits_per_doctor", "yearly_credits_per_doctor", "rate_units_per_sec",
                   "overage_units_per_sec", "display_step_units", "trial_credits", "trial_days")
    for order, (ft, code, name, mode, features, roles, variants) in enumerate(PLANS):
        vals = {c: None for c in scribe_cols}
        vals.update(SCRIBE[mode])
        vals.update(name=name, scribe_mode=mode, sort_order=order, is_active=True)
        plan = _upsert(db, Plan, {"facility_type": ft, "code": code}, vals)
        db.flush()

        db.query(PlanFeature).filter_by(plan_id=plan.id).delete()
        db.query(PlanRole).filter_by(plan_id=plan.id).delete()
        for f in features:
            db.add(PlanFeature(plan_id=plan.id, feature_key=f))
        for r in roles:
            db.add(PlanRole(plan_id=plan.id, role=r))
        for doctors, y1, y2, credits in variants:
            _upsert(db, PlanVariant, {"plan_id": plan.id, "doctors": doctors},
                    dict(price_year1=y1, price_year2=y2, yearly_credits=credits))

    for mode, size, credits, price in TOPUP_PACKS:
        _upsert(db, TopupPack, {"scribe_mode": mode, "size_key": size}, dict(credits=credits, price=price))

    db.commit()
    return {"plans": db.query(Plan).count(), "variants": db.query(PlanVariant).count(),
            "packs": db.query(TopupPack).count(), "limits": db.query(FacilityLimit).count()}