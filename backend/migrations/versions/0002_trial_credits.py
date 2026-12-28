"""per-hospital free trial credits"""
from alembic import op
import sqlalchemy as sa

revision = "0002_trial_credits"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "trial_credits" not in [c["name"] for c in sa.inspect(op.get_bind()).get_columns("hospitals")]:
        op.add_column("hospitals", sa.Column("trial_credits", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("hospitals") as batch:
        batch.drop_column("trial_credits")