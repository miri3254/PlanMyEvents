"""Every menu belongs to one category: regular, sweet table, Shabbat, trays, or one that was added in Settings
(user 2026-12-30). The category is the calculation row the menu was linked to, so trays get a row of their own
with the numbers they had until now.

There is no split Shabbat: its row, the split morning meal of an event and the meals inside a menu are gone. A
menu that had meals keeps all its parts as ordinary categories, named after the meal. Two menus for one event
are two events.

Rolls get a multiplier like the drinks and the tablecloths. The client's workbook doubles a Shabbat (1.5 × 2 rolls),
so 3 rolls become 1.5 × 2, and the one-meal numbers that were entered for the client go back to the workbook."""
import json
from copy import deepcopy

from alembic import op
import sqlalchemy as sa

revision = 'a3b4c5d6e7f9'
down_revision = 'f2a3b4c5d6e8'
branch_labels = None
depends_on = None

NAMES = {"regular": "אירוע רגיל", "sweet": "שולחן מתוק", "shabbat": "שבת", "tray": "תפריט מגשים"}
DROPPED = (("events", "is_morning_split"), ("events", "split_extra_charge"),
           ("menu_sub_meals", "is_splittable"), ("menu_sub_meals", "split_extra_charge"))


def _tables(payload):
    drinks, cloths = payload.get("drinks") or {}, payload.get("tablecloths") or {}
    found = [payload.get("waiters"), drinks.get("multipliers"), cloths.get("portions_per_cloth"), cloths.get("multipliers"),
             (payload.get("rolls") or {}).get("per_portion"), (payload.get("crackers") or {}).get("portions_per_pack")]
    return [table for table in [*found, *(item.get("portions_per_bottle") for item in drinks.get("items") or [])] if table]


def _shabbat_as_in_the_workbook(payload, keys):
    """The rolls get their multiplier, without changing the total; only one-meal numbers become a whole Shabbat."""
    rolls = payload.get("rolls")
    if not rolls or "multipliers" in rolls:
        return
    per, rolls["multipliers"] = rolls.get("per_portion") or {}, {key: 1 for key in rolls.get("per_portion") or {}}
    others = [table for table in ((payload.get("drinks") or {}).get("multipliers"), (payload.get("tablecloths") or {}).get("multipliers")) if table]
    for key in keys:
        if per.get(key) == 3:
            per[key], rolls["multipliers"][key] = 1.5, 2
        elif per.get(key) == 1.5 and all(table.get(key) == 1 for table in others):
            for table in [*others, rolls["multipliers"]]:
                table[key] = 2


def _config(payload, tray_from):
    """(new payload, {old key of a menu: new key}, default key)."""
    old_rows = payload.get("menu_rows") or [{"key": key, "name": NAMES[key], "kind": key} for key in ("regular", "sweet", "shabbat")]
    split = [row for row in old_rows if row["key"] == "shabbat_split"]
    rows = [{"key": row["key"], "name": row["name"], "kind": "shabbat" if row["kind"] == "shabbat_split" else row["kind"]}
            for row in old_rows if row not in split]
    if not rows:
        rows = [{"key": "shabbat", "name": NAMES["shabbat"], "kind": "shabbat"}]
    keys = [row["key"] for row in rows]
    default = payload.get("default_row") or "regular"
    default = default if default in keys else "shabbat" if default == "shabbat_split" and "shabbat" in keys else keys[0]
    moved = {"shabbat_split": next((row["key"] for row in rows if row["kind"] == "shabbat"), default)}
    waiters = payload.get("waiters")
    if waiters and "menu_rows" not in payload:  # before the rows a sweet table counted waiters as "regular"
        waiters.setdefault("sweet", deepcopy(waiters.get("regular")))
    _shabbat_as_in_the_workbook(payload, [row["key"] for row in rows if row["kind"] == "shabbat"])
    if "tray" not in keys:
        source = tray_from if tray_from in keys else default
        name = NAMES["tray"]
        while any(row["name"] == name for row in rows):
            name += " (קטגוריה)"
        rows.append({"key": "tray", "name": name, "kind": "tray"})
        for table in _tables(payload):
            if source in table:
                table["tray"] = deepcopy(table[source])
    for table in _tables(payload):
        table.pop("shabbat_split", None)
    return {**payload, "menu_rows": rows, "default_row": default}, moved, default


def upgrade():
    db = op.get_bind()
    inspector = sa.inspect(db)
    tables = set(inspector.get_table_names())
    columns = {table: {column["name"] for column in inspector.get_columns(table)} for table in tables}

    if "menu_templates" in tables and "tablecloth_profile" in columns["menu_templates"]:
        menus = db.execute(sa.text("SELECT id, tablecloth_profile, is_tray_menu FROM menu_templates ORDER BY id")).fetchall()
        saved = db.execute(sa.text("SELECT id, payload FROM calculation_config ORDER BY id")).fetchall() if "calculation_config" in tables else []
        tray_from = next((profile for _, profile, tray in menus if tray), None)
        config, moved, default = _config({}, tray_from)
        for row_id, payload in saved:
            payload = json.loads(payload) if isinstance(payload, str) else (payload or {})
            config, moved, default = _config(payload, tray_from)
            db.execute(sa.text("UPDATE calculation_config SET payload = :payload WHERE id = :id"), {"payload": json.dumps(config), "id": row_id})
        keys = {row["key"] for row in config["menu_rows"]}
        tray = next((row["key"] for row in config["menu_rows"] if row["kind"] == "tray"), default)
        for menu_id, profile, is_tray in menus:
            key = tray if is_tray else moved.get(profile, profile)
            db.execute(sa.text("UPDATE menu_templates SET tablecloth_profile = :key WHERE id = :id"),
                       {"key": key if key in keys else default, "id": menu_id})
        if "table_setting_kinds" in tables and "default_profiles" in columns["table_setting_kinds"]:
            for kind_id, value in db.execute(sa.text("SELECT id, default_profiles FROM table_setting_kinds")).fetchall():
                value = json.loads(value) if isinstance(value, str) else value
                if value and "shabbat_split" in value:
                    db.execute(sa.text("UPDATE table_setting_kinds SET default_profiles = :value WHERE id = :id"),
                               {"value": json.dumps([key for key in value if key != "shabbat_split"]), "id": kind_id})

    if "menu_sub_meals" in tables and "menu_categories" in tables:
        for meal_id, menu_id, name, order in db.execute(sa.text(
                "SELECT id, template_id, name, display_order FROM menu_sub_meals WHERE is_deleted = 0 ORDER BY display_order, id")).fetchall():
            db.execute(sa.text("UPDATE menu_categories SET template_id = :menu, sub_meal_id = NULL, name_hebrew = :name || ' – ' || name_hebrew, "
                               "display_order = display_order + :order WHERE sub_meal_id = :meal"),
                       {"menu": menu_id, "name": name, "order": ((order or 0) + 1) * 100, "meal": meal_id})
        for table in sorted(tables):
            if table != "menu_categories" and "sub_meal_id" in columns[table]:
                db.execute(sa.text(f"UPDATE {table} SET sub_meal_id = NULL"))
        db.execute(sa.text("DELETE FROM menu_sub_meals"))

    for table, column in DROPPED:
        if table in tables and column in columns[table]:
            op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")


def downgrade():
    op.add_column("events", sa.Column("is_morning_split", sa.Boolean(), nullable=False, server_default="0"))
    op.add_column("events", sa.Column("split_extra_charge", sa.Float(), nullable=True))
    op.add_column("menu_sub_meals", sa.Column("is_splittable", sa.Boolean(), nullable=False, server_default="0"))
    op.add_column("menu_sub_meals", sa.Column("split_extra_charge", sa.Float(), nullable=True))
