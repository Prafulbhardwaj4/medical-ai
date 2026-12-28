"""platelet count in cells per cumm instead of lakhs"""
from alembic import op

revision = "0003_platelet_units"
down_revision = "0002_trial_credits"
branch_labels = None
depends_on = None

_SET = ("unit = '/cumm', reference_range_male = '150000-410000', reference_range_female = '150000-410000', "
        "critical_low = critical_low * 100000, critical_high = critical_high * 100000")
_WHERE = "WHERE lower(name) = 'platelet count' AND reference_range_male = '1.5-4.1'"


def upgrade() -> None:
    op.execute(f"UPDATE master_test_parameters SET {_SET} {_WHERE}")
    op.execute(f"UPDATE test_catalog_parameters SET {_SET}, "
               "ref_low_male = ref_low_male * 100000, ref_high_male = ref_high_male * 100000, "
               f"ref_low_female = ref_low_female * 100000, ref_high_female = ref_high_female * 100000 {_WHERE}")


def downgrade() -> None:
    pass