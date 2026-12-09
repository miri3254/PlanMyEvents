"""Dish-type default serving template per serving mode (user 2026-12-09).
New table dish_type_serving_defaults (dish_type, serving_mode) replaces dish_type_serving_templates
(one row per dish type); existing rows move over with their template's serving mode."""
from alembic import op
import sqlalchemy as sa

revision = 'z9c0d1e2f3a4'
down_revision = 'y8b9c0d1e2f3'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if 'dish_type_serving_defaults' not in tables:
        op.create_table(
            'dish_type_serving_defaults',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('deleted_at', sa.DateTime(), nullable=True),
            sa.Column('dish_type', sa.String(30), nullable=False),
            sa.Column('serving_mode', sa.String(20), nullable=False, server_default='central'),
            sa.Column('template_id', sa.Integer(), sa.ForeignKey('serving_templates.id', ondelete='CASCADE'), nullable=False),
            sa.UniqueConstraint('dish_type', 'serving_mode', name='uq_dish_type_serving_default'),
        )
    if 'dish_type_serving_templates' in tables:
        bind.execute(sa.text(
            "INSERT INTO dish_type_serving_defaults (created_at, updated_at, is_deleted, dish_type, serving_mode, template_id) "
            "SELECT o.created_at, o.updated_at, o.is_deleted, o.dish_type, COALESCE(t.serving_mode, 'central'), o.template_id "
            "FROM dish_type_serving_templates o JOIN serving_templates t ON t.id = o.template_id "
            "WHERE NOT EXISTS (SELECT 1 FROM dish_type_serving_defaults n WHERE n.dish_type = o.dish_type "
            "AND n.serving_mode = COALESCE(t.serving_mode, 'central'))"))
        op.drop_table('dish_type_serving_templates')


def downgrade():
    op.create_table(
        'dish_type_serving_templates',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.Column('dish_type', sa.String(30), nullable=False, unique=True),
        sa.Column('template_id', sa.Integer(), sa.ForeignKey('serving_templates.id', ondelete='CASCADE'), nullable=False),
    )
    op.drop_table('dish_type_serving_defaults')
