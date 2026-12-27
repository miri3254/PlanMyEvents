"""Printed event documents (branded): serving instructions, packing list, driver out/return sheets.

Business source: docs/catering-todo/sources/caterer-document-instructions-2026-11.md and the
workbook tool sheets ("חישוב כלים"). All quantities come from EventCalculationService —
documents never recompute business formulas, they only arrange the calculated rows.
"""
from __future__ import annotations

from collections import OrderedDict
from io import BytesIO
from typing import Any

from sqlalchemy.orm import Session

from app.models.dish import Dish
from app.models.event import Event, EventDeliveryNote
from app.models.menu import MenuCategory, MenuSubMeal
from app.core.enums import EventStatus
from app.services import stock_timing
from app.services.event_calculation_service import EventCalculationService
from app.core.driver_instructions import DRIVER_STAGE_KEYS, driver_lines, driver_title
from app.services.document_text_service import DocumentTextService
from app.services.table_setting_rules import group_for
from app.services.table_setting_service import TableSettingService
from app.utils import branded_pdf as B
from app.utils.pdf_generator import _is_waiter_cutlery

# Workbook "חישוב כלים" E8/E9/E11/E5 (table-setting instructions), verbatim meaning.
SETTING_REGULAR = ("צלחת קטנה וגדולה מהסוג היפה (לא מהפשוטות של הספייר וההגשה האישית) + כוס מהסוג היפה + "
                   "מפית מדוגמת + 2 סכינים + 2 מזלגות מהסוג היפה + מלחייה + ברכונים באמצע")
SETTING_SWEET = ("עריכה של חצי מכמות המנות: צלחת קטנה מהסוג היפה (לא מהפשוטות של הספייר וההגשה האישית) + "
                 "כוס מהסוג היפה + מפית, סכין ומזלג מהסוג היפה + מלחייה + ברכונים באמצע")
SETTING_EXTRA = ("בשולחן מתוק כל המנות הנוספות, וכן באירוע רגיל אם האורחים מבקשים צלחת נוספת / נשבר / נוספו אורחים "
                 "וכדומה – להביא מהסוג הפשוט יותר")
SETTING_TABLES = ("סידור שולחנות לפי מה שכתוב בדף: מזרח / מרובעים / ח' וכדומה. מפות לפי הצורך: שולחן מרובע או רחב – "
                  "מפות מרובעות; צר וארוך – מלבניות (מזרח בדרך כלל במלבן)")
CENTRAL_RULE = "כלים מרכזיים: כלי אחד לכל 8 מקומות ערוכים"

# Workbook "חישוב כלים" A12:C59 (user 2026-12-07: every salad/item's serving form goes on the
# serving instructions). (name tokens, contents, central "vessel + utensil", personal "vessel + utensil").
# First matching row wins, so specific tokens come before general ones. Text only; quantities stay in the calc.
WORKBOOK_SERVING_GUIDE = [
    (("כרוב",), "כרוב לבן + כרוב סגול + בצל ירוק + רוטב + געלה / חמנייה פיקנטית / פקאן", "קערה גלאס + כף יפה", None),
    (("חסה",), "חסה + שרי + פטריות + נבטים + בצל סגול + רוטב + נשנושים / פקאן", "קערה שקופה עגולה גדולה + כף יפה", None),
    (("חציל",), "חציל סירות + טחינה + פטרוזיליה + צנוברים", "צלחת גדולה מהסוג של העריכה + סכין ומזלג יפים", None),
    (("חומוס",), "חומוס + חומוס גרגרים + שמן זית / בצל / סחוג / פטרוזיליה", "צלחת קטנה מהסוג של העריכה + כפית יפה", None),
    (("גזר", "חמוצ", "שרי"), "גזר גוליאני + מנצס / קופסה מוכנה חמוצים / שרי", "מרקית מהסט של העריכה + כפית יפה", None),
    (("בטטה",), "", "קסרול מהסט של העריכה + כפית יפה", None),
    (("מרק",), "מרק כתום + קרוטונים", "קרוטונים: קסרול מרכזי + כפית יפה", "מרקית אישית + כף יפה אישית"),
    (("טורטי",), "טורטיות + צ'ילי", "אובל נמוך + כף יפה", "צלחת שקופה פשוטה + מזלג פשוט"),
    (("בלינצ",), "בלינצ'ס + רוטב", "אובל נמוך + כף יפה", "צלחת שקופה פשוטה + מזלג פשוט"),
    (("פלפל",), "", "אובל עמוק + כף יפה", "צלחת שקופה פשוטה + מזלג פשוט"),
    (("פילו",), "", "אובל נמוך + כף יפה", "צלחת שקופה פשוטה + מזלג פשוט"),
    (("שניצל",), "", "אובל נמוך + כף יפה", "הגשה אישית"),
    (("עוף",), "", "אובל עמוק + כף יפה", "הגשה אישית"),
    (("סלמון", "סלומון"), "", "אובל עמוק + כף יפה", "הגשה אישית"),
    (("קוגל",), "", "אובל עמוק + כף יפה", None),
    (("אורז",), "אורז + תוספת", "קערה כלנית + כף יפה", None),
    (("תפוא", "תפוחי אדמה"), "", "קערה כלנית + כף יפה", None),
    (("שעועית",), "שעועית + שומשום ושקדים", "מרקית מהסט של העריכה + כף יפה", None),
    (("פסטה",), "", "קערה כלנית + כף יפה", None),
    (("סיגר",), "", "אובל נמוך + כף יפה", None),
    (("פשטיד",), "", "אובל נמוך + כף יפה", None),
    (("צולנט", "צונט", "חמין"), "", "קערה שקופה כפולה", None),
    (("קינוח",), "מיקס קינוחים", "אובל גדול / מגש זהב + כפית", "הגשה אישית + כפית"),
]
WORKBOOK_HAMOTZI = "המוציא: לחמניות בקערה; מצות בקסרול שקוף."


# Sheet "חישוב כלים אמיתיים" C11:C57: where a real-dishware event uses another vessel than the
# disposable one above. Same first-match rule; rows not listed here are the same in both sheets.
REAL_SERVING_VESSELS = [
    (("כרוב",), "קערה לכרוב + כף יפה"),
    (("חסה",), "קערה לחסה + כף יפה"),
    (("חציל",), "צלחת לחציל סירות + סכין ומזלג יפים"),
    (("חומוס",), "צלחת חומוס + כפית יפה"),
    (("גזר", "חמוצ", "שרי"), "מרקית לסלט + כפית יפה"),
    (("בטטה",), "קסרול לסלט + כפית יפה"),
    (("אורז",), "קערה לאורז + כף יפה"),
    (("תפוא", "תפוחי אדמה"), 'קערה לתפו"א + כף יפה'),
    (("שעועית",), "מרקית או קערה דומה לשעועית + כף יפה"),
    (("פסטה",), "קערה לפסטה + כף יפה"),
    (("צולנט", "צונט", "חמין"), "קערה לצ'ונט"),
]


def workbook_serving_guide(dish_name: str, real: bool = False):
    name = (dish_name or "").replace('"', "").replace("״", "").replace("'", "").replace("׳", "")
    words = name.split()

    def matches(tokens) -> bool:
        # Word-start match: "שרי" must not match "בשרי".
        return any((t in name) if " " in t else any(w.startswith(t) for w in words) for t in tokens)

    for tokens, contents, central, personal in WORKBOOK_SERVING_GUIDE:
        if matches(tokens):
            if real:
                central = next((vessel for real_tokens, vessel in REAL_SERVING_VESSELS if real_tokens == tokens), central)
                personal = personal and personal.replace("צלחת שקופה פשוטה", "צלחת פשוטה")
            return contents, central, personal
    return None


PER_EVENT_WAITER_TOOLS = ["פלטה", "כף שטוחה למלצר מטבח", "כף גדולה למלצר מטבח", "סכין",
                          "מחתה עמוקה לאורז וכדומה", "מצקת לרוטב"]
PER_WAITER_TOOLS = ["מגש שחור למנה ראשונה ואיסוף", "מלקחיים"]
EXTRAS = ["כפפות", "אשפתונים", "מלחיות", "מלח", "ברכונים"]


def _fmt(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value or "")
    return str(int(number)) if number.is_integer() else f"{number:.2f}".rstrip("0").rstrip(".")


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _yes(value) -> str:
    return "כן" if value else "לא"


class EventDocumentsService:
    def __init__(self, db: Session, plain: bool = False):
        self.db = db
        self.plain = plain  # ink-saving print: no coloured background
        self.calc = EventCalculationService(db)
        self.settings_sets = TableSettingService(db)

    @staticmethod
    def display_name(event: Event) -> str:
        """Caterer: event name = family name; unique name = family + menu."""
        family, menu = (event.name or "").strip(), (event.menu_type or "").strip()
        return f"{family} – {menu}" if menu and family and menu not in family else family

    # ── data ──────────────────────────────────────────────────────────
    def _context(self, event: Event) -> dict[str, Any]:
        summary = self.calc.summarize(event)
        profile, template = self.calc._menu_calculation_profile(event)
        return {
            "summary": summary,
            "profile": profile,
            "template": template,
            "is_sweet": profile == "sweet",
            "places": self.calc._place_setting_count(event),
            "waiters": self.calc.waiter_count(event),
            "tables": self.calc.table_count(event),
        }

    def _header_pairs(self, event: Event, ctx: dict, driver: bool = False) -> list[tuple[str, Any]]:
        owners = " | ".join(f"{o.name} {o.phone or ''}".strip() for o in event.owners)
        pairs = [
            ("תאריך", event.date.strftime("%d/%m/%Y") if event.date else ""),
            ("שעה", event.event_time),
            ("תאריך עברי", event.hebrew_date),
            ("תפריט", event.menu_type),
            ("אולם / מקום", event.venue_name),
            ("כתובת האולם (רחוב ומספר, עיר)", ", ".join(p for p in [event.address, event.city] if p)),
            ("קומה", f"{event.floor}{' (יש מעלית)' if event.has_elevator else ''}" if event.floor not in (None, "") else None),
            ("קוד כניסה", event.access_code),
            ("בעל האולם", event.hall_owner_name),
            ("טלפון בעל האולם", event.hall_owner_phone),
            ("איש קשר במקום", event.onsite_contact_name),
            ("טלפון איש קשר", event.onsite_contact_phone),
            ("בעלי האירוע", owners),
            ("סוג כלים", event.dishware_type or ("כלים אמיתיים" if event.is_real_dishes else "חד פעמי")),
        ]
        if not driver:
            pairs += [("סועדים", event.guest_count), ("מקומות ערוכים", ctx["places"]),
                      ("שולחנות", ctx["tables"]), ("מלצרים", ctx["waiters"])]
        return pairs

    def _category(self, ed) -> tuple[int, str, str]:
        cat = self.db.get(MenuCategory, ed.category_id) if ed.category_id else None
        sub = self.db.get(MenuSubMeal, ed.sub_meal_id) if ed.sub_meal_id else None
        if not cat and ed.dish and ed.dish.menu_mappings:
            cat = ed.dish.menu_mappings[0].category
        name = (cat.name_hebrew if cat else None) or "מנות נוספות"
        return ((sub.display_order if sub else 0) * 1000 + (cat.display_order if cat else 999), name, sub.name if sub else "")

    def dishes(self, event: Event, ctx: dict) -> "OrderedDict[str, list[dict]]":
        tools_by_dish = self.calc.serving_tools_for_document(event)
        selections = self.calc._selection_map(event.id, "serving")
        addons: dict[int, list[str]] = {}
        order_quantities: dict[int, Any] = {}
        for row in ctx["summary"].product_requirements:
            details = _get(row, "details") or {}
            dish_id = details.get("dish_id")
            if dish_id and details.get("order_quantity"):
                order_quantities[dish_id] = _get(row, "quantity")  # sweet table: the dish itself, not an add-on
            elif dish_id:
                addons.setdefault(dish_id, []).append(f"{_get(row, 'name')} {_fmt(_get(row, 'quantity'))} {_get(row, 'unit') or ''}".strip())
        rows = []
        for ed in event.dishes:
            dish = ed.dish or self.db.get(Dish, ed.dish_id)
            if not dish:
                continue
            order, category, sub_meal = self._category(ed)
            mode = None
            try:
                chosen = selections.get(("dish", ed.id)) or selections.get(("dish_id", ed.dish_id))
                serving_set = self.calc._resolve_serving_set(event, ed.dish_id, chosen, ed)
                mode = serving_set.serving_mode if serving_set else None
            except Exception:
                serving_set = None
            mode = ed.serving_mode or mode
            tools = [t for t in tools_by_dish.get(ed.id, []) if t.get("name")]
            if not tools and not serving_set:
                tools = [{"name": sd.name or (sd.tool.name if getattr(sd, "tool", None) else ""), "quantity": sd.quantity} for sd in dish.serving_dishes]
            vessels = [f"{t['name']} ×{_fmt(t['quantity'])}" for t in tools if t.get("name") and not _is_waiter_cutlery(t["name"])]
            cutlery = [f"{t['name']} ×{_fmt(t['quantity'])}" for t in tools if t.get("name") and _is_waiter_cutlery(t["name"])]
            serving_size = dish.serving_size or 1
            # Only the vessel/utensil fallback is taken from the workbook guide. Its "contents" line
            # was guessed from words in the dish name and printed wrong text (e.g. croutons for a
            # tomato soup), so the waiter sees only what was typed on the dish itself.
            _contents, workbook_serving = self._workbook_line(dish.name, mode, bool(event.is_real_dishes))
            flags = [label for flag, label in ((ed.is_gift, "מתנה"), (ed.is_upgrade, "שדרוג")) if flag]
            rows.append({
                "order": order, "category": f"{sub_meal} – {category}" if sub_meal else category,
                "name": dish.name + (f" ({', '.join(flags)})" if flags else ""),
                "quantity": f"{_fmt(order_quantities[dish.id])} יחידות" if dish.id in order_quantities else f"{_fmt(ed.quantity)} יחידות" + (f"\n(יחידה = {_fmt(serving_size)} סועדים)" if serving_size != 1 else ""),
                "mode": {"personal": "אישי", "central": "מרכזי"}.get(mode or "", ""),
                # No tool linked at all: fall back to the workbook's vessel + utensil text.
                "vessels": "\n".join(vessels) or ("" if tools else workbook_serving), "cutlery": "\n".join(cutlery),
                "instructions": "\n".join(p for p in [dish.serving_description, dish.waiter_notes] if p),
                "addons": "\n".join(addons.get(dish.id, [])),
                "notes": ed.notes or "",
            })
        grouped: "OrderedDict[str, list[dict]]" = OrderedDict()
        for row in sorted(rows, key=lambda r: (r["order"], r["name"])):
            grouped.setdefault(row["category"], []).append(row)
        return grouped

    @staticmethod
    def _workbook_line(dish_name: str, mode: str | None, real: bool = False) -> tuple[str, str]:
        """(contents line, serving vessel + utensil) from the workbook guide; empty when unknown."""
        guide = workbook_serving_guide(dish_name, real)
        if not guide:
            return "", ""
        contents, central, personal = guide
        if mode == "personal" and personal:
            serving = f"אישי: {personal}"
        elif mode == "central" or not personal:
            serving = f"מרכזי: {central}"
        else:
            serving = f"אישי: {personal}\nמרכזי: {central}"
        return (f"הרכב: {contents}" if contents else ""), serving

    def _reqs(self, ctx, kind: str, sources: tuple[str, ...] = ()) -> list:
        rows = ctx["summary"].tool_requirements if kind == "tool" else ctx["summary"].product_requirements
        if not sources:
            return list(rows)

        def wanted(source) -> bool:
            return any(str(source or "").startswith(s) for s in sources)

        picked = []
        for row in rows:
            # One tool can serve several purposes (a plate for the setting and for serving a dish). The
            # calculation adds them up for stock; a document shows each part under its own heading (item 26).
            parts = (_get(row, "details") or {}).get("contributions") or []
            if kind == "tool" and parts:
                quantity = sum(float(part.get("quantity") or 0) for part in parts if wanted(part.get("source_type")))
                if quantity > 0:
                    picked.append({"name": _get(row, "name"), "quantity": quantity, "unit": _get(row, "unit"),
                                   "details": _get(row, "details")})
            elif wanted(_get(row, "source_type")):
                picked.append(row)
        return picked

    @staticmethod
    def _row(req) -> tuple[str, str, str]:
        return _get(req, "name") or "", _fmt(_get(req, "quantity")), _get(req, "unit") or "יחידות"

    def _spare_rows(self, event: Event, ctx: dict) -> list[tuple[str, str, str]]:
        spare = [self._row(r) for r in self._reqs(ctx, "tool", ("tray_spare",))]
        if spare:  # tray menu: counted by its own set (user 2026-12-27)
            return spare
        if ctx["is_sweet"]:
            extra = max(0, (event.guest_count or 0) - ctx["places"])
            rows = [(f"{name} (פשוטים) – לכל מנה מעבר לעריכה", _fmt(extra), "יחידות") for name in ("צלחות", "מזלגות", "כוסות")]
            rows += [("מפיות פשוטות – ספייר", "1", "חבילה"), ("מזלגות – ספייר", "1", "חבילה"),
                     ("סכינים – ספייר", "1", "חבילה"), ("כפות – ספייר", "1", "חבילה")]
            return rows
        return [(f"{name} (פשוטים) – ספייר", "1", "מכל סוג") for name in ("צלחות", "מפיות", "מזלגות", "סכינים", "כוסות")]

    def _waiter_tools(self, event: Event, ctx: dict) -> tuple[list, list]:
        names = " ".join((ed.dish.name if ed.dish else "") for ed in event.dishes).replace("'", "").replace("׳", "")
        per_event = list(PER_EVENT_WAITER_TOOLS)
        if any(token in names for token in ("צולנט", "חמין")):
            per_event.append("כף לצ'ולנט")
        if "מרק" in names:
            per_event.append("מצקת למרק")
        per_waiter = list(PER_WAITER_TOOLS)
        kosher = (ctx["template"].kosher_type if ctx["template"] else "") or ""
        # Only when a schnitzel or fish dish is actually served.
        if kosher in ("בשרי", "חלבי") and any(t in names for t in ("שניצל", "דג", "סלמון", "סלומון", "אמנון", "מושט")):
            per_waiter.append(f"מגש נירוסטה לחלוקת שניצל/דג (אירוע {kosher})")
        return [(n, "1", "") for n in per_event], [(n, _fmt(ctx["waiters"]), f"1 לכל מלצר × {ctx['waiters']}") for n in per_waiter]

    # ── documents ─────────────────────────────────────────────────────
    def _seating(self, event: Event) -> list:
        sides = [s for s in (event.seating_sides or []) if s.get("side") or s.get("places")]
        if not sides:
            return [B.paragraph("לא הוזנה חלוקת מקומות לפי צד.", "small")]
        rows = [(s.get("side"), _fmt(s.get("places")), s.get("arrangement")) for s in sides]
        total = sum(float(s.get("places") or 0) for s in sides)
        if len(sides) > 1 and total:
            rows.append(('סה"כ', _fmt(total), ""))
        return [B.table(["צד", "מקומות", "צורת סידור (מזרח / מרובע / ארוכים...)"], rows, [5, 3, 8])]

    def serving_instructions_pdf(self, event: Event, all_meals: bool = False) -> BytesIO:
        meals = self.meals(event) if all_meals else [event]
        f = []
        for index, meal in enumerate(meals):
            f += self._meal_break(meal, index, len(meals)) + self._serving_flowables(meal)
        f.append(B.paragraph("בהצלחה!", "label"))
        return B.build(f, footer_text=f"{meals[0].name} – הוראות הגשה", plain=self.plain)

    def _setting_text(self, event: Event, ctx: dict) -> str:
        """The menu's own table setting when it was edited there; otherwise the caterer's standard text."""
        template = ctx["template"]
        if template and template.is_tray_menu:
            return "תפריט מגשים: לא עורכים שולחן ללקוח."
        kind = self.settings_sets.for_menu(template, group_for(False, event.is_real_dishes)) if template else None
        items = self.settings_sets.rows(kind) if kind else []
        if not kind or (kind.is_default and not items):
            return SETTING_SWEET if ctx["is_sweet"] else SETTING_REGULAR
        def text(basis: str) -> str:
            return " + ".join(item["name"] if float(item.get("quantity") or 0) == 1 else f"{_fmt(item.get('quantity'))} {item['name']}"
                              for item in items if float(item.get("quantity") or 0) > 0
                              and (item.get("quantity_basis") or "place_setting") == basis)
        lines = [f"{label}: {text(basis)}" for basis, label in (("place_setting", "לכל מקום"), ("serving_group", "לכל 8 מקומות")) if text(basis)]
        return "; ".join(lines) or "בתפריט הזה לא הוגדרו כלי עריכה."

    def _serving_flowables(self, event: Event) -> list:
        ctx = self._context(event)
        f = B.title("הוראות הגשה ועריכה", self.display_name(event))
        f += [B.section("פרטי האירוע והאולם"), B.gap(4), B.info_grid(self._header_pairs(event, ctx)), B.gap()]
        f += [B.section("חלוקת מקומות בכל צד"), B.gap(4), *self._seating(event), B.gap()]
        setting = [B.section("הוראות עריכה"), B.gap(4),
                   B.paragraph(self._setting_text(event, ctx)),
                   B.paragraph(SETTING_EXTRA, "note"), B.paragraph(SETTING_TABLES, "small"), B.paragraph(CENTRAL_RULE, "small"),
                   B.paragraph(WORKBOOK_HAMOTZI, "small")]
        setting_tools = self._reqs(ctx, "tool", ("table_setting", "event_tool_set"))
        if setting_tools:
            setting.append(B.table(["כלי עריכת השולחן", "כמות", "יחידה"], [self._row(r) for r in setting_tools], [9, 3, 3]))
            setting.append(B.paragraph("כלי ההגשה של המנות רשומים ליד כל מנה ואינם כלולים כאן.", "small"))
        f += [*setting, B.gap()]
        for category, rows in self.dishes(event, ctx).items():
            f += [*B.titled(category, B.table(
                ["מנה והוראות הגשה", "כמות", "הגשה", "כלי הגשה", "סכו\"ם", "תוספות", "הערות"],
                [(B.rtl(r["name"], B.styles()["label"], 140) if not r["instructions"] else
                  [B.rtl(r["name"], B.styles()["label"], 140), B.rtl(r["instructions"], B.styles()["small"], 140)],
                  r["quantity"], r["mode"], r["vessels"], r["cutlery"], r["addons"], r["notes"]) for r in rows],
                [5.2, 1.9, 1.3, 3, 2.4, 2.6, 2.2], small_cols=(1, 5, 6))), B.gap()]
        f += self._accompanying(event, ctx)
        if event.notes:
            f += [B.section("הערות מיוחדות לאירוע"), B.gap(4), B.paragraph(event.notes), B.gap()]
        return f

    # ── several meals, one delivery (item 13) ─────────────────────────
    def meals(self, event: Event) -> list[Event]:
        """Every meal of the event in time order, without cancelled ones; the event itself when it has one."""
        root = event
        if event.parent_event_id:
            root = self.db.query(Event).filter(Event.id == event.parent_event_id, Event.is_deleted == False).first() or event  # noqa: E712
        rows = [root, *self.db.query(Event).filter(Event.parent_event_id == root.id, Event.is_deleted == False)]  # noqa: E712
        rows = [m for m in rows if getattr(m.status, "value", m.status) != EventStatus.CANCELLED.value]
        return sorted(rows, key=lambda m: (stock_timing.event_start(m) or m.date, m.id)) or [event]

    def _meal_label(self, meal: Event) -> str:
        when = " ".join(p for p in [meal.date.strftime("%d/%m/%Y") if meal.date else "", meal.event_time or ""] if p)
        return " · ".join(p for p in [meal.menu_type, when, f"{meal.guest_count} סועדים"] if p)

    def _meal_break(self, meal: Event, index: int, total: int) -> list:
        """Each meal starts on its own page under its own heading."""
        if total < 2:
            return []
        out = [B.new_page()] if index else []
        return out + [B.section(f"סעודה {index + 1} מתוך {total}: {self._meal_label(meal)}"), B.gap()]

    def _shared_tools(self, meals: list[Event]) -> list:
        """Real tools used in more than one meal. Whether they are washed in between is the caterer's
        call, so both amounts are printed instead of choosing one."""
        needed: "OrderedDict[tuple, dict]" = OrderedDict()
        for index, meal in enumerate(meals):
            for req in self.calc.summarize(meal).tool_requirements:
                if not _get(req, "is_reusable"):
                    continue
                row = needed.setdefault((_get(req, "tool_id"), _get(req, "name")), {"name": _get(req, "name"), "by_meal": {}})
                row["by_meal"][index] = row["by_meal"].get(index, 0) + float(_get(req, "quantity") or 0)
        rows = [(row["name"], " + ".join(_fmt(q) for q in row["by_meal"].values()),
                 _fmt(sum(row["by_meal"].values())), _fmt(max(row["by_meal"].values())))
                for row in needed.values() if len(row["by_meal"]) > 1]
        if not rows:
            return []
        return [B.section("כלים אמיתיים שמשמשים ביותר מסעודה אחת"), B.gap(3),
                B.paragraph("הכמויות מופיעות גם ברשימה של כל סעודה. אם שוטפים בין הסעודות מספיקה הכמות "
                            "בעמודה האחרונה; אם לא, לארוז את הסכום.", "small"),
                B.table(["כלי", "לפי סעודה", "סכום (בלי שטיפה)", "מספיק עם שטיפה"], rows, [7, 3.5, 3, 3]), B.gap()]

    def _accompanying(self, event: Event, ctx: dict) -> list:
        products = [self._row(r) for r in self._reqs(ctx, "product") if not (_get(r, "details") or {}).get("dish_id")]
        cloths = [self._row(r) for r in self._reqs(ctx, "tool", ("tablecloths",)) if _get(r, "quantity")]
        rows = [(n, q, u) for n, q, u in cloths + products]
        if not rows:
            return []
        return [*B.titled("מוצרים נלווים לאירוע (מפות, שתייה, לחמניות וכו')", B.table(["פריט", "כמות", "יחידה"], rows, [9, 3, 3])), B.gap()]

    def packing_list_pdf(self, event: Event, all_meals: bool = False) -> BytesIO:
        meals = self.meals(event) if all_meals else [event]
        f = self._shared_tools(meals) if len(meals) > 1 else []
        for index, meal in enumerate(meals):
            f += self._meal_break(meal, index, len(meals)) + self._packing_flowables(meal)
        return B.build(f, footer_text=f"{meals[0].name} – רשימת אריזה", plain=self.plain)

    def _packing_flowables(self, event: Event) -> list:
        ctx = self._context(event)
        f = B.title("רשימת אריזה", self.display_name(event))
        f += [B.info_grid(self._header_pairs(event, ctx)), B.gap()]

        def part(title: str, rows: list, headers=("פריט", "כמות", "יחידה / הערה")):
            if rows:
                f.extend([*B.titled(title, B.table(list(headers), rows, [8.5, 3, 4], checkbox=True, checkbox_label="נארז")), B.gap()])

        food = []
        for category, rows in self.dishes(event, ctx).items():
            food += [(r["name"] if category == "מנות נוספות" else f"{r['name']} – {category}", r["quantity"], r["addons"].replace("\n", ", ")) for r in rows]
        part("אוכל", food, ("מנה", "כמות", "תוספות למנה"))
        part("שתייה, לחמניות ומוצרים נלווים",
             [self._row(r) for r in self._reqs(ctx, "product") if not (_get(r, "details") or {}).get("dish_id")])
        cloths = [self._row(r) for r in self._reqs(ctx, "tool", ("tablecloths",)) if _get(r, "quantity")]
        is_tray = bool(ctx["template"] and ctx["template"].is_tray_menu)
        part("מפות" if is_tray else "מפות (סך הכל לפי מנות ÷ 8 + ספייר; חלוקה למלבן/מרובע לפי הסימון באירוע)", cloths)
        part("כלי עריכה", [self._row(r) for r in self._reqs(ctx, "tool", ("table_setting", "event_tool_set"))])
        part("כלים מרכזיים וכלי הגשה (לפי המנות שנבחרו)", [self._row(r) for r in self._reqs(ctx, "tool", ("serving", "tray_packaging"))])
        part("ספייר – אריזה פשוטה", self._spare_rows(event, ctx))
        per_event, per_waiter = self._waiter_tools(event, ctx)
        part("כלי מלצר – 1 לאירוע", per_event)
        part("כלי מלצר – לכל מלצר", per_waiter)
        part("תוספות", [(n, "", "לפי הצורך") for n in EXTRAS])
        part("פריטים שהוספו ידנית", [self._row(r) for r in self._reqs(ctx, "tool", ("manual",))])
        return f

    def _driver_text(self, event: Event, key: str) -> list:
        """Caterer text block: this event's copy, else the Settings default, else the built-in text."""
        return B.rich(DocumentTextService(self.db).resolve(key, event.id))

    def delivery_sheet_pdf(self, event: Event) -> BytesIO:
        """Order follows the caterer's driver instructions (user 2026-11-30)."""
        ctx = self._context(event)
        f = B.title("דף הוראות למוביל – הלוך", self.display_name(event))
        f += [B.block(B.section(driver_title("driver_before")), B.gap(3), *self._driver_text(event, "driver_before")), B.gap()]
        f += [B.section("פרטי האירוע ואנשי קשר"), B.gap(4), B.info_grid(self._header_pairs(event, ctx, driver=True)), B.gap()]
        # User 2026-12-07: the box calculation was removed; the driver only writes the counted total.
        f += [B.paragraph("סה\"כ ארגזים שנספרו בפועל: ____________"), B.gap()]
        f += [B.section("גישה ופריקה"), B.gap(4), B.info_grid([
            ("חניה קרובה", _yes(event.has_nearby_parking)), ("כניסה אחורית", _yes(event.has_back_entrance)),
            ("דרוש עגלות", _yes(event.requires_carts)), ("מעלית", _yes(event.has_elevator)),
            ("הערות גישה", event.access_notes),
            ("סוג כלים", event.dishware_type or ("כלים אמיתיים" if event.is_real_dishes else "חד פעמי")),
            ("מיקום הפריקה והנחת הציוד", event.equipment_dropoff_location),
        ]), B.gap()]
        extra_texts = [(label, t) for label, t in (
            ("תכולת המשלוח ומוצרים נלווים", getattr(event, "delivery_contents_notes", None)),
            ("פריטים להוצאה ברגע האחרון", getattr(event, "last_minute_items", None)),
            ("הערות מיוחדות", getattr(event, "delivery_special_notes", None))) if t]
        if extra_texts:
            f += [B.section("הערות למשלוח"), B.gap(3), *[B.paragraph(f"{label}: {t}") for label, t in extra_texts], B.gap()]
        f += [B.section("הוראות הובלה"), B.gap(4)]
        for key in DRIVER_STAGE_KEYS:
            body = self._driver_text(event, key)
            if body:
                f += [B.block(B.paragraph(driver_title(key), "label"), *body), B.gap(4)]
        notes = [link.template.note for link in self.db.query(EventDeliveryNote).filter(EventDeliveryNote.event_id == event.id) if link.template]
        special = [label for flag, label in (
            (getattr(event, "check_refrigerator", False), "לבדוק מקרר"), (getattr(event, "check_freezer", False), "לבדוק מקפיא"), (getattr(event, "check_hot_plate", False), "לבדוק פלטה"),
            (getattr(event, "connect_gas", False), "לחבר גז"), (getattr(event, "put_in_refrigerator", False), "להכניס למקרר"), (getattr(event, "put_in_freezer", False), "להכניס למקפיא"),
            (getattr(event, "put_on_hot_plate", False), "להניח על הפלטה"), (getattr(event, "count_boxes", False), "לספור ארגזים"), (getattr(event, "check_drinks", False), "לבדוק שתייה"),
            (getattr(event, "check_rolls", False), "לבדוק לחמניות")) if flag]
        if special or notes:
            f += [B.block(B.section("בדיקות מיוחדות לאירוע הזה"), B.gap(3), B.checklist(special + notes)), B.gap()]
        f += [B.section("אישור מסירה"), B.gap(4), B.paragraph("שם המאשר במקום: ____________________   שעת מסירה: __________"),
              B.paragraph("המוביל הודיע לבעלי הקייטרינג שהמשלוח נמסר: כן / לא")]
        return B.build(f, footer_text=f"{event.name} – מוביל הלוך", plain=self.plain)

    def return_sheet_pdf(self, event: Event) -> BytesIO:
        ctx = self._context(event)
        f = B.title("דף למוביל – חזור", self.display_name(event))
        f += [B.info_grid(self._header_pairs(event, ctx, driver=True)[:9]), B.gap()]
        reusable = [self._row(r) for r in self._reqs(ctx, "tool")
                    if _get(r, "is_reusable")]
        per_event, per_waiter = self._waiter_tools(event, ctx)
        rows = [(n, q, u, "") for n, q, u in reusable + per_event + per_waiter]
        rows += [(name, "", "", "") for name in driver_lines(self.db, "driver_return_fixed")]
        f += [B.section("פריטים שאמורים לחזור לקייטרינג"), B.gap(3),
              B.table(["פריט", "יצא", "יחידה", "חזר בפועל"], rows, [8, 2, 3, 3]), B.gap()]
        f += [B.block(B.section(driver_title("driver_return")), B.gap(3), *self._driver_text(event, "driver_return")), B.gap()]
        f += [B.paragraph("חסר / הערות: ______________________________________________"),
              B.paragraph("שם המוביל: ________________   שעת החזרה: __________")]
        return B.build(f, footer_text=f"{event.name} – מוביל חזור", plain=self.plain)
