"""data-driven pharmacy tiers; existing pharmacies become Free trial with their current dates"""
from alembic import op
import sqlalchemy as sa

revision = "0013_pharmacy_tiers"
down_revision = "0012_pharmacy_signup_plans"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()
    if "pharmacy_tiers" not in tables:
        op.create_table(
            "pharmacy_tiers",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("code", sa.String(30), nullable=False),
            sa.Column("name", sa.String, nullable=False),
            sa.Column("name_hi", sa.String, nullable=False),
            sa.Column("billing_type", sa.String(10), nullable=False),
            sa.Column("duration_days", sa.Integer, nullable=False),
            sa.Column("price_per_period", sa.Numeric(10, 2), nullable=True),
            sa.Column("features", sa.JSON, nullable=False),
            sa.Column("is_active", sa.Boolean, nullable=False),
            sa.Column("sort_order", sa.Integer, nullable=False),
            sa.Column("description", sa.Text, nullable=False),
            sa.Column("description_hi", sa.Text, nullable=False),
            sa.Column("internal_note", sa.Text, nullable=True),
            sa.CheckConstraint("billing_type IN ('trial','monthly')", name="ck_pharmacy_tier_billing"),
        )
        op.create_index("ix_pharmacy_tiers_code", "pharmacy_tiers", ["code"], unique=True)
    if "pharmacy_tier_history" not in tables:
        op.create_table(
            "pharmacy_tier_history",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("hospital_id", sa.Integer, sa.ForeignKey("hospitals.id"), nullable=False),
            sa.Column("from_tier", sa.String(30), nullable=True),
            sa.Column("tier_code", sa.String(30), nullable=False),
            sa.Column("action", sa.String(30), nullable=False),
            sa.Column("ends_at", sa.DateTime, nullable=True),
            sa.Column("amount", sa.Numeric(10, 2), nullable=True),
            sa.Column("paid_on", sa.Date, nullable=True),
            sa.Column("note", sa.Text, nullable=True),
            sa.Column("changed_by", sa.Integer, sa.ForeignKey("doctors.id"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
        )
        op.create_index("ix_pharmacy_tier_history_hospital_id", "pharmacy_tier_history", ["hospital_id"])

    have = {c["name"] for c in inspector.get_columns("pharmacy_profiles")}
    if "tier_code" not in have:
        op.add_column("pharmacy_profiles",
                      sa.Column("tier_code", sa.String(30), nullable=False, server_default="free_trial"))
    if "tier_started_at" not in have:
        op.add_column("pharmacy_profiles", sa.Column("tier_started_at", sa.DateTime, nullable=True))
    if "paid_until" not in have:
        op.add_column("pharmacy_profiles", sa.Column("paid_until", sa.DateTime, nullable=True))

    tiers = sa.table(
        "pharmacy_tiers", sa.column("code", sa.String), sa.column("name", sa.String),
        sa.column("name_hi", sa.String), sa.column("billing_type", sa.String),
        sa.column("duration_days", sa.Integer), sa.column("price_per_period", sa.Numeric),
        sa.column("features", sa.JSON), sa.column("is_active", sa.Boolean), sa.column("sort_order", sa.Integer),
        sa.column("description", sa.Text), sa.column("description_hi", sa.Text))
    features = {"stock": True, "billing": True, "public_page": True, "qr": True}
    for code, name, name_hi, billing, days, price, order, text, text_hi in (
        ("free_trial", "Free trial", "मुफ़्त trial", "trial", 90, None, 1,
         "All features for 90 days. No payment.", "90 दिन तक सभी features। कोई भुगतान नहीं।"),
        ("foundation", "Foundation", "Foundation", "monthly", 30, 1000, 2,
         "All features. ₹1,000 per month, GST extra.", "सभी features। ₹1,000 प्रति माह, GST अलग।"),
    ):
        if not bind.execute(sa.select(tiers.c.code).where(tiers.c.code == code)).first():
            bind.execute(tiers.insert().values(
                code=code, name=name, name_hi=name_hi, billing_type=billing, duration_days=days,
                price_per_period=price, features=features, is_active=True, sort_order=order,
                description=text, description_hi=text_hi))

    # Only new columns are written: status and every existing date stay as they are.
    op.execute("UPDATE pharmacy_profiles SET tier_started_at = COALESCE(trial_start, created_at) "
               "WHERE tier_started_at IS NULL")
    op.execute(
        "INSERT INTO pharmacy_tier_history (hospital_id, tier_code, action, ends_at, created_at) "
        "SELECT p.hospital_id, p.tier_code, 'migrated', "
        "CASE WHEN p.status = 'active' THEN NULL ELSE p.trial_end END, CURRENT_TIMESTAMP "
        "FROM pharmacy_profiles p WHERE NOT EXISTS "
        "(SELECT 1 FROM pharmacy_tier_history h WHERE h.hospital_id = p.hospital_id)")


def downgrade() -> None:
    for column in ("paid_until", "tier_started_at", "tier_code"):
        op.drop_column("pharmacy_profiles", column)
    op.drop_table("pharmacy_tier_history")
    op.drop_table("pharmacy_tiers")