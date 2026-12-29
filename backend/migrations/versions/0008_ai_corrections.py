"""AI note snapshot and the log of doctor corrections"""
from alembic import op
import sqlalchemy as sa

revision = "0008_ai_corrections"
down_revision = "0007_master_verified"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "ai_note" not in {c["name"] for c in inspector.get_columns("consultations")}:
        op.add_column("consultations", sa.Column("ai_note", sa.Text(), nullable=True))
    if "ai_corrections" not in inspector.get_table_names():
        op.create_table(
            "ai_corrections",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("hospital_id", sa.Integer(), sa.ForeignKey("hospitals.id"), nullable=False, index=True),
            sa.Column("mode", sa.String(), nullable=False),
            sa.Column("field", sa.String(), nullable=False),
            sa.Column("ai_value", sa.Text(), nullable=True),
            sa.Column("doctor_value", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    op.drop_table("ai_corrections")
    with op.batch_alter_table("consultations") as batch:
        batch.drop_column("ai_note")