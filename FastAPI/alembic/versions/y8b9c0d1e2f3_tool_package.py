"""Tool package: units per package and package price (disposable cost, user 2026-12-09).
Additive and idempotent: create_all at startup may already have added the columns."""
from alembic import op
import sqlalchemy as sa

revision = 'y8b9c0d1e2f3'
down_revision = 'x7a8b9c0d1e2'
branch_labels = None
depends_on = None


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('tools')}
    with op.batch_alter_table('tools') as batch:
        if 'package_quantity' not in columns:
            batch.add_column(sa.Column('package_quantity', sa.Integer(), nullable=False, server_default='1'))
        if 'package_price' not in columns:
            batch.add_column(sa.Column('package_price', sa.Float(), nullable=True))


def downgrade():
    with op.batch_alter_table('tools') as batch:
        batch.drop_column('package_price')
        batch.drop_column('package_quantity')
