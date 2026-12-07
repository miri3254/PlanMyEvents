"""Tray menus cost per tray (user 2026-12-07): menu_categories.tray_cost + approval snapshot
event_tray_selections.cost_per_tray. Additive, nullable, idempotent."""
from alembic import op
import sqlalchemy as sa

revision = 'u4d5e6f7a8b9'
down_revision = 't3c4d5e6f7a8'
branch_labels = None
depends_on = None


def _has(table, column):
    return column in {c['name'] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade():
    if not _has('menu_categories', 'tray_cost'):
        op.add_column('menu_categories', sa.Column('tray_cost', sa.Float(), nullable=True))
    if not _has('event_tray_selections', 'cost_per_tray'):
        op.add_column('event_tray_selections', sa.Column('cost_per_tray', sa.Float(), nullable=True))


def downgrade():
    with op.batch_alter_table('event_tray_selections') as batch:
        batch.drop_column('cost_per_tray')
    with op.batch_alter_table('menu_categories') as batch:
        batch.drop_column('tray_cost')
