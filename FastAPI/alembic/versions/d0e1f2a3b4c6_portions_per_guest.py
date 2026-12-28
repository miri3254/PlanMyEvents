"""event_calculation_settings.portions_per_guest: portions for each guest on a sweet table or from trays;
null = the number of Settings. User 2026-12-28. Additive only."""
from alembic import op
import sqlalchemy as sa

revision = 'd0e1f2a3b4c6'
down_revision = 'c9d0e1f2a3b5'
branch_labels = None
depends_on = None


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('event_calculation_settings')}
    if 'portions_per_guest' not in columns:
        op.add_column('event_calculation_settings', sa.Column('portions_per_guest', sa.Float(), nullable=True))


def downgrade():
    op.drop_column('event_calculation_settings', 'portions_per_guest')
