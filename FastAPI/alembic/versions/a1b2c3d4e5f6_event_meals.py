"""Event meals: a second meal of the same event points at the first one (user 2026-12-09).

Revision ID: a1b2c3d4e5f6
Revises: z9c0d1e2f3a4
"""
from alembic import op
import sqlalchemy as sa

revision = 'a1b2c3d4e5f6'
down_revision = 'z9c0d1e2f3a4'
branch_labels = None
depends_on = None


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('events')}
    if 'parent_event_id' not in columns:
        with op.batch_alter_table('events') as batch:
            batch.add_column(sa.Column('parent_event_id', sa.Integer(), nullable=True))
            batch.create_index('ix_events_parent_event_id', ['parent_event_id'])
            batch.create_foreign_key('fk_events_parent_event_id', 'events', ['parent_event_id'], ['id'], ondelete='SET NULL')


def downgrade():
    with op.batch_alter_table('events') as batch:
        batch.drop_constraint('fk_events_parent_event_id', type_='foreignkey')
        batch.drop_index('ix_events_parent_event_id')
        batch.drop_column('parent_event_id')
