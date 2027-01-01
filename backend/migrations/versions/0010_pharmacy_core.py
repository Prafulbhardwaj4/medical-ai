"""pharmacy module: core tables and patient default location"""
from alembic import op
import sqlalchemy as sa

revision = "0010_pharmacy_core"
down_revision = "0009_perf_indexes"
branch_labels = None
depends_on = None

TABLES = ["pharmacy_profiles", "pharmacy_files", "pharmacy_stock_returns",
          "pharmacy_destruction_register", "pharmacy_visits"]


def _c(name, type_=sa.String, null=False, **kw):
    return sa.Column(name, type_, nullable=null, **kw)


def _fk(name, target, null=False):
    return sa.Column(name, sa.Integer, sa.ForeignKey(f"{target}.id"), nullable=null)


def _id():
    return sa.Column("id", sa.Integer, primary_key=True)


def _table(name, *items, index=(), unique=()):
    if name in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(name, _id(), *items)
    for col in index:
        op.create_index(f"ix_{name}_{col}", name, [col])
    for col in unique:
        op.create_index(f"ix_{name}_{col}", name, [col], unique=True)


def upgrade() -> None:
    _table(
        "pharmacy_profiles",
        _fk("hospital_id", "hospitals"),
        _c("business_type"), _c("username", sa.String(30)), _c("licence_no", sa.String(60)),
        _c("licence_holder"), _c("owner_name"), _c("mobile"), _c("email"),
        _c("pharmacist_name"), _c("pharmacist_reg_no"), _c("status"),
        _c("trial_start", sa.DateTime, True), _c("trial_end", sa.DateTime, True),
        _c("grace_days", sa.Integer, True), _c("documents_due_at", sa.DateTime, True),
        _c("qr_enabled", sa.Boolean), _c("public_page_enabled", sa.Boolean), _c("trial_banner_off", sa.Boolean),
        _c("last_stock_updated_at", sa.DateTime, True), _c("created_at", sa.DateTime),
        sa.CheckConstraint("business_type IN ('retail','wholesale')", name="ck_pharmacy_business_type"),
        sa.CheckConstraint("status IN ('trial','active','grace','inactive')", name="ck_pharmacy_status"),
        unique=("hospital_id", "username", "licence_no"),
    )
    _table(
        "pharmacy_files",
        _fk("hospital_id", "hospitals"),
        _c("kind"), _c("storage_key"), _c("thumb_key"), _c("medium_key"), _c("status"),
        _fk("consent_by", "doctors"), _c("consent_at", sa.DateTime), _c("consent_text", sa.Text),
        _fk("uploaded_by", "doctors"), _c("created_at", sa.DateTime),
        sa.CheckConstraint("kind IN ('front_photo','pharmacist_photo','owner_photo','licence_copy')", name="ck_pharmacy_file_kind"),
        sa.CheckConstraint("status IN ('pending','approved','rejected','replaced')", name="ck_pharmacy_file_status"),
        index=("hospital_id",),
    )
    _table(
        "pharmacy_stock_returns",
        _fk("hospital_id", "hospitals"), _c("return_type"), _c("reason", sa.Text),
        _fk("medicine_id", "hospital_medicines"), _fk("batch_id", "medicine_batches", True),
        _c("batch_number", null=True), _c("quantity", sa.Integer),
        _fk("invoice_id", "invoices", True), _fk("credit_note_id", "credit_debit_notes", True),
        _fk("refund_id", "refunds", True), _c("supplier_credit_note_no", null=True),
        _fk("created_by", "doctors"), _c("created_at", sa.DateTime),
        sa.CheckConstraint("return_type IN ('customer_return','dispensing_error','wholesaler_return')", name="ck_stock_return_type"),
        sa.CheckConstraint("quantity > 0", name="ck_stock_return_qty"),
        index=("hospital_id",),
    )
    _table(
        "pharmacy_destruction_register",
        _fk("hospital_id", "hospitals"), _fk("stock_return_id", "pharmacy_stock_returns"),
        _c("medicine_name"), _c("quarantined_at", sa.DateTime), _c("destroyed_on", sa.Date, True),
        _c("witness_name", null=True), _c("notes", sa.Text, True), _fk("destroyed_by", "doctors", True),
        index=("hospital_id",), unique=("stock_return_id",),
    )
    _table(
        "pharmacy_visits",
        _fk("hospital_id", "hospitals"), _fk("patient_id", "patients"), _fk("invoice_id", "invoices"),
        _c("created_at", sa.DateTime),
        index=("hospital_id", "patient_id"), unique=("invoice_id",),
    )
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("patient_accounts")}
    for col in ("default_state", "default_city"):
        if col not in have:
            op.add_column("patient_accounts", sa.Column(col, sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("patient_accounts") as batch:
        batch.drop_column("default_city")
        batch.drop_column("default_state")
    for name in reversed(TABLES):
        op.drop_table(name)