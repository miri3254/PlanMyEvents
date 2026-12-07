"""event_calculation_settings.dish_order_quantities: manual order quantity per dish (2026-12-07).
Used for sweet-table pies, which default to 0 and are typed in the dish wizard when ordered."""
from alembic import op
import sqlalchemy as sa

revision = 'w6f7a8b9c0d1'
down_revision = 'v5e6f7a8b9c0'
branch_labels = None
depends_on = None


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('event_calculation_settings')}
    if 'dish_order_quantities' not in columns:
        op.add_column('event_calculation_settings', sa.Column('dish_order_quantities', sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table('event_calculation_settings') as batch:
        batch.drop_column('dish_order_quantities')
