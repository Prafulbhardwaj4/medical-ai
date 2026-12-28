"""AI note fields on consultations; approved history and current medicines on patients"""
from alembic import op
import sqlalchemy as sa

revision = "0006_ai_note_fields"
down_revision = "0005_invoice_checkin_index"
branch_labels = None
depends_on = None

_COLUMNS = {"consultations": ("past_history", "current_medicines", "allergies", "red_flags", "referral"),
            "patients": ("past_history", "current_medicines")}


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    for table, columns in _COLUMNS.items():
        have = {c["name"] for c in inspector.get_columns(table)}
        for name in columns:
            if name not in have:
                op.add_column(table, sa.Column(name, sa.Text(), nullable=True))


def downgrade() -> None:
    for table, columns in _COLUMNS.items():
        with op.batch_alter_table(table) as batch:
            for name in columns:
                batch.drop_column(name)