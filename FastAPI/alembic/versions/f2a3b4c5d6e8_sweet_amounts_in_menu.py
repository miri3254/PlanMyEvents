"""The amounts of a sweet table live in its menu only (user 2026-12-30), no longer in Settings.
Every dish of a sweet table menu gets the amount its Settings row gave it. Dishes of one row shared that amount, so
they now share it inside the menu (dish_menu_mappings.shares_with_id). No quantity changes. Amounts that were
typed in the menu stay. Approved events keep the quantities of their approval."""
import json

from alembic import op
import sqlalchemy as sa

revision = 'f2a3b4c5d6e8'
down_revision = 'e1f2a3b4c5d7'
branch_labels = None
depends_on = None

KINDS = ("regular", "sweet", "shabbat", "shabbat_split")


def upgrade():
    db = op.get_bind()
    inspector = sa.inspect(db)
    tables = set(inspector.get_table_names())
    if "dish_menu_mappings" not in tables:
        return
    if "shares_with_id" not in {column["name"] for column in inspector.get_columns("dish_menu_mappings")}:
        op.add_column("dish_menu_mappings", sa.Column("shares_with_id", sa.Integer(), nullable=True))
    if not {"calculation_config", "menu_templates", "menu_categories", "menu_sub_meals"} <= tables:
        return
    saved = db.execute(sa.text("SELECT payload FROM calculation_config ORDER BY id LIMIT 1")).fetchone()
    payload = saved[0] if saved else None
    payload = json.loads(payload) if isinstance(payload, str) else (payload or {})
    rows = payload.get("sweet_dishes") or []
    kinds = {row["key"]: row["kind"] for row in payload.get("menu_rows") or []} or {kind: kind for kind in KINDS}
    default = kinds.get(payload.get("default_row") or "regular")
    menus = db.execute(sa.text("SELECT id, tablecloth_profile FROM menu_templates WHERE is_deleted = 0 "
                               "AND COALESCE(is_tray_menu, 0) = 0 ORDER BY id")).fetchall()
    for menu_id, key in menus:
        if kinds.get(key, default) != "sweet":
            continue
        dishes = db.execute(sa.text(
            "SELECT m.id, m.dish_id FROM dish_menu_mappings m JOIN menu_categories c ON c.id = m.category_id "
            "LEFT JOIN menu_sub_meals s ON s.id = c.sub_meal_id "
            "WHERE COALESCE(s.template_id, c.template_id) = :menu AND m.is_deleted = 0 AND c.is_deleted = 0 "
            "AND m.units_per_guest IS NULL AND c.units_per_guest IS NULL "
            "ORDER BY c.display_order, c.id, m.display_order, m.id"), {"menu": menu_id}).fetchall()
        first: dict[int, int] = {}  # row of Settings → the first dish of this menu that belongs to it
        for mapping_id, dish_id in dishes:
            index = next((i for i, row in enumerate(rows) if dish_id in (row.get("dish_ids") or [])), None)
            if index is None:
                continue
            portions = float(rows[index].get("portions_per_unit") or 0)
            db.execute(sa.text("UPDATE dish_menu_mappings SET units_per_guest = :units, shares_with_id = :first WHERE id = :id"),
                       {"units": 1 / portions if portions > 0 else 0, "first": first.get(index), "id": mapping_id})
            first.setdefault(index, mapping_id)


def downgrade():
    with op.batch_alter_table("dish_menu_mappings") as batch:
        batch.drop_column("shares_with_id")
