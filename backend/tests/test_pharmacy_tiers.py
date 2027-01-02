import importlib.util
import os
from datetime import timedelta

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.models.pharmacy import PharmacyProfile, PharmacyTier, PharmacyTierHistory
from app.services import pharmacy_lifecycle, pharmacy_public, pharmacy_tiers
from app.utils.timezone import now_ist_naive


@pytest.fixture()
def shop(db, make_hospital):
    def _make(username="shop-one", tier="free_trial"):
        h = make_hospital(username, facility_type="pharmacy")
        p = PharmacyProfile(hospital_id=h.id, username=username, licence_no=username, licence_holder="H",
                            owner_name="O", mobile="9000000001", email="", pharmacist_name="P",
                            pharmacist_reg_no="R")
        pharmacy_tiers.assign(db, p, tier, now_ist_naive(), action="created")
        db.add(p)
        db.commit()
        return p
    return _make


def _snapshot(p):
    return (p.tier_code, p.status, p.trial_start, p.trial_end, p.paid_until, p.documents_due_at)


def test_built_in_tiers(db):
    pharmacy_tiers.seed_tiers(db)
    pharmacy_tiers.seed_tiers(db)
    rows = db.query(PharmacyTier).order_by(PharmacyTier.sort_order).all()
    assert [(t.code, t.billing_type, t.duration_days) for t in rows] == [
        ("free_trial", "trial", 90), ("foundation", "monthly", 30)]
    assert rows[0].price_per_period is None and rows[1].price_per_period == 1000
    assert rows[0].features == rows[1].features


def test_changing_one_pharmacy_leaves_others_alone(db, shop):
    first, second = shop(), shop("shop-two")
    before = _snapshot(second)
    trial_end = first.trial_end
    pharmacy_tiers.assign(db, first, "foundation", now_ist_naive())
    db.commit()
    db.refresh(second)
    assert _snapshot(second) == before
    assert (first.tier_code, first.status, first.paid_until) == ("foundation", "active", trial_end)
    assert db.query(PharmacyTierHistory).filter_by(hospital_id=first.hospital_id).count() == 2


def test_a_new_row_is_enough_for_a_new_tier(db, shop):
    db.add(PharmacyTier(code="quarterly", name="Quarterly", name_hi="तिमाही", billing_type="monthly",
                        duration_days=91, price_per_period=2700, features={}))
    db.commit()
    p = shop(tier="quarterly")
    assert p.status == "active" and p.documents_due_at


@pytest.mark.parametrize("code", ["free_trial", "foundation"])
def test_documents_rule_on_every_tier(db, shop, code):
    p = shop(tier=code)
    p.paid_until = p.paid_until and now_ist_naive() + timedelta(days=30)
    later = now_ist_naive() + timedelta(days=8)
    assert pharmacy_lifecycle.state(db, p, later)["blocked"] == "documents"


def test_documents_deadline_cannot_be_left_out(db, make_hospital):
    h = make_hospital(facility_type="pharmacy")
    p = PharmacyProfile(hospital_id=h.id, username="no-date", licence_no="N1", licence_holder="H",
                        owner_name="O", mobile="9000000002", email="", pharmacist_name="P",
                        pharmacist_reg_no="R", documents_due_at=None)
    db.add(p)
    db.commit()
    assert (p.documents_due_at - now_ist_naive()).days in (6, 7)


def test_foundation_expiry_then_grace_then_hidden(db, shop):
    p = shop(tier="foundation")
    now = now_ist_naive()
    p.paid_until = now + timedelta(days=1)
    p.documents_due_at = None
    assert pharmacy_lifecycle.state(db, p, now)["blocked"] is None
    assert pharmacy_public._grace_state(p, now) is False
    assert pharmacy_lifecycle.state(db, p, now + timedelta(days=2))["blocked"] == "unpaid"
    assert pharmacy_public._grace_state(p, now + timedelta(days=2)) is True
    assert pharmacy_public._grace_state(p, now + timedelta(days=400)) is None


def test_old_activated_account_never_expires(db, shop):
    p = shop()
    p.status, p.trial_end = "active", now_ist_naive() - timedelta(days=200)
    p.documents_due_at = None
    assert pharmacy_lifecycle.state(db, p)["blocked"] is None
    assert pharmacy_public._grace_state(p, now_ist_naive()) is False


def test_unknown_or_same_tier_is_refused(db, shop):
    p = shop()
    for code in ("gold", "free_trial"):
        with pytest.raises(ValueError):
            pharmacy_tiers.assign(db, p, code, now_ist_naive())


def test_migration_keeps_existing_pharmacies(tmp_path):
    path = os.path.join(os.path.dirname(__file__), "..", "migrations", "versions", "0013_pharmacy_tiers.py")
    spec = importlib.util.spec_from_file_location("m0013", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = sa.create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as conn:
        for sql in (
            "CREATE TABLE hospitals (id INTEGER PRIMARY KEY)",
            "CREATE TABLE doctors (id INTEGER PRIMARY KEY)",
            "CREATE TABLE pharmacy_profiles (id INTEGER PRIMARY KEY, hospital_id INTEGER, status TEXT, "
            "trial_start DATETIME, trial_end DATETIME, created_at DATETIME)",
            "INSERT INTO pharmacy_profiles VALUES (1, 1, 'trial', '2026-11-01', '2027-01-30', '2026-11-01')",
        ):
            conn.execute(sa.text(sql))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            migration.upgrade()  # safe to repeat
        row = conn.execute(sa.text(
            "SELECT tier_code, status, trial_start, trial_end, tier_started_at, paid_until "
            "FROM pharmacy_profiles")).one()
        assert tuple(row) == ("free_trial", "trial", "2026-11-01", "2027-01-30", "2026-11-01", None)
        assert conn.execute(sa.text("SELECT COUNT(*) FROM pharmacy_tier_history")).scalar() == 1
        assert conn.execute(sa.text("SELECT COUNT(*) FROM pharmacy_tiers")).scalar() == 2