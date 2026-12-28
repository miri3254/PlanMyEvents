"""Every sheet and column that can be filled in Excel. The order is the order of saving: a sheet may
use names that an earlier sheet of the same file created."""
from __future__ import annotations

from dataclasses import dataclass

from app.core.dish_types import DISH_TYPES
from app.core.driver_instructions import DRIVER_SECTIONS, DRIVER_TEXT_SECTIONS
from app.core.waiter_instructions import WAITER_TEXT_SECTIONS
from app.core.enums import KosherType, ToolCategory, ToolSubCategory, UnitType
from app.services.dessert_rules import PRICING_LABELS
from app.services.excel_io.columns import Column as C

EXAMPLE_PREFIX = "דוגמה:"


@dataclass(frozen=True)
class Sheet:
    key: str
    title: str  # at most 31 characters (Excel)
    group: str
    handler: str  # method of handlers.Handlers
    hint: str
    columns: tuple[C, ...]
    # Rows written in the template under the example, with the values still to fill.
    prefilled: tuple[str, ...] = ()

    @property
    def example(self) -> list:
        """The example is told apart by its first cell, so it is never saved, also when it is left in the file."""
        first, *rest = (column.example for column in self.columns)
        return [f"{EXAMPLE_PREFIX} {first}", *rest]


def _same(enum) -> dict:
    return {member.value: member.value for member in enum}


KOSHER, UNITS = _same(KosherType), _same(UnitType)
SERVING_MODES = {"אישית": "personal", "מרכזית": "central"}
DISHWARE = {"חד פעמי": "disposable", "אמיתי": "real"}
TABLE_GROUPS = {"חד פעמי": "disposable", "אמיתי": "real", "מגשים (ספייר לסועד)": "tray"}
TABLE_BASES = {"לכל סועד": "place_setting", "כלי לכל שולחן": "serving_group"}
KIT_BASES = {"אוטומטי לפי צורת ההגשה": "auto", "לכל מקום ערוך": "place_setting", "כלי לכל שולחן ערוך": "serving_group",
             "לכל סועד": "guest", "לכל שולחן": "table", "ליחידת מנה": "dish_unit", "פעם אחת באירוע": "event"}
MENU_PROFILES = {"אירוע רגיל": "regular", "שבת": "shabbat", "שבת מפוצלת (שתי סעודות)": "shabbat_split", "שולחן מתוק": "sweet"}
DRINKS = {"פפסי": "pepsi", "פפסי מקס": "pepsi_max", "מיץ": "orange_flavored", "מים": "water", "סודה": "soda"}
EVENT_DISHWARE = {"חד פעמי": "חד פעמי", "כלים אמיתיים": "כלים אמיתיים"}
STOCK_TIMES = {"לפני תחילת האירוע": "before", "בשעת תחילת האירוע": "at", "אחרי תחילת האירוע": "after", "ביום שאחרי האירוע": "next_day"}
DESSERT_PRICING = {label: key for key, label in PRICING_LABELS.items()}
LISTS = {"קטגוריות אירועים": "event_categories", "קטגוריות מוצרים": "product_categories", "יחידות תפוקה למנות": "dish_yield_units", "סוגי מנות": "dish_types", "הערות משלוח מוכנות": "delivery_notes",
         **{title: key for key, (title, _lines) in DRIVER_SECTIONS.items()}}
DRIVER_TEXTS = {title: key for key, (title, _html) in {**DRIVER_TEXT_SECTIONS, **WAITER_TEXT_SECTIONS}.items()}

# General settings: the label in the sheet -> (key, the kind of its value). See Handlers.general_setting.
GENERAL = {
    "מתי המלאי יורד": ("stock_mode", C("ערך", "value", "choice", choices=STOCK_TIMES)),
    "כמה שעות לפני או אחרי תחילת האירוע המלאי יורד": ("stock_hours", C("ערך", "value", "number")),
    "אזהרה על מספר אורחים מעל": ("guest_limit", C("ערך", "value", "int")),
    "אזהרה על כמות במלאי מעל": ("stock_limit", C("ערך", "value", "int")),
    "מפות לאירוע מגשים": ("tray_tablecloths", C("ערך", "value", "int")),
    "קינוחים: כמה יחידות לסועד": ("dessert_per_guest", C("ערך", "value", "number")),
    "קינוחים: מה הלקוח משלם": ("dessert_pricing", C("ערך", "value", "choice", choices=DESSERT_PRICING)),
    "קינוחים: המחיר ללקוח": ("dessert_price", C("ערך", "value", "number")),
}

GROUPS = {"products": "מוצרים", "tools": "כלים", "table_settings": "סטים של עריכה והגשה", "dishes": "מנות",
          "menus": "תפריטים", "desserts": "קינוחים", "settings": "הגדרות", "events": "אירועים"}

_MENU = C("שם התפריט", "menu", required=True, example="תפריט בשרי חגיגי")
_MEAL = C("סעודה", "sub_meal", example="", hint="רק בתפריט עם כמה סעודות, למשל שבת. בתפריט רגיל משאירים ריק")

SHEETS: tuple[Sheet, ...] = (
    Sheet("products", "מוצרים", "products", "product", "מוצרי המלאי. מוצר עם שם שכבר קיים מתעדכן, ושם אחר נוסף כחדש.", (
        C("שם המוצר", "name", required=True, example="קמח לבן"),
        C("קטגוריה", "category", "choice", "פסטה וקמחים", choices={}, open_list=True, hint="ריק במוצר חדש = מוצרים יבשים"),
        C("כשרות", "kosher_type", "choice", "פרווה", choices=KOSHER, hint="ריק במוצר חדש = פרווה"),
        C("יחידת מידה", "unit", "choice", "גרם", choices=UNITS, hint="ריק במוצר חדש = יחידות"),
        C("כמות באריזה", "package_quantity", "number", 1000),
        C("מחיר לאריזה", "estimated_price", "number", 6.5),
        C("כמות במלאי", "quantity_in_stock", "number", 5000),
        C("מלאי מינימלי", "min_stock_level", "number", 1000, hint="מתחת לכמות הזאת מופיעה התראה"),
        C("ספק", "supplier", example="מחסני המזון"),
        C("מותג", "brand", example="סוגת"),
        C("ברקוד", "barcode", example="7290000000001"),
        C("סוג שתייה לחישוב אירועים", "drink_type", "choice", "", choices=DRINKS, hint="רק למוצרי שתייה שנכנסים לחישוב האירוע"),
        C("תיאור / הערות", "description", example="לאפייה"),
    )),
    Sheet("tools", "כלים", "tools", "tool", "כלי חד פעמי וכלי אמיתי באותו שם הם שני כלים שונים.", (
        C("שם הכלי", "name", required=True, example="צלחת גדולה יפה"),
        C("סוג", "sub_category", "choice", "חד פעמי", choices=_same(ToolSubCategory), hint="ריק בכלי חדש = אמיתי"),
        C("קטגוריה", "category", "choice", "צלחות", choices=_same(ToolCategory), hint="ריק בכלי חדש = כלי הגשה"),
        C("כמות במלאי", "quantity_in_stock", "int", 400),
        C("מלאי מינימלי", "min_stock_level", "int", 100, hint="מתחת לכמות הזאת מופיעה התראה"),
        C("יחידות באריזה", "package_quantity", "int", 50),
        C("מחיר לאריזה", "package_price", "number", 35),
        C("מותג", "brand", example=""),
        C("צבע", "color", example="לבן"),
        C("גודל", "size", example='26 ס"מ'),
        C("תיאור / הערות", "description", example=""),
    )),
    Sheet("kits", "ערכות הגשה", "table_settings", "kit", "הכלים שבהם מגישים מנה. שורה לכל כלי, ושם הערכה חוזר בכל שורה.", (
        C("שם הערכה", "name", required=True, example="קערה גדולה וכף הגשה"),
        C("צורת הגשה", "serving_mode", "choice", "מרכזית", choices=SERVING_MODES, hint="חובה בערכה חדשה"),
        C("סוג הכלי", "dishware_type", "choice", "חד פעמי", required=True, choices=DISHWARE),
        C("שם הכלי", "tool", required=True, example="קערה גדולה", hint="שם של כלי שקיים במערכת או בגיליון הכלים"),
        C("כמות", "quantity", "number", 1),
        C("לפי מה סופרים", "quantity_basis", "choice", "אוטומטי לפי צורת ההגשה", choices=KIT_BASES),
    )),
    Sheet("dish_type_kits", "ערכה לפי סוג מנה", "table_settings", "dish_type_kit",
          "הכלים של כל סוג מנה, כשלא נבחרו כלים אחרים למנה עצמה.", (
        C("סוג המנה", "dish_type", "choice", "תוספת", required=True, choices={t: t for t in DISH_TYPES}, open_list=True),
        C("ערכה להגשה אישית", "personal", example=""),
        C("ערכה להגשה מרכזית", "central", example="קערה גדולה וכף הגשה"),
    )),
    Sheet("table_settings", "עריכת שולחן", "table_settings", "table_setting",
          "מה עורכים לכל סועד. שורה לכל פריט, ושם הסט חוזר בכל שורה.", (
        C("שם הסט", "name", required=True, example="עריכה חגיגית"),
        C("סוג הסט", "group", "choice", "חד פעמי", required=True, choices=TABLE_GROUPS),
        C("פריט", "item", example="צלחת גדולה", hint="ריק = שם הכלי"),
        C("הכלי מהמלאי", "tool", required=True, example="צלחת גדולה יפה", hint="שם של כלי שקיים במערכת או בגיליון הכלים"),
        C("כמות", "quantity", "number", 1),
        C("לפי מה סופרים", "quantity_basis", "choice", "לכל סועד", choices=TABLE_BASES),
        C("ברירת מחדל", "is_default", "bool", "לא", hint="כן = הסט הרגיל של הסוג הזה"),
    )),
    Sheet("dishes", "מנות", "dishes", "dish", "המנות עצמן. המתכון ממולא בגיליון מרכיבי מנות.", (
        C("שם המנה", "name", required=True, example="עוף בתנור בעשבי תיבול"),
        C("סוג המנה", "dish_type", "choice", "מנה עיקרית", choices={t: t for t in DISH_TYPES}, open_list=True),
        C("כשרות", "kosher_type", "choice", "בשרי", choices=KOSHER, hint="כשיש מתכון עם מוצרים מקושרים, הכשרות נקבעת לפיהם"),
        C("יחידה אחת מספיקה לכמה סועדים", "serving_size", "number", 1),
        C("כמות שיוצאת מהמתכון", "yield_quantity", "number", 2),
        C("יחידת הכמות שיוצאת", "yield_unit", example="גסטרונום"),
        C("עלות לסועד", "base_price", "number", 18, hint="מחושבת לבד כשיש מתכון מלא עם מחירים"),
        C("מחיר ללקוח", "client_price", "number", 45),
        C("ערכה להגשה אישית", "kit_personal", example="", hint="שם של ערכת הגשה. ריק = לפי סוג המנה"),
        C("ערכה להגשה מרכזית", "kit_central", example="קערה גדולה וכף הגשה", hint="שם של ערכת הגשה. ריק = לפי סוג המנה"),
        C("תיאור", "description", example="כרעיים ברוטב עשבי תיבול"),
        C("הוראות הגשה", "serving_description", example=""),
        C("הערות למלצרים", "waiter_notes", example="להגיש חם"),
        C("הערות פנימיות", "notes", example=""),
        C("פעילה", "is_active", "bool", "כן"),
    )),
    Sheet("ingredients", "מרכיבי מנות", "dishes", "ingredient", "המתכונים. שורה לכל מרכיב, ושם המנה חוזר בכל שורה.", (
        C("שם המנה", "dish", required=True, example="עוף בתנור בעשבי תיבול"),
        C("שם המוצר", "product", required=True, example="כרעיים עוף"),
        C("כמות", "quantity", "number", 12),
        C("יחידת מידה", "unit", "choice", "יחידות", choices=UNITS, hint="ריק = היחידה של המוצר"),
        C("מרכיב להגשה", "is_serving_component", "bool", "לא", hint="כן = מוסיפים אותו בזמן ההגשה"),
        C("הערה", "note", example=""),
    )),
    Sheet("menus", "תפריטים", "menus", "menu", "התפריטים עצמם. הקטגוריות והמנות ממולאות בגיליונות הבאים.", (
        C("שם התפריט", "name", required=True, example="תפריט בשרי חגיגי"),
        C("כשרות", "kosher_type", "choice", "בשרי", choices=KOSHER, hint="ריק בתפריט חדש = פרווה"),
        C("סוג חישוב כמויות", "tablecloth_profile", "choice", "אירוע רגיל", choices={}, open_list=True,
          hint="שם של שורת חישוב מההגדרות: שתייה, לחמניות, מפות, מציות ומלצרים. ריק = שורת ברירת המחדל"),
        C("תפריט מגשים", "is_tray_menu", "bool", "לא"),
        C("מינימום אורחים", "min_guests", "int", 50),
        C("מחיר לסועד", "base_price_per_guest", "number", 180, hint="בתפריט מגשים משאירים ריק"),
        C("תוספת כלים אמיתיים לסועד", "real_dishes_extra_per_guest", "number", 25),
        C("עריכת שולחן חד פעמית", "disposable_setting", example="", hint="שם סט מגיליון עריכת שולחן. ריק = ברירת המחדל"),
        C("עריכת שולחן אמיתית", "real_setting", example="", hint="שם סט מגיליון עריכת שולחן. ריק = ברירת המחדל"),
        C("ספייר חד פעמי למגשים", "tray_setting", example="", hint="רק בתפריט מגשים. ריק = ברירת המחדל"),
        C("מספר מפות", "tray_tablecloths", "int", example="", hint="רק בתפריט מגשים. ריק = ברירת המחדל מההגדרות"),
        C("תיאור", "description", example=""),
    )),
    Sheet("menu_meals", "סעודות בתפריט", "menus", "menu_meal", "רק לתפריט עם כמה סעודות, למשל שבת.", (
        C("שם התפריט", "menu", required=True, example="תפריט שבת"),
        C("שם הסעודה", "name", required=True, example="ליל שבת"),
        C("סדר הצגה", "display_order", "int", 1),
        C("אפשר לפצל", "is_splittable", "bool", "לא"),
        C("תוספת מחיר לפיצול", "split_extra_charge", "number", ""),
    )),
    Sheet("menu_categories", "קטגוריות בתפריט", "menus", "menu_category", "החלקים של כל תפריט, וכמה מנות בוחרים מכל חלק.", (
        _MENU, _MEAL,
        C("שם הקטגוריה", "name", required=True, example="מנה עיקרית"),
        C("כמה מנות לבחירה", "quota", "int", 2, hint="ריק = בלי הגבלה"),
        C("חובה לבחור", "is_required", "bool", "כן"),
        C("סדר הצגה", "display_order", "int", 3),
        C("יחידות במגש", "tray_quantity", "int", "", hint="רק בתפריט מגשים"),
        C("מחיר למגש", "tray_price", "number", "", hint="רק בתפריט מגשים"),
        C("עלות למגש", "tray_cost", "number", "", hint="רק בתפריט מגשים"),
        C("יחידות לסועד מכל הקטגוריה", "units_per_guest", "number", "", hint="מתחלק בין המנות שנבחרו. ריק = לא מחשבים כאן"),
    )),
    Sheet("menu_dishes", "מנות בתפריט", "menus", "menu_dish", "אילו מנות אפשר לבחור בכל קטגוריה.", (
        _MENU, _MEAL,
        C("קטגוריה", "category", required=True, example="מנה עיקרית"),
        C("שם המנה", "dish", required=True, example="עוף בתנור בעשבי תיבול"),
        C("צורת הגשה", "default_serving_mode", "choice", "מרכזית", choices=SERVING_MODES),
        C("שדרוג בתשלום", "is_upgrade", "bool", "לא"),
        C("תוספת מחיר", "extra_charge", "number", ""),
        C("יחידות לסועד", "units_per_guest", "number", "", hint="כמות קבועה למנה הזו. ריק = לפי הקטגוריה"),
        C("יחידות במגש", "tray_quantity", "int", "", hint="רק בתפריט מגשים. ריק = לפי הקטגוריה"),
        C("מחיר למגש", "tray_price", "number", "", hint="רק בתפריט מגשים. ריק = לפי הקטגוריה"),
        C("עלות למגש", "tray_cost", "number", "", hint="רק בתפריט מגשים. ריק = לפי הקטגוריה"),
        C("אריזה למגש", "tray_packaging", example="", hint="רק בתפריט מגשים"),
        C("סדר הצגה", "display_order", "int", 1),
    )),
    Sheet("desserts", "קינוחים", "desserts", "dessert", "רשימת הקינוחים שאפשר לבחור באירוע.", (
        C("שם הקינוח", "name", required=True, example="מוס שוקולד"),
        C("המוצר במלאי", "product", example="", hint="ריק = מוצר באותו שם"),
        C("יחידות לסועד", "units_per_guest", "number", "", hint="ריק = חלק מהכמות הכללית"),
        C("מחיר ללקוח ליחידה", "client_price", "number", 6),
    )),
    Sheet("dessert_sets", "סטים של קינוחים", "desserts", "dessert_set", "שורה לכל קינוח בסט, ושם הסט חוזר בכל שורה.", (
        C("שם הסט", "name", required=True, example="שולחן קינוחים"),
        C("שם הקינוח", "dessert", required=True, example="מוס שוקולד"),
        C("אחוז מסך הקינוחים", "percent", "percent", 30, hint="למשל 50. ריק = חלק שווה ממה שנשאר"),
        C("ברירת מחדל", "is_default", "bool", "כן"),
    )),
    Sheet("general", "הגדרות כלליות", "settings", "general_setting", "ממלאים רק את מה שרוצים לשנות. ערך ריק לא משנה כלום.", (
        C("ההגדרה", "setting", "choice", "אזהרה על מספר אורחים מעל", required=True, choices={label: label for label in GENERAL}),
        C("ערך", "value", example=800),
    ), prefilled=tuple(GENERAL)),
    Sheet("lists", "רשימות", "settings", "list_value", "ערכים שנוספים לרשימות של ההגדרות. ערך שכבר קיים לא נוסף שוב.", (
        C("הרשימה", "list", "choice", "קטגוריות אירועים", required=True, choices=LISTS),
        C("ערך", "value", required=True, example="בר מצווה"),
    )),
    Sheet("units", "המרות יחידות", "settings", "unit_conversion", "כמה שווה יחידה אחת ביחידה אחרת.", (
        C("מיחידה", "from_unit", "choice", "כוס", required=True, choices=UNITS),
        C("ליחידה", "to_unit", "choice", "גרם", required=True, choices=UNITS),
        C("כמה זה", "factor", "number", 140, required=True),
        C("תיאור", "description", example="כוס קמח"),
    )),
    Sheet("driver_texts", "הוראות למוביל", "settings", "driver_text",
          "הטקסט הקבוע בדפי המוביל. הטקסט החדש מחליף את הקיים. שורה חדשה בתוך התא: Alt+Enter.", (
        C("הקטע", "section", "choice", "לפני היציאה", required=True, choices=DRIVER_TEXTS),
        C("הטקסט", "text", required=True, example="לספור את הארגזים ולהשוות לרשימה"),
    )),
    Sheet("events", "אירועים", "events", "event", "אירוע חדש נשמר כטיוטה. אירוע שכבר אושר או הסתיים לא מתעדכן מהקובץ.", (
        C("שם האירוע", "name", required=True, example="שבע ברכות לוי"),
        C("תפריט", "menu_type", example="תפריט בשרי חגיגי", hint="חובה באירוע חדש. שם של תפריט קיים"),
        C("תאריך", "date", "date", "15/03/2027", hint="חובה באירוע חדש. יום/חודש/שנה"),
        C("שעה", "event_time", "time", "19:30"),
        C("מספר אורחים", "guest_count", "int", 120, hint="חובה באירוע חדש"),
        C("קטגוריית אירוע", "event_category", "choice", "שבע ברכות", choices={}, open_list=True),
        C("סוג הכלים", "dishware_type", "choice", "חד פעמי", choices=EVENT_DISHWARE),
        C("מספר מפות", "tray_tablecloths", "int", hint="רק באירוע מגשים. ריק = ברירת המחדל מההגדרות"),
        C("שם בעל האירוע", "owner_name", example="משפחת לוי"),
        C("טלפון בעל האירוע", "owner_phone", "phone", "050-1234567"),
        C("אימייל בעל האירוע", "owner_email", example="levi@example.com"),
        C("שם האולם", "venue_name", example="אולמי השמחה"),
        C("כתובת", "address", example="הרצל 10"),
        C("עיר", "city", example="ירושלים"),
        C("קומה", "floor", "int", 1),
        C("יש מעלית", "has_elevator", "bool", "כן"),
        C("קוד כניסה", "access_code", example=""),
        C("איש קשר במקום", "onsite_contact_name", example=""),
        C("טלפון איש קשר במקום", "onsite_contact_phone", "phone", ""),
        C("בעל האולם", "hall_owner_name", example=""),
        C("טלפון בעל האולם", "hall_owner_phone", "phone", ""),
        C("הערות", "notes", example=""),
    )),
    Sheet("event_dishes", "מנות באירוע", "events", "event_dish", "המנות שנבחרו לכל אירוע. בתפריט מגשים הכמות היא מספר המגשים.", (
        C("שם האירוע", "event", required=True, example="שבע ברכות לוי"),
        _MEAL,
        C("קטגוריה", "category", example="מנה עיקרית", hint="ריק = הקטגוריה שבה המנה נמצאת בתפריט"),
        C("שם המנה", "dish", required=True, example="עוף בתנור בעשבי תיבול"),
        C("כמות", "quantity", "int", "", hint="ריק = מחושב לפי מספר האורחים"),
        C("צורת הגשה", "serving_mode", "choice", "", choices=SERVING_MODES, hint="ריק = כמו בתפריט"),
        C("שדרוג בתשלום", "is_upgrade", "bool", "", hint="ריק = כמו בתפריט"),
        C("תוספת מחיר", "extra_charge", "number", "", hint="ריק = כמו בתפריט"),
        C("מתנה", "is_gift", "bool", ""),
        C("הערות", "notes", example=""),
    )),
)

BY_KEY = {sheet.key: sheet for sheet in SHEETS}


def sheets_of(group: str | None) -> list[Sheet]:
    return [sheet for sheet in SHEETS if group in (None, "", "all") or sheet.group == group]
