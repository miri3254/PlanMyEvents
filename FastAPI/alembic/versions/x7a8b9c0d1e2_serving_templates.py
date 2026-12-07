"""Serving templates (tool combinations in Settings), dish type and per-type default (2026-12-07).
Additive and idempotent: create_all at startup may already have made the new tables."""
from alembic import op
import sqlalchemy as sa

revision = 'x7a8b9c0d1e2'
down_revision = 'w6f7a8b9c0d1'
branch_labels = None
depends_on = None


def _base():
    return [sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('deleted_at', sa.DateTime(), nullable=True)]


def upgrade():
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if 'serving_templates' not in tables:
        op.create_table('serving_templates', *_base(),
                        sa.Column('name', sa.String(255), nullable=False),
                        sa.Column('serving_mode', sa.String(20), nullable=False, server_default='central'),
                        sa.Column('notes', sa.Text(), nullable=True))
    if 'serving_template_items' not in tables:
        op.create_table('serving_template_items', *_base(),
                        sa.Column('template_id', sa.Integer(), sa.ForeignKey('serving_templates.id', ondelete='CASCADE'), nullable=False),
                        sa.Column('tool_id', sa.Integer(), sa.ForeignKey('tools.id', ondelete='SET NULL'), nullable=True),
                        sa.Column('dishware_type', sa.String(20), nullable=False, server_default='disposable'),
                        sa.Column('quantity', sa.Float(), nullable=False, server_default='1'),
                        sa.Column('quantity_basis', sa.String(30), nullable=False, server_default='auto'))
    if 'dish_type_serving_templates' not in tables:
        op.create_table('dish_type_serving_templates', *_base(),
                        sa.Column('dish_type', sa.String(30), nullable=False, unique=True),
                        sa.Column('template_id', sa.Integer(), sa.ForeignKey('serving_templates.id', ondelete='CASCADE'), nullable=False))
    if 'dish_type' not in {c['name'] for c in inspector.get_columns('dishes')}:
        op.add_column('dishes', sa.Column('dish_type', sa.String(30), nullable=True))
    if 'template_id' not in {c['name'] for c in inspector.get_columns('dish_serving_sets')}:
        with op.batch_alter_table('dish_serving_sets') as batch:
            batch.add_column(sa.Column('template_id', sa.Integer(), nullable=True))


def downgrade():
    with op.batch_alter_table('dish_serving_sets') as batch:
        batch.drop_column('template_id')
    with op.batch_alter_table('dishes') as batch:
        batch.drop_column('dish_type')
    op.drop_table('dish_type_serving_templates')
    op.drop_table('serving_template_items')
    op.drop_table('serving_templates')
