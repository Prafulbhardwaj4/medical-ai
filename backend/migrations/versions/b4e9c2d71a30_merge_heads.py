"""merge the two heads (hospital_internal_notes and whatsapp_auto_send)

Changes nothing in the database. It only joins the two branches so that `alembic upgrade head` works again.
"""
revision = 'b4e9c2d71a30'
down_revision = ('0784b41ab01b', 'a7c3e91d5b24')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass