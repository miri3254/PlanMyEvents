"""Per-guest tool sets with defaults and kinds; no "mixed" dishware; desserts stay in databases that use them.
User 2026-12-27.

- table_setting_kinds: the rows each menu kept in menu_templates.table_setting_items become named sets. The
  most common one is the default; a menu with other rows gets its own kind, so no draft event changes its
  tools. The old column stays in the file, unused.
- events.dishware_type "משולב" was always calculated as disposable; now it also says so.
- the four built-in desserts are no longer offered to an empty system. A file that already holds data and
  relied on them without saving gets them saved.
"""
from collections import Counter
from datetime import datetime, timezone
import json

from alembic import op
import sqlalchemy as sa

revision = 'd4e5f6a7b8c9'
down_revision = 'c3d4e5f6a7b8'
branch_labels = None
depends_on = None

DEFAULT_NAMES = {'disposable': 'ברירת מחדל חד פעמי', 'real': 'ברירת מחדל כלים אמיתיים', 'tray': 'ברירת מחדל למגשים'}
OLD_DESSERTS = {
    'per_guest': 1.5, 'pricing_mode': 'included', 'price': 0.0,
    'items': [{'id': i, 'name': name, 'product_id': None, 'units_per_guest': None, 'client_price': 0.0, 'is_default': True}
              for i, name in enumerate(['מוס', 'פחזנייה', 'טארטלטים', 'מקרונים'], start=1)],
}


def _rows(items, group):
    result = []
    for item in items or []:
        quantity = float(item.get('quantity') or 0)
        if quantity > 0:
            result.append({'name': (item.get('name') or '').strip(), 'tool_id': item.get(f'{group}_tool_id') or None,
                           'quantity': quantity, 'quantity_basis': item.get('quantity_basis') or 'place_setting'})
    return result


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if 'table_setting_kinds' not in tables:
        op.create_table(
            'table_setting_kinds',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.Column('is_deleted', sa.Boolean(), nullable=False),
            sa.Column('deleted_at', sa.DateTime(), nullable=True),
            sa.Column('name', sa.String(255), nullable=False),
            sa.Column('group', sa.String(20), nullable=False, index=True),
            sa.Column('is_default', sa.Boolean(), nullable=False),
            sa.Column('items', sa.JSON(), nullable=False))
    columns = {c['name'] for c in inspector.get_columns('menu_templates')}
    for field in ('disposable_setting_id', 'real_setting_id', 'tray_setting_id'):
        if field not in columns:
            op.add_column('menu_templates', sa.Column(field, sa.Integer(), nullable=True))

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    kinds = sa.table('table_setting_kinds', sa.column('id', sa.Integer), sa.column('created_at', sa.DateTime),
                     sa.column('updated_at', sa.DateTime), sa.column('is_deleted', sa.Boolean), sa.column('name', sa.String),
                     sa.column('group', sa.String), sa.column('is_default', sa.Boolean), sa.column('items', sa.JSON))

    def add(name, group, is_default, items):
        return bind.execute(kinds.insert().values(created_at=now, updated_at=now, is_deleted=False, name=name, group=group,
                                                  is_default=is_default, items=items)).lastrowid

    menus = []
    if 'table_setting_items' in columns:
        for row in bind.execute(sa.text('SELECT id, name, table_setting_items FROM menu_templates '
                                        'WHERE is_deleted = 0 AND is_tray_menu = 0 ORDER BY id')):
            items = json.loads(row.table_setting_items) if isinstance(row.table_setting_items, str) else row.table_setting_items
            if items is not None:  # null = the menu was never edited: the default set
                menus.append((row.id, row.name, items))
    if not bind.execute(sa.text('SELECT 1 FROM table_setting_kinds')).first():
        for group in ('disposable', 'real'):
            sets = {menu_id: _rows(items, group) for menu_id, _, items in menus}
            keys = {menu_id: json.dumps(rows, ensure_ascii=False, sort_keys=True) for menu_id, rows in sets.items()}
            common = Counter(keys[menu_id] for menu_id in sets if sets[menu_id]).most_common(1)
            default_key = common[0][0] if common else None
            add(DEFAULT_NAMES[group], group, True, json.loads(default_key) if default_key else [])
            made = {}
            for menu_id, menu_name, _ in menus:
                key = keys[menu_id]
                if key == default_key:
                    continue
                if key not in made:
                    made[key] = add(f'כמו בתפריט {menu_name}'[:255], group, False, sets[menu_id])
                bind.execute(sa.text(f'UPDATE menu_templates SET {group}_setting_id = :kind WHERE id = :menu'),
                             {'kind': made[key], 'menu': menu_id})
        add(DEFAULT_NAMES['tray'], 'tray', True, [])

    if 'events' in tables:
        bind.execute(sa.text("UPDATE events SET dishware_type = CASE WHEN is_real_dishes = 1 THEN 'כלים אמיתיים' "
                             "ELSE 'חד פעמי' END WHERE dishware_type IN ('משולב', 'mixed')"))

    has_data = any(bind.execute(sa.text(f'SELECT 1 FROM {table} LIMIT 1')).first()
                   for table in ('events', 'dishes', 'products') if table in tables)
    if has_data and not bind.execute(sa.text('SELECT 1 FROM dessert_config')).first():
        config = sa.table('dessert_config', sa.column('created_at', sa.DateTime), sa.column('updated_at', sa.DateTime),
                          sa.column('is_deleted', sa.Boolean), sa.column('payload', sa.JSON))
        bind.execute(config.insert().values(created_at=now, updated_at=now, is_deleted=False, payload=OLD_DESSERTS))


def downgrade():
    for field in ('tray_setting_id', 'real_setting_id', 'disposable_setting_id'):
        op.drop_column('menu_templates', field)
    op.drop_table('table_setting_kinds')
