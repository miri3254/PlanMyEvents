"""Every number of the event calculations (user 2026-12-27): edited in Settings, never written in the code.

DEFAULTS are the client's workbook of 2026-11-08 and mails. The Settings screen saves one row
(models/calculation_config.py) that replaces them; an approved event keeps the numbers of its approval
(calculation snapshot "config"). The rule modules are pure and get the config as an argument.
"""
from __future__ import annotations

import math
from copy import deepcopy
from fractions import Fraction

from sqlalchemy.orm import Session

from app.models.calculation import DishCalculationRule
from app.models.calculation_config import CalculationConfig
from app.models.dish import Dish
from app.models.menu import MenuTemplate
from app.services.settings_links import LinkResolver

# The kinds of menu. Every calculation row of Settings ("menu_rows") has one of them, and a menu is linked to a
# row by its key (MenuTemplate.tablecloth_profile, "" = not linked, so the default row counts). The four rows of
# the client's workbook carry the key of their kind. Tray menus are recognised separately.
PROFILES = ("regular", "sweet", "shabbat", "shabbat_split")
PROFILE_LABELS = {"regular": "אירוע רגיל", "sweet": "שולחן מתוק", "shabbat": "שבת", "shabbat_split": "שבת מפוצלת"}
FIXED_GROUPS = {"extras": "תוספות וציוד נלווה", "spare": "ספייר", "waiter_event": "כלי מלצר לאירוע",
                "waiter_each": "כלי מלצר לכל מלצר"}
FIXED_BASIS_LABELS = {"event": "לאירוע", "table": "לשולחן", "waiter": "למלצר", "guest": "לסועד",
                      "beyond_setting": "לסועד מעבר למקומות הערוכים"}


def _profiles(regular, sweet, shabbat, split) -> dict:
    return dict(zip(PROFILES, (regular, sweet, shabbat, split)))


def _garnish(key, name, factor, divisor, unit, group, audience=1.0) -> dict:
    return {"key": key, "name": name, "factor": factor, "divisor": divisor, "unit": unit, "group": group,
            "audience_fraction": audience}


def _fixed(key, group, name, quantity=1, unit="יחידות", basis="event", per=1, menus=(), keywords="", kosher=(), notes="") -> dict:
    return {"key": key, "group": group, "name": name, "quantity": quantity, "unit": unit, "basis": basis, "per": per,
            "menus": list(menus), "menu_ids": [], "dish_ids": [], "keywords": keywords, "kosher": list(kosher),
            "product_id": None, "tool_id": None, "notes": notes}


_SET_MENUS = ("regular", "shabbat")
_BOTTLE = lambda sweet: _profiles(9, sweet, 8, 8)  # noqa: E731

SWEET_LIST_PORTIONS = 3

# The tables of numbers with one entry per calculation row: (section, field or None).
ROW_TABLES = (("waiters", None), ("drinks", "multipliers"), ("tablecloths", "portions_per_cloth"),
              ("tablecloths", "multipliers"), ("rolls", "per_portion"), ("crackers", "portions_per_pack"))


def _menu_row(key, split_to="") -> dict:
    return {"key": key, "name": PROFILE_LABELS[key], "kind": key, "split_to": split_to}

# A NEW dish whose name fits joins the row by itself, once, and is then an ordinary link that can be removed.
# Also reads events approved before 2026-12-28, whose rows hold words instead of dishes.
SWEET_NAME_HINTS = {
    "pie": "פשטיד",
    "blintz": "בלינצ",
    "tortilla": "טורטי",
    "cigars": "סיגר",
    "filo": "פילו",
    "noodles": "נודל",
    "noodle_kugel": "קוגל איטר, קוגל אטר",
    "potato_kugel": "קוגל תפו",
    "cholent": "צולנט, צונט, חמין, תפו פיקנט",
    "rice": "אורז",
}

DEFAULTS: dict = {
    # split_to: the row of an event whose morning meal is split; "" = the same row.
    "menu_rows": [_menu_row("regular"), _menu_row("sweet"), _menu_row("shabbat", "shabbat_split"), _menu_row("shabbat_split")],
    "default_row": "regular",
    "tables": {"guests_per_table": 8, "sweet_share": 0.5},
    "waiters": {**{kind: {"guests": 50, "disposable": 2, "real": 3} for kind in ("regular", "sweet")},
                **{kind: {"guests": 70, "disposable": 3, "real": 4} for kind in ("shabbat", "shabbat_split")}},
    "drinks": {
        "items": [
            {"key": "pepsi", "name": "פפסי", "round": "up", "portions_per_bottle": _BOTTLE(15), "product_id": None},
            {"key": "pepsi_max", "name": "פפסי מקס", "round": "up", "portions_per_bottle": _BOTTLE(15), "product_id": None},
            {"key": "orange_flavored", "name": "מיץ", "round": "up", "portions_per_bottle": _BOTTLE(15), "product_id": None},
            {"key": "water", "name": "מים", "round": "down", "portions_per_bottle": _profiles(15, 15, 10, 10), "product_id": None},
            {"key": "soda", "name": "סודה", "round": "down", "portions_per_bottle": _profiles(15, 15, 10, 10), "product_id": None},
        ],
        "multipliers": _profiles(1, 1, 2, 2.7),
    },
    "tablecloths": {"portions_per_cloth": _profiles(8, 16, 8, 8), "multipliers": _profiles(1, 1, 2, 3), "spare_per": 6},
    "rolls": {"per_portion": _profiles(1.5, 0.375, 3, 4.2), "product_id": None},
    "crackers": {"portions_per_pack": _profiles(0, 16, 0, 0), "product_id": None},  # 0 = not in this kind of event
    # portions_per_unit: one unit for every X portions; 0 = never calculated, only typed in the event.
    # dish_ids: the dishes of the row, chosen in Settings (user 2026-12-28: a link, not words in the name).
    "sweet_dishes": [
        {"key": "pie", "name": "פשטידות", "dish_ids": [], "portions_per_unit": 0},
        {"key": "blintz", "name": "בלינצ'ס", "dish_ids": [], "portions_per_unit": 1.5},
        {"key": "tortilla", "name": "טורטיה", "dish_ids": [], "portions_per_unit": 3},
        {"key": "cigars", "name": "סיגרים", "dish_ids": [], "portions_per_unit": 2},
        {"key": "filo", "name": "פילו", "dish_ids": [], "portions_per_unit": 3},
        {"key": "noodles", "name": "נודלס", "dish_ids": [], "portions_per_unit": 3},
        {"key": "noodle_kugel", "name": "קוגל איטריות", "dish_ids": [], "portions_per_unit": 3},
        {"key": "potato_kugel", "name": 'קוגל תפו"א', "dish_ids": [], "portions_per_unit": 3},
        {"key": "cholent", "name": "צ'ולנט / תפו\"א פיקנטי", "dish_ids": [], "portions_per_unit": 3},
        {"key": "rice", "name": "אורז", "dish_ids": [], "portions_per_unit": 3},
    ],
    # How many portions one guest eats. The amounts of "sweet_dishes" are built for SWEET_LIST_PORTIONS (the
    # workbook: 1 first + 2 last), so another number scales them all. Trays: 3 by the user (not in the workbook), 0 = off.
    "portions": {"sweet": 3, "tray": 3},
    "garnishes": [
        *[_garnish(key, name, factor, 8, unit, "תוספות ורטבים") for key, name, factor, unit in [
            ("pecan", "פקאן", 60, "גרם"), ("gala", "געלה", 55, "גרם"), ("cranberry_almond", "חמוציות ושקדים", 35, "גרם"),
            ("blanched_almond", "שקדים מולבנים", 25, "גרם"), ("almond_sesame", "שקדים ושומשום", 25, "גרם"),
            ("munchies", "מנצס", 12, "גרם"), ("pine_nuts", "צנוברים", 6, "גרם"),
            ("rice_topping", "תערובת שקדים חמוציות וסילאן", 50, "גרם"), ("snacks", "נשנושים", 0.05, "חבילה"),
            ("citrus_sauce", "רוטב חסה הדרים", 70, "מ״ל"), ("soy_sauce", "רוטב כרוב סויה", 50, "מ״ל"),
            ("mayo_sauce", "רוטב חסה מיונז", 70, "מ״ל")]],
        *[_garnish("fresh_" + key, name, 1, divisor, unit, "סלטים חיים") for key, name, divisor, unit in [
            ("iceberg", "אייסברג", 30, "חבילה"), ("lettuce", "חסה רגילה", 10, "חבילה"), ("purple_cabbage", "כרוב סגול", 75, 'ק"ג'),
            ("white_cabbage", "כרוב לבן", 37, 'ק"ג'), ("cherry", "עגבניות שרי", 60, 'ק"ג'), ("green_onion", "בצל ירוק", 30, "חבילה"),
            ("parsley", "פטרוזיליה", 60, "חבילה"), ("mushrooms", "פטריות", 40, "חבילה"), ("sprouts", "נבטים עבים", 30, 'ק"ג')]],
        _garnish("salad_liters", "סלט לשליחה, ליטר לכל 3 שולחנות", 1, 24, "ליטר", "סלטים לשליחה"),
        _garnish("salad_women_liters", "סלט לנשים, חצי מהכמות", 1, 24, "ליטר", "סלטים לשליחה", 0.5),
    ],
    "meat": [{"key": key, "name": name, "portions_per_unit": portions, "unit": unit} for key, name, portions, unit in [
        ("cholent_beef", "בשר לצ'ולנט", 20, 'ק"ג'), ("main_beef", "בשר למנה עיקרית", 6, 'ק"ג'), ("roulade", "רולדה", 8, 'ק"ג'),
        ("chicken_breast", "חזה עוף", 6, "חצאי חזות")]],
    # What happens to a part of a unit. "none" = a part stays a part (only the garnishes, as in the workbook).
    # The rounding of each drink is in its own row; tables and set places are always whole.
    "rounding": {"rolls": "up", "tablecloths": "up", "crackers": "up", "dishes": "up", "garnishes": "none", "waiters": "up",
                 "meat": "up"},
    "fees": {"percent": 2.2, "vat_percent": 18, "max_installments": 3},
    # Charged on top of the menu price: price for every `per` guests (whole groups), when the menu charges it.
    # The tray set is the client's price list: 35 ₪ for 10-12 people. The other prices were never given.
    "setting_prices": {"tray": {"price": 35, "per": 12}, "regular": {"price": 0, "per": 1}, "sweet_full_table": 0},
    "shopping": {"reserve_percent": 0},
    "events": {"guest_change_days": 7},
    "general": {"upcoming_days": 30, "trend_months": 6, "backups_kept": 14},
    # Texts of the waiter sheet that belong to no dish; the vessels and the assembly text are on the dish itself.
    "serving_texts": {"rolls_vessel": "קערה", "crackers_vessel": "קסרול שקוף", "central_rule": "כלים מרכזיים: כלי אחד לכל שולחן ערוך"},
    # The numbers of gloves, garbage bags, salt and booklets are placeholders the user asked for (2026-12-27).
    "fixed_items": [
        _fixed("gloves", "extras", "כפפות", 1, "חבילה"),
        _fixed("garbage_bags", "extras", "אשפתונים", 1, "גליל"),
        _fixed("salt_shakers", "extras", "מלחיות", 1, "יחידות", "table"),
        _fixed("salt", "extras", "מלח", 1, "חבילה"),
        _fixed("booklets", "extras", "ברכונים", 6, "יחידות", "table"),
        *[_fixed(f"spare_{i}", "spare", f"{name} (פשוטים)", 1, "מכל סוג", menus=_SET_MENUS)
          for i, name in enumerate(("צלחות", "מפיות", "מזלגות", "סכינים", "כוסות"), 1)],
        *[_fixed(f"sweet_guest_{i}", "spare", f"{name} (פשוטים) לכל מנה מעבר לעריכה", 1, "יחידות", "beyond_setting", menus=("sweet",))
          for i, name in enumerate(("צלחות", "מזלגות", "כוסות"), 1)],
        *[_fixed(f"sweet_spare_{i}", "spare", name, 1, "חבילה", menus=("sweet",))
          for i, name in enumerate(("מפיות פשוטות", "מזלגות", "סכינים", "כפות"), 1)],
        *[_fixed(f"waiter_event_{i}", "waiter_event", name) for i, name in enumerate(
            ("פלטה", "כף שטוחה למלצר מטבח", "כף גדולה למלצר מטבח", "סכין", "מחתה עמוקה לאורז וכדומה", "מצקת לרוטב"), 1)],
        _fixed("cholent_spoon", "waiter_event", "כף לצ'ולנט", keywords="צולנט, חמין"),
        _fixed("soup_ladle", "waiter_event", "מצקת למרק", keywords="מרק"),
        _fixed("black_tray", "waiter_each", "מגש שחור למנה ראשונה ואיסוף", basis="waiter"),
        _fixed("tongs", "waiter_each", "מלקחיים", basis="waiter"),
        # Only when a schnitzel or fish dish is actually served.
        _fixed("steel_tray", "waiter_each", "מגש נירוסטה לחלוקת שניצל או דג", basis="waiter",
               keywords="שניצל, דג, סלמון, סלומון, אמנון, מושט", kosher=("בשרי", "חלבי")),
    ],
}

# Events approved before the numbers became editable: only the waiters were counted differently.
LEGACY: dict = deepcopy(DEFAULTS)
LEGACY["waiters"] = {kind: {"guests": 50, "disposable": 2, "real": 2} for kind in PROFILES}


LEGACY["setting_prices"] = {"tray": {"price": 0, "per": 1}, "regular": {"price": 0, "per": 1}, "sweet_full_table": 0}
LEGACY["sweet_dishes"] = [{"key": row["key"], "name": row["name"], "keywords": SWEET_NAME_HINTS[row["key"]],
                           "portions_per_unit": row["portions_per_unit"]} for row in DEFAULTS["sweet_dishes"]]


def number(value) -> Fraction:
    """Exact arithmetic on typed numbers: 0.1 stays 0.1, so rounding up never adds a unit by mistake."""
    return Fraction(str(value or 0))


def text(value) -> str:
    return f"{float(value):g}"


def normalize(name: str) -> str:
    for mark in ("׳", "'", "״", '"', "’"):
        name = name.replace(mark, "")
    return name


def matches(keywords: str, name: str) -> bool:
    """keywords: alternatives between commas; all the words of one alternative must appear in the name."""
    name = normalize(name)
    for alternative in normalize(keywords or "").split(","):
        words = alternative.split()
        if words and all(word in name for word in words):
            return True
    return False


def sweet_row(config: dict, dish) -> dict | None:
    """The row of the sweet table list that this dish belongs to."""
    return next((row for row in config["sweet_dishes"]
                 if (dish.id in row["dish_ids"] if "dish_ids" in row else matches(row.get("keywords"), dish.name))), None)


def per_guest(value) -> Fraction:
    """Units per guest typed as "one for every 11 guests" are stored as 0.0909...; read back as exactly 1/11."""
    nearest = Fraction(value or 0).limit_denominator(1000)
    return nearest if abs(float(nearest) - float(value or 0)) < 1e-9 else number(value)


ROUND_LABELS = {"up": "עיגול למעלה", "down": "עיגול למטה", "nearest": "עיגול לקרוב", "none": "בלי עיגול"}


def rounded(value, how: str):
    if how == "none":
        return float(value)
    value = Fraction(value)
    return {"up": math.ceil, "down": math.floor, "nearest": lambda v: math.floor(v + Fraction(1, 2))}[how](value)


def _meat_rows(value) -> list[dict]:
    """Before 2026-12-28 the meat was {key: portions} of the four built-in kinds."""
    return [{**row, "portions_per_unit": value.get(row["key"], row["portions_per_unit"])} for row in deepcopy(DEFAULTS["meat"])]


def menu_row(config: dict, key: str | None) -> dict:
    """The calculation row a menu is linked to; not linked, or the row was deleted = the default row."""
    rows = {row["key"]: row for row in config["menu_rows"]}
    return rows.get(key) or rows.get(config["default_row"]) or config["menu_rows"][0]


def row_tables(config: dict) -> list[dict]:
    return [config[section] if field is None else config[section][field] for section, field in ROW_TABLES] + [
        item["portions_per_bottle"] for item in config["drinks"]["items"]]


def _waiter_rows(value: dict) -> dict:
    """Before the rows (2026-12-28) a sweet table counted waiters as "regular" and a split Shabbat as "shabbat"."""
    return {**({"sweet": value["regular"]} if "regular" in value else {}),
            **({"shabbat_split": value["shabbat"]} if "shabbat" in value else {}), **value}


def merged(payload: dict | None) -> dict:
    """The saved numbers, completed with the defaults of anything added to the system after the save."""
    config = deepcopy(DEFAULTS)
    for section, value in (payload or {}).items():
        if section not in config:
            continue
        if section == "meat" and isinstance(value, dict):
            value = _meat_rows(value)
        if section == "waiters" and "menu_rows" not in payload:
            value = _waiter_rows(value)
        config[section] = {**config[section], **deepcopy(value)} if isinstance(config[section], dict) else deepcopy(value)
    keys = [row["key"] for row in config["menu_rows"]]
    for table in row_tables(config):  # no numbers of a row that was deleted
        for key in [key for key in table if key not in keys]:
            del table[key]
    return config


def fixed_quantity(item: dict, count: float) -> float:
    groups = math.ceil(number(count) / max(number(item.get("per") or 1), Fraction(1, 1000)))
    return round(float(groups * number(item.get("quantity"))), 4)


class CalculationConfigService:
    def __init__(self, db: Session):
        self.db = db

    def _row(self) -> CalculationConfig | None:
        return self.db.query(CalculationConfig).order_by(CalculationConfig.id).first()

    def get(self) -> dict:
        row = self._row()
        return LinkResolver(self.db).calculations(merged(row.payload if row else None))

    def _menus(self) -> list[MenuTemplate]:
        return self.db.query(MenuTemplate).filter(MenuTemplate.is_deleted == False).order_by(MenuTemplate.id).all()  # noqa: E712

    def menu_links(self) -> list[dict]:
        keys = {row["key"] for row in self.get()["menu_rows"]}
        return [{"id": menu.id, "name": menu.name, "is_tray_menu": bool(menu.is_tray_menu),
                 "row": menu.tablecloth_profile if menu.tablecloth_profile in keys else ""} for menu in self._menus()]

    def link_menus(self, links: dict[int, str]) -> None:
        """Links menus to calculation rows. A menu of a row that no longer exists goes back to the default row."""
        keys = {row["key"] for row in self.get()["menu_rows"]}
        for menu in self._menus():
            key = links.get(menu.id, menu.tablecloth_profile)
            key = key if key in keys else ""
            if key != menu.tablecloth_profile:
                menu.tablecloth_profile = key
        self.db.flush()

    def save(self, payload: dict) -> dict:
        row = self._row()
        if row:
            row.payload = payload  # new dict: JSON columns only notice reassignment
        else:
            self.db.add(CalculationConfig(payload=payload))
        self.db.flush()
        return self.get()

    def repoint_tool(self, source_id: int, target_id: int) -> int:
        """Two tools became one (tool_service.merge_into): the fixed items follow."""
        row = self._row()
        items = deepcopy((row.payload or {}).get("fixed_items") or []) if row else []
        linked = [item for item in items if item.get("tool_id") == source_id]
        for item in linked:
            item["tool_id"] = target_id
        if linked:
            row.payload = {**row.payload, "fixed_items": items}
            self.db.flush()
        return len(linked)

    def reset(self) -> dict:
        """The original numbers; the dishes stay linked to their rows."""
        sweet = self.view()["defaults"]["sweet_dishes"]
        self.db.query(CalculationConfig).delete()
        if any(row["dish_ids"] for row in sweet):
            self.db.add(CalculationConfig(payload={"sweet_dishes": sweet}))
        self.db.flush()
        return self.get()

    # ── the dishes of the sweet table list ──

    def _dish_names(self) -> dict[int, str]:
        return dict(self.db.query(Dish.id, Dish.name).filter(Dish.is_deleted == False).order_by(Dish.name))  # noqa: E712

    def view(self) -> dict:
        """For the Settings screen: the numbers without dishes that were deleted, and the original numbers
        with the dishes that are linked today."""
        config, defaults, names = self.get(), deepcopy(DEFAULTS), self._dish_names()
        for row in config["sweet_dishes"]:
            row["dish_ids"] = [dish_id for dish_id in row.get("dish_ids", []) if dish_id in names]
        now = {row["key"]: row["dish_ids"] for row in config["sweet_dishes"]}
        original = {row["key"] for row in defaults["sweet_dishes"]}
        kept = {dish_id for key, ids in now.items() if key in original for dish_id in ids}
        dropped = {dish_id for key, ids in now.items() if key not in original for dish_id in ids}
        for row in defaults["sweet_dishes"]:
            row["dish_ids"] = list(now.get(row["key"], []))
            for dish_id, name in names.items():
                if (dish_id not in kept and (dish_id in dropped or row["key"] not in now)
                        and matches(SWEET_NAME_HINTS[row["key"]], name)):
                    row["dish_ids"].append(dish_id)
                    kept.add(dish_id)
        return {"config": config, "defaults": defaults, "menus": self.menu_links()}

    def link_new_dish(self, dish: Dish) -> None:
        config = self.get()
        if sweet_row(config, dish):
            return
        row = next((row for row in config["sweet_dishes"]
                    if "dish_ids" in row and matches(SWEET_NAME_HINTS.get(row["key"], ""), dish.name)), None)
        if row is None:
            return
        row["dish_ids"].append(dish.id)
        saved = self._row()
        self.save({**(saved.payload if saved else {}), "sweet_dishes": config["sweet_dishes"]})

    def usage(self) -> dict:
        """What the lists of Settings are connected to: the dishes to choose from, the dishes of the sweet
        table menus, the amounts typed in those menus (they win over the list), and the dishes of each kind of meat."""
        names = self._dish_names()
        in_menu, typed = set(), {}
        config = self.get()
        for template in self._menus():
            if template.is_tray_menu or menu_row(config, template.tablecloth_profile)["kind"] != "sweet":
                continue
            for category in [*template.categories, *(cat for meal in template.sub_meals for cat in meal.categories)]:
                for mapping in category.dish_mappings:
                    if category.is_deleted or mapping.is_deleted or mapping.dish_id not in names:
                        continue
                    in_menu.add(mapping.dish_id)
                    if mapping.units_per_guest is not None or category.units_per_guest is not None:
                        typed.setdefault(mapping.dish_id, set()).add(template.name)
        meat: dict[str, set[str]] = {}
        for rule in self.db.query(DishCalculationRule).filter(
                DishCalculationRule.rule_type == "meat", DishCalculationRule.is_active == True):  # noqa: E712
            key = (rule.params or {}).get("formula")
            if key and rule.dish_id in names:
                meat.setdefault(key, set()).add(names[rule.dish_id])
        return {"dishes": [{"id": dish_id, "name": name} for dish_id, name in names.items()],
                "sweet_menu_dishes": [dish_id for dish_id in names if dish_id in in_menu],
                "menu_amounts": [{"dish_id": dish_id, "menus": sorted(menus)} for dish_id, menus in typed.items()],
                "meat_dishes": {key: sorted(dishes) for key, dishes in meat.items()}}
