"""Editable calculation numbers (user 2026-12-27): calculation_config (Settings), typed quantities and extra
products per event, units per guest in a menu, trays per dish, and the setting surcharge. Additive only."""
from alembic import op
import sqlalchemy as sa

revision = 'f6a7b8c9d0e1'
down_revision = 'e5f6a7b8c9d0'
branch_labels = None
depends_on = None

COLUMNS = [
    ('event_calculation_settings', 'quantity_overrides', sa.JSON),
    ('event_calculation_settings', 'extra_products', sa.JSON),
    ('event_calculation_settings', 'full_setting', sa.Boolean),
    ('menu_templates', 'setting_surcharge', sa.Boolean),
    ('menu_categories', 'units_per_guest', sa.Float),
    ('dish_menu_mappings', 'units_per_guest', sa.Float),
    ('dish_menu_mappings', 'tray_quantity', sa.Integer),
    ('dish_menu_mappings', 'tray_price', sa.Float),
    ('dish_menu_mappings', 'tray_cost', sa.Float),
    ('dish_menu_mappings', 'tray_packaging', sa.String),
]


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if 'calculation_config' not in inspector.get_table_names():
        op.create_table(
            'calculation_config',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.Column('is_deleted', sa.Boolean(), nullable=False),
            sa.Column('deleted_at', sa.DateTime(), nullable=True),
            sa.Column('payload', sa.JSON(), nullable=False))
    for table, column, kind in COLUMNS:
        if column not in {c['name'] for c in inspector.get_columns(table)}:
            op.add_column(table, sa.Column(column, kind(), nullable=True))


def downgrade():
    for table, column, _kind in reversed(COLUMNS):
        op.drop_column(table, column)
    op.drop_table('calculation_config')
