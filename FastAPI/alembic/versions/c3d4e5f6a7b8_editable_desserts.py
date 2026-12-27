"""Editable desserts: dessert_config (Settings) and event_dessert_choices (per event), user 2026-12-26.

Two new tables only. The server also creates missing tables at startup, so they may already exist."""
from alembic import op
import sqlalchemy as sa

revision = 'c3d4e5f6a7b8'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


def _base():
    return [
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    ]


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if 'dessert_config' not in tables:
        op.create_table('dessert_config', *_base(), sa.Column('payload', sa.JSON(), nullable=False))
    if 'event_dessert_choices' not in tables:
        op.create_table(
            'event_dessert_choices', *_base(),
            sa.Column('event_id', sa.Integer(), sa.ForeignKey('events.id', ondelete='CASCADE'), nullable=False, unique=True),
            sa.Column('payload', sa.JSON(), nullable=False))


def downgrade():
    op.drop_table('event_dessert_choices')
    op.drop_table('dessert_config')
