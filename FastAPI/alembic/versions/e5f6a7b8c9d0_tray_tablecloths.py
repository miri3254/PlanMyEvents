"""event_calculation_settings.tray_tablecloths: the tablecloths of one tray event; null = the Settings default.
User 2026-12-27. Additive only."""
from alembic import op
import sqlalchemy as sa

revision = 'e5f6a7b8c9d0'
down_revision = 'd4e5f6a7b8c9'
branch_labels = None
depends_on = None


def upgrade():
    if 'tray_tablecloths' not in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('event_calculation_settings')}:
        op.add_column('event_calculation_settings', sa.Column('tray_tablecloths', sa.Integer(), nullable=True))


def downgrade():
    op.drop_column('event_calculation_settings', 'tray_tablecloths')
