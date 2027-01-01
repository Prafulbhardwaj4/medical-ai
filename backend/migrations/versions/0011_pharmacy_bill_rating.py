"""pharmacy bill rating"""
from alembic import op
import sqlalchemy as sa

revision = "0011_pharmacy_bill_rating"
down_revision = "0010_pharmacy_core"
branch_labels = None
depends_on = None


def upgrade():
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("pharmacy_visits")}
    for name, kind in (("rating", sa.Integer), ("rating_comment", sa.Text)):
        if name not in have:
            op.add_column("pharmacy_visits", sa.Column(name, kind, nullable=True))


def downgrade():
    op.drop_column("pharmacy_visits", "rating_comment")
    op.drop_column("pharmacy_visits", "rating")