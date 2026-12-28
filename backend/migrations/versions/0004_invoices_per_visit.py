"""a visit can have several invoices (pharmacy, supplementary)"""
from alembic import op
import sqlalchemy as sa

revision = "0004_invoices_per_visit"
down_revision = "0003_platelet_units"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for uq in sa.inspect(op.get_bind()).get_unique_constraints("invoices"):
        if uq["column_names"] == ["checkin_id"]:
            with op.batch_alter_table("invoices", naming_convention={"uq": "uq_%(table_name)s_%(column_0_name)s"}) as batch:
                batch.drop_constraint(uq["name"] or "uq_invoices_checkin_id", type_="unique")


def downgrade() -> None:
    pass