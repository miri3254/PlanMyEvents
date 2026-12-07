"""Caterer-editable driver sheet text: Settings default + per-event copy (user 2026-11-30).

Additive new table only. Idempotent: the app's startup create_all may already have created it.
"""
from alembic import op
import sqlalchemy as sa

revision = 't3c4d5e6f7a8'
down_revision = 's2b3c4d5e6f7'
branch_labels = None
depends_on = None


def upgrade():
    if 'document_texts' in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        'document_texts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('key', sa.String(100), nullable=False),
        sa.Column('event_id', sa.Integer(), sa.ForeignKey('events.id', ondelete='CASCADE'), nullable=True),
        sa.Column('html', sa.Text(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('key', 'event_id', name='uq_document_texts_key_event'),
    )
    op.create_index('ix_document_texts_key', 'document_texts', ['key'])
    op.create_index('ix_document_texts_event_id', 'document_texts', ['event_id'])


def downgrade():
    op.drop_table('document_texts')
