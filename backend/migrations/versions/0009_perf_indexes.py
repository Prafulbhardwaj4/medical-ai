"""indexes on the columns that list screens filter by"""
from alembic import op
import sqlalchemy as sa

revision = "0009_perf_indexes"
down_revision = "0008_ai_corrections"
branch_labels = None
depends_on = None

INDEXES = [
    ("doctors", "hospital_id"), ("hospital_medicines", "hospital_id"),
    ("checkins", "patient_id"), ("checkins", "doctor_id"),
    ("checkins", "created_by"), ("checkins", "vitals_recorded_by"),
    ("admissions", "patient_id"), ("invoices", "patient_id"), ("invoices", "admission_id"),
    ("test_orders", "consultation_id"), ("test_orders", "patient_id"),
    ("medicine_orders", "consultation_id"), ("medicine_orders", "hospital_id"),
    ("radiology_orders", "consultation_id"), ("opd_charges", "checkin_id"),
    ("test_catalog_parameters", "test_catalog_item_id"),
]


def _existing(table):
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    for table, column in INDEXES:
        name = f"ix_{table}_{column}"
        if name not in _existing(table):
            op.create_index(name, table, [column])


def downgrade() -> None:
    for table, column in INDEXES:
        name = f"ix_{table}_{column}"
        if name in _existing(table):
            op.drop_index(name, table_name=table)