"""table_setting_kinds.default_profiles: the kinds of menu a set is the default of.
event_calculation_settings.table_setting: the set chosen or edited in one event; null = by the menu.
User 2026-12-28. Additive only."""
from alembic import op
import sqlalchemy as sa

revision = 'c9d0e1f2a3b5'
down_revision = 'b8c9d0e1f2a4'
branch_labels = None
depends_on = None

COLUMNS = (('table_setting_kinds', 'default_profiles'), ('event_calculation_settings', 'table_setting'))


def upgrade():
    inspector = sa.inspect(op.get_bind())
    for table, column in COLUMNS:
        if column not in {c['name'] for c in inspector.get_columns(table)}:
            op.add_column(table, sa.Column(column, sa.JSON(), nullable=True))


def downgrade():
    for table, column in COLUMNS:
        op.drop_column(table, column)
