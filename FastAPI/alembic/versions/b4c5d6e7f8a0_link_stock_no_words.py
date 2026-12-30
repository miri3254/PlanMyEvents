"""Everything of Settings that leaves the kitchen is linked to the stock, by choice and not by words
(user 2026-12-30). Runs only on a system that already has products, tools or dishes; an empty one stays empty.

- The spoon for the cholent, the ladle for the soup and the tray for the schnitzel go out with dishes that are
  chosen from a list (dish_ids). The list starts with the dishes their words found until today.
- The fixed items and the garnishes that had no product or tool get one: the product the dishes already use, one of
  the known names, or a new one with quantity 0. New ones are added only where the list is really in use, which
  means that at least half of it is in the stock already.
- The drinks, the rolls and the matzot keep the product that was found by its name until today, now as a choice.
- The spare of a regular and a Shabbat menu is one closed pack of each kind (approved spec, row 27)."""
import json
from datetime import datetime

from alembic import op
import sqlalchemy as sa

revision = 'b4c5d6e7f8a0'
down_revision = 'a3b4c5d6e7f9'
branch_labels = None
depends_on = None

WORDS = {"cholent_spoon": "צולנט, חמין", "soup_ladle": "מרק", "steel_tray": "שניצל, דג, סלמון, סלומון, אמנון, מושט"}
PLATE = (["צלחת שקופה פשוטה — חד פעמי", "צלחת פשוטה — חד פעמי", "צלחת פשוטה"], "צלחת פשוטה — חד פעמי", "PLATES", "DISPOSABLE")
FORK = (["מזלג פשוט — חד פעמי", "מזלג פשוט"], "מזלג פשוט — חד פעמי", "CUTLERY", "DISPOSABLE")
KNIFE = (["סכין פשוט — חד פעמי", "סכין פשוט"], "סכין פשוט — חד פעמי", "CUTLERY", "DISPOSABLE")
SPOON = (["כף פשוטה — חד פעמי", "כף פשוטה"], "כף פשוטה — חד פעמי", "CUTLERY", "DISPOSABLE")
CUP = (["כוס פשוטה — חד פעמי", "כוס פשוטה"], "כוס פשוטה — חד פעמי", "CUPS", "DISPOSABLE")
NAPKIN = (["מפית פשוטה — חד פעמי", "מפית פשוטה"], "מפית פשוטה — חד פעמי", "PLATES", "DISPOSABLE")
_waiter = lambda name: ([name], name, "SERVING", "REAL")  # noqa: E731
TOOLS = {
    "spare_1": PLATE, "spare_2": NAPKIN, "spare_3": FORK, "spare_4": KNIFE, "spare_5": CUP,
    "sweet_guest_1": PLATE, "sweet_guest_2": FORK, "sweet_guest_3": CUP,
    "sweet_spare_1": NAPKIN, "sweet_spare_2": FORK, "sweet_spare_3": KNIFE, "sweet_spare_4": SPOON,
    **{key: _waiter(name) for key, name in {
        "waiter_event_1": "פלטה", "waiter_event_2": "כף שטוחה למלצר מטבח", "waiter_event_3": "כף גדולה למלצר מטבח",
        "waiter_event_4": "סכין למלצר", "waiter_event_5": "מחתה עמוקה לאורז וכדומה", "waiter_event_6": "מצקת לרוטב",
        "cholent_spoon": "כף לצ'ולנט", "soup_ladle": "מצקת למרק", "black_tray": "מגש שחור למנה ראשונה ואיסוף", "tongs": "מלקחיים",
        "steel_tray": "מגש נירוסטה לחלוקת שניצל או דג"}.items()},
}
CLEANING, NUTS, SAUCES, GREENS = "ניקיון ועזרים", "אגוזים זרעים ופירות יבשים", "רטבים ממרחים", "ירקות עלים ועשבי תיבול"
_product = lambda names, unit, category: (names, names[0], unit, category)  # noqa: E731
EXTRAS = {
    "gloves": _product(["כפפות"], "BUNDLE", CLEANING), "garbage_bags": _product(["אשפתונים"], "BUNDLE", CLEANING),
    "salt_shakers": _product(["מלחיות"], "UNIT", CLEANING), "salt": _product(["מלח לשולחן"], "BUNDLE", CLEANING),
    "booklets": _product(["ברכונים"], "UNIT", CLEANING),
}
GARNISHES = {
    "pecan": _product(["פקאן"], "KG", NUTS), "gala": _product(["געלה"], "KG", NUTS),
    "cranberry_almond": _product(["חמוציות ושקדים"], "KG", NUTS), "blanched_almond": _product(["שקדים מולבנים"], "KG", NUTS),
    "almond_sesame": _product(["שקדים ושומשום"], "KG", NUTS), "munchies": _product(["מנצס"], "KG", NUTS),
    "pine_nuts": _product(["צנוברים"], "KG", NUTS), "rice_topping": _product(["תערובת שקדים חמוציות וסילאן"], "KG", NUTS),
    "snacks": _product(["נשנושים", "נשנושים לסלט"], "BUNDLE", NUTS),
    "citrus_sauce": _product(["רוטב חסה הדרים", "רוטב הדרים לחסה"], "LITER", SAUCES),
    "soy_sauce": _product(["רוטב כרוב סויה"], "LITER", SAUCES), "mayo_sauce": _product(["רוטב חסה מיונז"], "LITER", SAUCES),
    "fresh_iceberg": _product(["חסה אייסברג", "אייסברג"], "BUNDLE", GREENS), "fresh_lettuce": _product(["חסה רגילה", "חסה"], "BUNDLE", GREENS),
    "fresh_purple_cabbage": _product(["כרוב סגול"], "KG", "ירקות"), "fresh_white_cabbage": _product(["כרוב לבן"], "KG", "ירקות"),
    "fresh_cherry": _product(["עגבניות שרי"], "KG", "ירקות"), "fresh_green_onion": _product(["בצל ירוק"], "BUNDLE", GREENS),
    "fresh_parsley": _product(["פטרוזיליה"], "BUNDLE", GREENS),
    "fresh_mushrooms": _product(["פטריות", "פטריות שמפיניון טריות"], "BUNDLE", "ירקות"), "fresh_sprouts": _product(["נבטים עבים"], "KG", "ירקות"),
    "salad_liters": _product(["סלט לשליחה"], "LITER", "מנות מוכנות"), "salad_women_liters": _product(["סלט לשליחה"], "LITER", "מנות מוכנות"),
}


class _Stock:
    def __init__(self, db):
        self.db, self.now = db, datetime.utcnow().isoformat(sep=" ")
        self.found = {table: {name.strip(): row_id for row_id, name in db.execute(sa.text(
            f"SELECT id, name FROM {table} WHERE is_deleted = 0 ORDER BY id DESC"))} for table in ("products", "tools")}
        self.ids = {table: set(rows.values()) for table, rows in self.found.items()}

    def new_tool(self, name, category, sub_category):
        return self._get("tools", [name]) or self._add("tools", name, {
            "category": category, "sub_category": sub_category, "price_per_unit": 0, "package_quantity": 1})

    def new_product(self, name, unit, category):
        return self._get("products", [name]) or self._add("products", name, {"unit": unit, "category": category, "kosher_type": "PARVE"})

    def link(self, items, tools, products):
        """The known names first; what is still missing is added only to a list that is in use."""
        missing = []
        for item in items:
            if (item.get("product_id") in self.ids["products"] or item.get("tool_id") in self.ids["tools"]
                    or self._get("products", [item["name"].strip()]) or tools and self._get("tools", [item["name"].strip()])):
                continue  # linked, or linked by itself because the names are the same
            for table, known in (("tools", tools), ("products", products)):
                if item["key"] in known:
                    found = self._get(table, known[item["key"]][0])
                    if found:
                        item[table[:-1] + "_id"] = found
                    else:
                        missing.append((item, table, known[item["key"]][1:]))
        if len(missing) * 2 <= len(items):
            for item, table, new in missing:
                item[table[:-1] + "_id"] = self.new_tool(*new) if table == "tools" else self.new_product(*new)

    def _get(self, table, names):
        return next((self.found[table][name] for name in names if name in self.found[table]), None)

    def _add(self, table, name, values):
        values = {"name": name, "quantity_in_stock": 0, "min_stock_level": 0, "is_deleted": False,
                  "created_at": self.now, "updated_at": self.now, **values}
        self.db.execute(sa.text(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join(':' + key for key in values)})"), values)
        row_id = self.db.execute(sa.text("SELECT last_insert_rowid()")).scalar()
        self.found[table][name] = row_id
        self.ids[table].add(row_id)
        return row_id


def _used_by_dishes(db) -> dict[str, set[int]]:
    used: dict[str, set[int]] = {}
    for params, product_id in db.execute(sa.text(
            "SELECT r.params, r.product_id FROM dish_calculation_rules r JOIN dishes d ON d.id = r.dish_id "
            "WHERE r.rule_type = 'workbook' AND r.is_active = 1 AND r.is_deleted = 0 AND d.is_deleted = 0 AND r.product_id IS NOT NULL")):
        params = json.loads(params) if isinstance(params, str) else (params or {})
        used.setdefault(params.get("formula_key"), set()).add(product_id)
    return used


def link(db, payload: dict, matches) -> dict:
    stock = _Stock(db)
    dishes = db.execute(sa.text("SELECT id, name FROM dishes WHERE is_deleted = 0 ORDER BY id")).fetchall()
    custom = [row for row in payload["menu_rows"] if row["key"] not in ("regular", "sweet", "shabbat", "tray")]

    for item in payload["fixed_items"]:
        # The categories are chosen by themselves, no longer by their kind.
        if item.get("menus"):
            item["menus"] += [row["key"] for row in custom if row["kind"] in item["menus"] and row["key"] not in item["menus"]]
        words = item.pop("keywords", None) or WORDS.get(item["key"] if "with_dishes" in item else "", "")
        if words:
            item["dish_ids"] = sorted({*(item.get("dish_ids") or []), *(dish_id for dish_id, name in dishes if matches(words, name))})
        item["with_dishes"] = bool(words or item.get("dish_ids"))
        if item.get("unit") == "מכל סוג":
            item["unit"] = "חבילה"
        if item["key"] in EXTRAS and item.get("unit") == "גליל":
            item["unit"] = "חבילה"
    stock.link(payload["fixed_items"], TOOLS, EXTRAS)

    used = _used_by_dishes(db)
    for item in payload["garnishes"]:
        if item.get("product_id") in stock.ids["products"]:
            continue
        chosen = used.get(item["key"], set()) & stock.ids["products"]
        if len(chosen) == 1:
            item["product_id"] = next(iter(chosen))
    stock.link(payload["garnishes"], {}, GARNISHES)

    unit = dict(db.execute(sa.text("SELECT id, unit FROM products WHERE is_deleted = 0")).fetchall())
    typed = dict(db.execute(sa.text("SELECT drink_type, id FROM products WHERE is_deleted = 0 AND drink_type IS NOT NULL")).fetchall())
    plain = {name: row_id for name, row_id in stock.found["products"].items()}
    for item in payload["drinks"]["items"]:
        found = item.get("product_id") or typed.get(item["key"]) or plain.get(item["name"])
        item["product_id"] = found if unit.get(found) == "UNIT" else item.get("product_id")
    for section, name, wanted in (("rolls", "לחמניות", "UNIT"), ("crackers", "מציות", "BUNDLE")):
        found = payload[section].get("product_id") or plain.get(name)
        payload[section]["product_id"] = found if unit.get(found) == wanted else payload[section].get("product_id")
    return payload


def upgrade():
    from app.services.calculation_config import matches, merged
    db = op.get_bind()
    tables = set(sa.inspect(db).get_table_names())
    if not {"calculation_config", "products", "tools", "dishes", "dish_calculation_rules"} <= tables:
        return
    if not any(db.execute(sa.text(f"SELECT 1 FROM {table} WHERE is_deleted = 0 LIMIT 1")).first() for table in ("products", "tools", "dishes")):
        return
    row = db.execute(sa.text("SELECT id, payload FROM calculation_config ORDER BY id LIMIT 1")).first()
    saved = (json.loads(row.payload) if isinstance(row.payload, str) else row.payload) if row else None
    payload = json.dumps(link(db, merged(saved), matches))
    if row:
        db.execute(sa.text("UPDATE calculation_config SET payload = :payload WHERE id = :id"), {"payload": payload, "id": row.id})
    else:
        now = datetime.utcnow().isoformat(sep=" ")
        db.execute(sa.text("INSERT INTO calculation_config (payload, created_at, updated_at, is_deleted) VALUES (:payload, :now, :now, 0)"),
                   {"payload": payload, "now": now})


def downgrade():
    pass  # the links are data; the older version reads them too
