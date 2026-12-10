"""events.stock_plan + dishware_type normalised to Hebrew labels.

events.stock_plan: what the event takes from stock, frozen at approval (2026-12-10).

{"products": {"<id>": amount}, "tools": {"<id>": units}, "deducted": {...same shape...}}
Editing a recipe after approval no longer changes what is deducted; a restore returns
exactly what was deducted. NULL = older events: deduction falls back to the live recipe."""
from alembic import op
import sqlalchemy as sa

revision = 'b2c3d4e5f6a7'
down_revision = 'a1b2c3d4e5f6'
branch_labels = None
depends_on = None


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('events')}
    if 'stock_plan' not in columns:
        op.add_column('events', sa.Column('stock_plan', sa.JSON(), nullable=True))
    # Item 23: rolls_enabled was ignored until now, so a stored 0 never removed rolls.
    # Keep every existing event as it calculates today; from now on the switch works.
    op.execute("UPDATE event_calculation_settings SET rolls_enabled = 1")
    # Item 35: events.dishware_type uses the Hebrew labels only.
    op.execute("UPDATE events SET dishware_type = 'חד פעמי' WHERE dishware_type = 'disposable'")
    op.execute("UPDATE events SET dishware_type = 'כלים אמיתיים' WHERE dishware_type = 'real'")
    op.execute("UPDATE events SET dishware_type = 'משולב' WHERE dishware_type = 'mixed'")


def downgrade():
    with op.batch_alter_table('events') as batch:
        batch.drop_column('stock_plan')
