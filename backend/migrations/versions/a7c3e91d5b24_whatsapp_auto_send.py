"""whatsapp auto send columns

Revision ID: a7c3e91d5b24
Revises: 3e8a1f5c9b27
"""
from alembic import op
import sqlalchemy as sa

revision = 'a7c3e91d5b24'
down_revision = '3e8a1f5c9b27'  # pilot_scribe_events (the current head)
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('whatsapp_messages', sa.Column('wa_template', sa.String(), nullable=True))
    op.add_column('whatsapp_messages', sa.Column('wa_params_enc', sa.Text(), nullable=True))
    op.add_column('whatsapp_messages', sa.Column('wa_message_id', sa.String(), nullable=True))
    op.add_column('whatsapp_messages', sa.Column('wa_status', sa.String(), nullable=True))
    op.add_column('whatsapp_messages', sa.Column('wa_error', sa.String(), nullable=True))
    op.add_column('whatsapp_messages', sa.Column('wa_attempts', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('whatsapp_messages', sa.Column('wa_sent_at', sa.DateTime(), nullable=True))
    op.create_index('ix_whatsapp_messages_wa_message_id', 'whatsapp_messages', ['wa_message_id'])


def downgrade():
    op.drop_index('ix_whatsapp_messages_wa_message_id', table_name='whatsapp_messages')
    for col in ('wa_sent_at', 'wa_attempts', 'wa_error', 'wa_status', 'wa_message_id', 'wa_params_enc', 'wa_template'):
        op.drop_column('whatsapp_messages', col)