"""pharmacy trial signup and plan tiers"""
from alembic import op
import sqlalchemy as sa

revision = "0012_pharmacy_signup_plans"
down_revision = "0011_pharmacy_bill_rating"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = inspector.get_table_names()
    if "pharmacy_plans" not in tables:
        op.create_table(
            "pharmacy_plans",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("code", sa.String(30), nullable=False),
            sa.Column("name", sa.String, nullable=False),
            sa.Column("price_yearly", sa.Float, nullable=True),
            sa.Column("sort_order", sa.Integer, nullable=False),
            sa.Column("is_active", sa.Boolean, nullable=False),
        )
        op.create_index("ix_pharmacy_plans_code", "pharmacy_plans", ["code"], unique=True)
    if "pharmacy_signups" not in tables:
        op.create_table(
            "pharmacy_signups",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("token", sa.String(64), nullable=False),
            sa.Column("mobile", sa.String, nullable=False),
            sa.Column("licence_no", sa.String(60), nullable=False),
            sa.Column("data", sa.Text, nullable=False),
            sa.Column("code_hash", sa.String(64), nullable=False),
            sa.Column("attempts", sa.Integer, nullable=False),
            sa.Column("expires_at", sa.DateTime, nullable=False),
            sa.Column("used_at", sa.DateTime, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
        )
        op.create_index("ix_pharmacy_signups_token", "pharmacy_signups", ["token"], unique=True)
        for col in ("mobile", "licence_no", "created_at"):
            op.create_index(f"ix_pharmacy_signups_{col}", "pharmacy_signups", [col])
    if "plan_id" not in {c["name"] for c in inspector.get_columns("pharmacy_profiles")}:
        # no database-level foreign key: SQLite cannot add one later; the API checks the id
        op.add_column("pharmacy_profiles", sa.Column("plan_id", sa.Integer, nullable=True))


def downgrade() -> None:
    op.drop_column("pharmacy_profiles", "plan_id")
    op.drop_table("pharmacy_signups")
    op.drop_table("pharmacy_plans")