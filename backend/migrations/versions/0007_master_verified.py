"""brand names and a verified flag on master medicines"""
from alembic import op
import sqlalchemy as sa

revision = "0007_master_verified"
down_revision = "0006_ai_note_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("master_medicines")}
    if "brand_names" not in have:
        op.add_column("master_medicines", sa.Column("brand_names", sa.Text(), nullable=True))
    if "verified" not in have:
        op.add_column("master_medicines", sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("master_medicines") as batch:
        batch.drop_column("verified")
        batch.drop_column("brand_names")