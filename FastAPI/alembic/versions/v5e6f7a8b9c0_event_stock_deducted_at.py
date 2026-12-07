"""events.stock_deducted_at: guards double stock deduction / restore (2026-12-07).
Backfill: completed events already had their stock deducted on completion."""
from alembic import op
import sqlalchemy as sa

revision = 'v5e6f7a8b9c0'
down_revision = 'u4d5e6f7a8b9'
branch_labels = None
depends_on = None


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('events')}
    if 'stock_deducted_at' not in columns:
        op.add_column('events', sa.Column('stock_deducted_at', sa.DateTime(), nullable=True))
    op.execute("UPDATE events SET stock_deducted_at = COALESCE(updated_at, date) "
               "WHERE status IN ('COMPLETED', 'הסתיים') AND stock_deducted_at IS NULL")


def downgrade():
    with op.batch_alter_table('events') as batch:
        batch.drop_column('stock_deducted_at')
