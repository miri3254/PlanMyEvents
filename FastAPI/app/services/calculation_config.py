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

from app.core.waiter_instructions import ASSEMBLY_TEXTS
from app.models.calculation_config import CalculationConfig

# The menu's calculation type (MenuTemplate.tablecloth_profile); tray menus are recognised separately.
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


def _guide(key, keywords, contents, central, personal="", central_real="", personal_real="") -> dict:
    return {"key": key, "keywords": keywords, "contents": contents, "central": central, "personal": personal,
            "central_real": central_real, "personal_real": personal_real}


def _fixed(key, group, name, quantity=1, unit="יחידות", basis="event", per=1, menus=(), keywords="", kosher=(), notes="") -> dict:
    return {"key": key, "group": group, "name": name, "quantity": quantity, "unit": unit, "basis": basis, "per": per,
            "menus": list(menus), "keywords": keywords, "kosher": list(kosher), "product_id": None, "notes": notes}


_SET_MENUS = ("regular", "shabbat")
_PERSONAL = ("צלחת שקופה פשוטה + מזלג פשוט", "", "צלחת פשוטה + מזלג פשוט")
_BOTTLE = lambda sweet: _profiles(9, sweet, 8, 8)  # noqa: E731

SWEET_LIST_PORTIONS = 3

DEFAULTS: dict = {
    "tables": {"guests_per_table": 8, "sweet_share": 0.5},
    "waiters": {"regular": {"guests": 50, "disposable": 2, "real": 3}, "shabbat": {"guests": 70, "disposable": 3, "real": 4}},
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
    "rolls": {"per_portion": _profiles(1.5, 0.375, 3, 4.2)},
    "crackers": {"portions_per_pack": _profiles(0, 16, 0, 0)},  # 0 = not in this kind of event
    # portions_per_unit: one unit for every X portions; 0 = never calculated, only typed in the event.
    # keywords: alternatives between commas; every word of one alternative must be in the dish name. First row wins.
    "sweet_dishes": [
        {"key": "pie", "name": "פשטידות", "keywords": "פשטיד", "portions_per_unit": 0},
        {"key": "blintz", "name": "בלינצ'ס", "keywords": "בלינצ", "portions_per_unit": 1.5},
        {"key": "tortilla", "name": "טורטיה", "keywords": "טורטי", "portions_per_unit": 3},
        {"key": "cigars", "name": "סיגרים", "keywords": "סיגר", "portions_per_unit": 2},
        {"key": "filo", "name": "פילו", "keywords": "פילו", "portions_per_unit": 3},
        {"key": "noodles", "name": "נודלס", "keywords": "נודל", "portions_per_unit": 3},
        {"key": "noodle_kugel", "name": "קוגל איטריות", "keywords": "קוגל איטר, קוגל אטר", "portions_per_unit": 3},
        {"key": "potato_kugel", "name": 'קוגל תפו"א', "keywords": "קוגל תפו", "portions_per_unit": 3},
        {"key": "cholent", "name": "צ'ולנט / תפו\"א פיקנטי", "keywords": "צולנט, צונט, חמין, תפו פיקנט", "portions_per_unit": 3},
        {"key": "rice", "name": "אורז", "keywords": "אורז", "portions_per_unit": 3},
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
    "rounding": {"rolls": "up", "tablecloths": "up", "crackers": "up", "dishes": "up", "garnishes": "none", "waiters": "up"},
    "fees": {"percent": 2.2, "vat_percent": 18, "max_installments": 3},
    # Charged on top of the menu price: price for every `per` guests (whole groups), when the menu charges it.
    # The tray set is the client's price list: 35 ₪ for 10-12 people. The other prices were never given.
    "setting_prices": {"tray": {"price": 35, "per": 12}, "regular": {"price": 0, "per": 1}, "sweet_full_table": 0},
    "shopping": {"reserve_percent": 0},
    "events": {"guest_change_days": 7},
    "general": {"upcoming_days": 30, "trend_months": 6, "backups_kept": 14},
    # Texts of the waiter sheet, by the workbook sheets "חישוב כלים" and "חישוב כלים אמיתיים". A dish is
    # recognised by the start of the words in its name; the first row wins. An empty "real" text = as disposable.
    "serving_texts": {"rolls_vessel": "קערה", "crackers_vessel": "קסרול שקוף", "central_rule": "כלים מרכזיים: כלי אחד לכל שולחן ערוך"},
    "serving_guide": [
        _guide("cabbage", "כרוב", "כרוב לבן + כרוב סגול + בצל ירוק + רוטב + געלה / חמנייה פיקנטית / פקאן", "קערה גלאס + כף יפה", central_real="קערה לכרוב + כף יפה"),
        _guide("lettuce", "חסה", "חסה + שרי + פטריות + נבטים + בצל סגול + רוטב + נשנושים / פקאן", "קערה שקופה עגולה גדולה + כף יפה", central_real="קערה לחסה + כף יפה"),
        _guide("eggplant", "חציל", "חציל סירות + טחינה + פטרוזיליה + צנוברים", "צלחת גדולה מהסוג של העריכה + סכין ומזלג יפים", central_real="צלחת לחציל סירות + סכין ומזלג יפים"),
        _guide("hummus", "חומוס", "חומוס + חומוס גרגרים + שמן זית / בצל / סחוג / פטרוזיליה", "צלחת קטנה מהסוג של העריכה + כפית יפה", central_real="צלחת חומוס + כפית יפה"),
        _guide("carrot", "גזר, חמוצ, שרי", "גזר גוליאני + מנצס / קופסה מוכנה חמוצים / שרי", "מרקית מהסט של העריכה + כפית יפה", central_real="מרקית לסלט + כפית יפה"),
        _guide("sweet_potato", "בטטה", "", "קסרול מהסט של העריכה + כפית יפה", central_real="קסרול לסלט + כפית יפה"),
        _guide("soup", "מרק", "מרק כתום + קרוטונים", "קרוטונים: קסרול מרכזי + כפית יפה", "מרקית אישית + כף יפה אישית"),
        _guide("tortilla", "טורטי", "טורטיות + צ'ילי", "אובל נמוך + כף יפה", *_PERSONAL),
        _guide("blintz", "בלינצ", "בלינצ'ס + רוטב", "אובל נמוך + כף יפה", *_PERSONAL),
        _guide("pepper", "פלפל", "", "אובל עמוק + כף יפה", *_PERSONAL),
        _guide("filo", "פילו", "", "אובל נמוך + כף יפה", *_PERSONAL),
        _guide("schnitzel", "שניצל", "", "אובל נמוך + כף יפה", "הגשה אישית"),
        _guide("chicken", "עוף", "", "אובל עמוק + כף יפה", "הגשה אישית"),
        _guide("salmon", "סלמון, סלומון", "", "אובל עמוק + כף יפה", "הגשה אישית"),
        _guide("kugel", "קוגל", "", "אובל עמוק + כף יפה"),
        _guide("rice", "אורז", "אורז + תוספת", "קערה כלנית + כף יפה", central_real="קערה לאורז + כף יפה"),
        _guide("potato", "תפוא, תפוחי אדמה", "", "קערה כלנית + כף יפה", central_real='קערה לתפו"א + כף יפה'),
        _guide("beans", "שעועית", "שעועית + שומשום ושקדים", "מרקית מהסט של העריכה + כף יפה", central_real="מרקית או קערה דומה לשעועית + כף יפה"),
        _guide("pasta", "פסטה", "", "קערה כלנית + כף יפה", central_real="קערה לפסטה + כף יפה"),
        _guide("cigars", "סיגר", "", "אובל נמוך + כף יפה"),
        _guide("pie", "פשטיד", "", "אובל נמוך + כף יפה"),
        _guide("cholent", "צולנט, צונט, חמין", "", "קערה שקופה כפולה", central_real="קערה לצ'ונט"),
        _guide("dessert", "קינוח", "מיקס קינוחים", "אובל גדול / מגש זהב + כפית", "הגשה אישית + כפית"),
    ],
    # Offered in the dish form, never printed by guess.
    "assembly_texts": [{"key": f"assembly_{i}", "keywords": ", ".join(words), "text": body} for i, (words, body) in enumerate(ASSEMBLY_TEXTS, 1)],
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
LEGACY["waiters"] = {kind: {"guests": 50, "disposable": 2, "real": 2} for kind in ("regular", "shabbat")}


LEGACY["setting_prices"] = {"tray": {"price": 0, "per": 1}, "regular": {"price": 0, "per": 1}, "sweet_full_table": 0}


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


def guide_row(rows: list[dict], name: str) -> dict | None:
    """The first row whose keywords fit the dish. By the start of a word, so "שרי" does not match "בשרי"."""
    name = normalize(name or "")
    words = name.split()
    for row in rows:
        for alternative in filter(None, (part.strip() for part in normalize(row["keywords"]).split(","))):
            if (alternative in name) if " " in alternative else any(word.startswith(alternative) for word in words):
                return row
    return None


ROUND_LABELS = {"up": "עיגול למעלה", "down": "עיגול למטה", "nearest": "עיגול לקרוב", "none": "בלי עיגול"}


def rounded(value, how: str):
    if how == "none":
        return float(value)
    value = Fraction(value)
    return {"up": math.ceil, "down": math.floor, "nearest": lambda v: math.floor(v + Fraction(1, 2))}[how](value)


def _meat_rows(value) -> list[dict]:
    """Before 2026-12-28 the meat was {key: portions} of the four built-in kinds."""
    return [{**row, "portions_per_unit": value.get(row["key"], row["portions_per_unit"])} for row in deepcopy(DEFAULTS["meat"])]


def merged(payload: dict | None) -> dict:
    """The saved numbers, completed with the defaults of anything added to the system after the save."""
    config = deepcopy(DEFAULTS)
    for section, value in (payload or {}).items():
        if section not in config:
            continue
        if section == "meat" and isinstance(value, dict):
            value = _meat_rows(value)
        config[section] = {**config[section], **deepcopy(value)} if isinstance(config[section], dict) else deepcopy(value)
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
        return merged(row.payload if row else None)

    def save(self, payload: dict) -> dict:
        row = self._row()
        if row:
            row.payload = payload  # new dict: JSON columns only notice reassignment
        else:
            self.db.add(CalculationConfig(payload=payload))
        self.db.flush()
        return self.get()

    def reset(self) -> dict:
        self.db.query(CalculationConfig).delete()
        self.db.flush()
        return self.get()
