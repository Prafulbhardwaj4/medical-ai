from sqlalchemy import Column, Integer, String, Boolean, ForeignKey, UniqueConstraint
from app.database import Base

# Credits are stored as integer "units" so every deduction is exact: 1 credit = 60 units.
# Dictation  = 5 units per second (5 credits/min), overage = 7 units/s. Consultation = 1 unit/s (1 credit/min).
UNITS_PER_CREDIT = 60


class FacilityLimit(Base):
    """Limits per hospital type (clinic | nursing_home | hospital). Data, not code."""
    __tablename__ = "facility_limits"

    id = Column(Integer, primary_key=True, index=True)
    facility_type = Column(String, unique=True, nullable=False)
    label = Column(String, nullable=False)
    included_doctors = Column(Integer, nullable=False)
    max_doctors = Column(Integer, nullable=False)
    max_beds = Column(Integer, nullable=True)         # 0 = no IPD, NULL = unlimited
    max_staff_users = Column(Integer, nullable=True)  # NULL = unlimited; counts active non-doctor accounts
    storage_gb = Column(Integer, nullable=False)
    max_file_mb = Column(Integer, nullable=False, default=10)


class Plan(Base):
    __tablename__ = "plans"
    __table_args__ = (UniqueConstraint("facility_type", "code", name="uq_plan_type_code"),)

    id = Column(Integer, primary_key=True, index=True)
    facility_type = Column(String, nullable=False, index=True)
    code = Column(String, nullable=False)              # basic | plus | dictation | consultation
    name = Column(String, nullable=False)
    scribe_mode = Column(String, nullable=False, default="none")  # none | dictation | consultation
    monthly_credits_per_doctor = Column(Integer, nullable=True)   # dictation: 6000
    yearly_credits_per_doctor = Column(Integer, nullable=True)    # dictation: 72000
    rate_units_per_sec = Column(Integer, nullable=True)           # units deducted per recorded second
    overage_units_per_sec = Column(Integer, nullable=True)        # dictation after monthly allowance is used up
    display_step_units = Column(Integer, nullable=True)           # balance shown rounded DOWN to this step
    trial_credits = Column(Integer, nullable=True)                # free trial pool (Dictation plans)
    trial_days = Column(Integer, nullable=True)
    sort_order = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)


class PlanVariant(Base):
    """One priced row per plan and doctor count (e.g. Clinic Basic, 2 doctors)."""
    __tablename__ = "plan_variants"
    __table_args__ = (UniqueConstraint("plan_id", "doctors", name="uq_plan_variant_doctors"),)

    id = Column(Integer, primary_key=True, index=True)
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=False, index=True)
    doctors = Column(Integer, nullable=False)
    price_year1 = Column(Integer, nullable=False)   # Rs per year, excluding GST
    price_year2 = Column(Integer, nullable=False)   # Rs per year from year 2, excluding GST
    yearly_credits = Column(Integer, nullable=False, default=0)


class PlanFeature(Base):
    __tablename__ = "plan_features"
    __table_args__ = (UniqueConstraint("plan_id", "feature_key", name="uq_plan_feature"),)

    id = Column(Integer, primary_key=True, index=True)
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=False, index=True)
    feature_key = Column(String, nullable=False)


class PlanRole(Base):
    """Roles a hospital on this plan may create."""
    __tablename__ = "plan_roles"
    __table_args__ = (UniqueConstraint("plan_id", "role", name="uq_plan_role"),)

    id = Column(Integer, primary_key=True, index=True)
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=False, index=True)
    role = Column(String, nullable=False)


class TopupPack(Base):
    __tablename__ = "topup_packs"
    __table_args__ = (UniqueConstraint("scribe_mode", "size_key", name="uq_topup_pack"),)

    id = Column(Integer, primary_key=True, index=True)
    scribe_mode = Column(String, nullable=False)    # dictation | consultation
    size_key = Column(String, nullable=False)       # small | medium | large
    credits = Column(Integer, nullable=False)
    price = Column(Integer, nullable=False)         # Rs, excluding GST