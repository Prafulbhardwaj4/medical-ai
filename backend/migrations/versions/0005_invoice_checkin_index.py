"""index on invoices.checkin_id"""
from alembic import op
import sqlalchemy as sa

revision = "0005_invoice_checkin_index"
down_revision = "0004_invoices_per_visit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    names = [i["name"] for i in sa.inspect(op.get_bind()).get_indexes("invoices")]
    if "ix_invoices_checkin_id" not in names:
        op.create_index("ix_invoices_checkin_id", "invoices", ["checkin_id"])


def downgrade() -> None:
    op.drop_index("ix_invoices_checkin_id", table_name="invoices")