"""Printed event documents, each as PDF or Word and with or without the letterhead: waiter sheet, packing list,
driver out/return sheets, event summary, shopping list (also Excel).

Business source: docs/catering-todo/sources/caterer-document-instructions-2026-11.md, the workbook tool
sheets ("חישוב כלים") and the caterer's mails. All quantities come from EventCalculationService —
documents never recompute business formulas, they only arrange the calculated rows.
"""
from __future__ import annotations

import math
from collections import OrderedDict
from datetime import timedelta
from io import BytesIO
from typing import Any

from sqlalchemy.orm import Session

from app.models.dish import Dish
from app.models.event import Event, EventDeliveryNote
from app.models.menu import MenuCategory, MenuSubMeal
from app.models.product import Product
from app.core.enums import EventStatus
from app.services.cost_rules import product_unit_price
from app.services import product_categories, stock_timing
from app.services.event_calculation_service import EventCalculationService
from app.core.driver_instructions import DRIVER_STAGE_KEYS, driver_lines, driver_title
from app.services.document_text_service import DocumentTextService
from app.services.table_setting_rules import group_for
from app.services.table_setting_service import TableSettingService
from app.core.waiter_instructions import WAITER_SETTING_KEYS, WAITER_TEXT_SECTIONS
from app.utils import branded_pdf
from app.utils.errors import AppException
from app.utils.pdf_generator import _is_waiter_cutlery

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
CENTRAL_RULE = "כלים מרכזיים: כלי אחד לכל שולחן ערוך"
HAMOTZI_VESSELS = {"rolls": "קערה", "workbook_crackers": "קסרול שקוף"}
BLANK = "_" * 14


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
    def __init__(self, db: Session, plain: bool = False, output: str = "pdf"):
        self.db = db
        self.plain = plain  # ink-saving print: no coloured background
        self.B = self._writer(output)
        self.calc = EventCalculationService(db)
        self.settings_sets = TableSettingService(db)

    @staticmethod
    def _writer(output: str):
        """The module that draws the blocks; both have the same functions."""
        if output != "docx":
            return branded_pdf
        try:
            from app.utils import word_doc
        except ImportError:
            raise AppException(503, "חסר רכיב ליצירת קבצי Word. יש להריץ התקנה: pip install -r requirements.txt")
        return word_doc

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
            ("סימון ביום", self._day_label(event)),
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

    def _day_label(self, event: Event) -> str | None:
        """Which event of the day it is, when there is more than one."""
        if not event.date:
            return None
        start = event.date.replace(hour=0, minute=0, second=0, microsecond=0)
        same_day = self.db.query(Event).filter(Event.is_deleted == False, Event.date >= start,  # noqa: E712
                                               Event.date < start + timedelta(days=1)).count()
        return f"אירוע #{event.day_sequence_number or 1}" if same_day > 1 else None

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
        for row in ctx["summary"].product_requirements:
            details = _get(row, "details") or {}
            dish_id = details.get("dish_id")
            if dish_id and not details.get("order_quantity"):  # an order quantity is the dish itself, not an add-on
                addons.setdefault(dish_id, []).append(f"{_get(row, 'name')} {_fmt(_get(row, 'quantity'))} {_get(row, 'unit') or ''}".strip())
        dish_orders = self.calc.dish_orders(event)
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
            if not tools:
                workbook_serving, workbook_cutlery = self._split_cutlery(workbook_serving)
                cutlery = cutlery or workbook_cutlery
            flags = [label for flag, label in ((ed.is_gift, "מתנה"), (ed.is_upgrade, "שדרוג")) if flag]
            rows.append({
                "order": order, "category": f"{sub_meal} – {category}" if sub_meal else category,
                "name": dish.name + (f" ({', '.join(flags)})" if flags else ""),
                "quantity": f"{_fmt(dish_orders[ed.id]['quantity'])} יחידות" if ed.id in dish_orders else f"{_fmt(ed.quantity)} יחידות" + (f"\n(יחידה = {_fmt(serving_size)} סועדים)" if serving_size != 1 else ""),
                "mode": {"personal": "אישי", "central": "מרכזי"}.get(mode or "", ""),
                # No tool linked at all: fall back to the workbook's vessel + utensil text.
                "vessels": "\n".join(vessels) or ("" if tools else workbook_serving), "cutlery": "\n".join(cutlery),
                "instructions": "\n".join(p for p in [dish.serving_description, dish.waiter_notes] if p),
                "addons": "\n".join(addons.get(dish.id, [])),
                "notes": ed.notes or "",
                "is_gift": bool(ed.is_gift),
            })
        grouped: "OrderedDict[str, list[dict]]" = OrderedDict()
        for row in sorted(rows, key=lambda r: (r["order"], r["name"])):
            grouped.setdefault(row["category"], []).append(row)
        return grouped

    @staticmethod
    def _split_cutlery(serving: str) -> tuple[str, list[str]]:
        """"קערה + כף" -> ("קערה", ["כף"]): the two have their own columns on the waiter sheet."""
        vessels, cutlery = [], []
        for line in filter(None, serving.split("\n")):
            mode, _, parts = line.partition(": ")
            groups = parts.split(" + ")
            own = [part for part in groups if _is_waiter_cutlery(part)]
            vessels.append(f"{mode}: " + " + ".join(part for part in groups if part not in own))
            cutlery += [f"{mode}: {part}" for part in own]
        return "\n".join(vessels), cutlery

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
        rows = [row for row in rows if (_get(row, "quantity") or 0) > 0]  # 0 typed in the event = not needed
        if not sources:
            return rows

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
        return self._fixed(ctx, "spare")

    @staticmethod
    def _fixed(ctx: dict, group: str) -> list[tuple[str, str, str]]:
        """The "פריטים קבועים" of Settings, counted for this event (user 2026-12-27)."""
        return [(row.name, _fmt(row.quantity), " · ".join(p for p in (row.unit, row.notes) if p))
                for row in ctx["summary"].fixed_items if row.group == group]

    def _waiter_tools(self, event: Event, ctx: dict) -> tuple[list, list]:
        return self._fixed(ctx, "waiter_event"), self._fixed(ctx, "waiter_each")

    # ── documents ─────────────────────────────────────────────────────
    def _seating(self, event: Event) -> list:
        sides = [s for s in (event.seating_sides or []) if s.get("side") or s.get("places")]
        if not sides:
            return [self.B.paragraph("לא הוזנה חלוקת מקומות לפי צד.", "small")]
        rows = [(s.get("side"), _fmt(s.get("places")), s.get("arrangement")) for s in sides]
        total = sum(float(s.get("places") or 0) for s in sides)
        if len(sides) > 1 and total:
            rows.append(('סה"כ', _fmt(total), ""))
        return [self.B.table(["צד", "מקומות", "צורת סידור (מזרח / מרובע / ארוכים...)"], rows, [5, 3, 8])]

    def serving_instructions(self, event: Event, all_meals: bool = False, procedures: bool = True) -> BytesIO:
        B = self.B
        meals = self.meals(event) if all_meals else [event]
        f = []
        for index, meal in enumerate(meals):
            f += self._meal_break(meal, index, len(meals)) + self._serving_flowables(meal)
        if procedures:
            f += self._procedures(event)
        f.append(B.paragraph("בהצלחה!", "label"))
        return B.build(f, footer_text=f"{meals[0].name} – דף למלצר", plain=self.plain)

    def _procedures(self, event: Event) -> list:
        """The caterer's fixed working rules (Settings), on their own page."""
        B = self.B
        texts = DocumentTextService(self.db)
        f = []
        for key, (heading, _html) in WAITER_TEXT_SECTIONS.items():
            body = B.rich(texts.resolve(key, event.id)) if key not in WAITER_SETTING_KEYS else []
            if body:
                f += [B.block(B.paragraph(heading, "label"), *body), B.gap(4)]
        return [B.new_page(), B.section("נהלי עבודה למלצר"), B.gap(4), *f] if f else []

    def _setting_text(self, event: Event, ctx: dict) -> str | None:
        """The menu's own table setting when it was edited there; None = the standard text of Settings."""
        template = ctx["template"]
        if template and template.is_tray_menu:
            return "תפריט מגשים: לא עורכים שולחן ללקוח."
        kind = self.settings_sets.for_menu(template, group_for(False, event.is_real_dishes)) if template else None
        items = self.settings_sets.rows(kind) if kind else []
        if not kind or (kind.is_default and not items):
            return None

        def text(basis: str) -> str:
            return " + ".join(item["name"] if float(item.get("quantity") or 0) == 1 else f"{_fmt(item.get('quantity'))} {item['name']}"
                              for item in items if float(item.get("quantity") or 0) > 0
                              and (item.get("quantity_basis") or "place_setting") == basis)
        lines = [f"{label}: {text(basis)}" for basis, label in (("place_setting", "לכל מקום"), ("serving_group", "לכל שולחן")) if text(basis)]
        return "; ".join(lines) or "בתפריט הזה לא הוגדרו כלי עריכה."

    def _serving_flowables(self, event: Event) -> list:
        """The caterer's own layout (his "תפריט למלצר" of 2.7.2026): cutlery | vessel | dish, from the table
        setting down to the dessert, with the assembly instruction inside the dish."""
        B = self.B
        ctx = self._context(event)
        f = B.title("דף למלצר", self.display_name(event))
        f += [B.section("פרטי האירוע והאולם"), B.gap(4), B.info_grid(self._header_pairs(event, ctx)), B.gap()]
        f += self._event_notes(event)
        f += [B.section("חלוקת מקומות בכל צד"), B.gap(4), *self._seating(event), B.gap()]
        groups = [("עריכה", [self._setting_row(event, ctx)])]
        bread = [("", HAMOTZI_VESSELS.get(_get(r, "source_type"), ""), B.cell(self._row(r)[0], (f"{self._row(r)[1]} {self._row(r)[2]}", "cell")))
                 for r in self._reqs(ctx, "product", tuple(HAMOTZI_VESSELS))]
        if bread:
            groups.append(("המוציא", bread))
        for category, rows in self.dishes(event, ctx).items():
            groups.append((category, [(r["cutlery"], r["vessels"], self._dish_cell(r)) for r in rows]))
        f += [*B.titled("תפריט, כלים והוראות הגשה", B.grouped_table(['סכו"ם', "כלי", "מנה והוראות"], groups, [3.6, 4.6, 9])), B.gap()]
        f += self._setting_notes(event, ctx)
        f += self._cloths(ctx)
        f += self._accompanying(event, ctx)
        per_event, per_waiter = self._waiter_tools(event, ctx)
        tools = [(n, q, u or "לאירוע") for n, q, u in per_event] + [(n, q, " · ".join(p for p in (u, "לכל המלצרים יחד") if p)) for n, q, u in per_waiter]
        f += [*B.titled("כלי עבודה למלצר", B.table(["פריט", "כמות", "הערה"], tools + [(B.gap(16), "", "")] * 2, [8.5, 3, 4],
                                                   checkbox=True, checkbox_label="יש")), B.gap()]
        f += [B.block(B.section("שינויים בהוראות ותוספות בכתב יד"), *[B.write_line(24) for _ in range(5)]), B.gap()]
        return f

    def _setting_row(self, event: Event, ctx: dict) -> tuple:
        B = self.B
        tools = [self._row(r) for r in self._reqs(ctx, "tool", ("table_setting", "event_tool_set"))]
        lines = {kind: "\n".join(f"{name} ×{quantity}" for name, quantity, _ in tools if _is_waiter_cutlery(name) == kind) for kind in (True, False)}
        text = self._setting_text(event, ctx)
        if ctx["template"] and ctx["template"].is_tray_menu:
            return lines[True], lines[False], text
        heading = f"{_fmt(ctx['places'])} מקומות ערוכים, {_fmt(ctx['tables'])} שולחנות"
        if text:
            return lines[True], lines[False], B.cell(heading, (text, "cell"))
        key = "waiter_setting_sweet" if ctx["is_sweet"] else "waiter_setting_regular"
        return lines[True], lines[False], [*B.cell(heading), *B.rich(DocumentTextService(self.db).resolve(key, event.id), "cell")]

    def _dish_cell(self, row: dict) -> list:
        amount = " · ".join(p for p in (row["quantity"].replace("\n", " "), row["mode"] and f"הגשה: {row['mode']}") if p)
        return self.B.cell(
            row["name"], ("★ מתנה ללקוח" if row["is_gift"] else "", "note"), (amount, "cell"),
            (row["addons"] and "תוספות: " + row["addons"].replace("\n", ", "), "cell"), (row["instructions"], "cell"),
            (row["notes"] and f"הערה: {row['notes']}", "note"))

    def _setting_notes(self, event: Event, ctx: dict) -> list:
        B = self.B
        if ctx["template"] and ctx["template"].is_tray_menu:
            return []
        f = [B.section("הוראות עריכה"), B.gap(4), *B.rich(DocumentTextService(self.db).resolve("waiter_setting_notes", event.id))]
        return f + self._setting_note(event, ctx) + [B.paragraph(CENTRAL_RULE), B.gap()]

    def _setting_note(self, event: Event, ctx: dict) -> list:
        """How many places are set, when it is not simply one for every guest, and whether it was charged."""
        lines = []
        guests = event.guest_count or 0
        if guests and ctx["places"] < guests:
            lines.append(f"עורכים {_fmt(ctx['places'])} מקומות מתוך {guests} סועדים. לשאר מגישים צלחות מהסוג הפשוט.")
        charge = self.calc.setting_charge(event)
        if charge:
            lines.append(f"הלקוח הזמין {charge['label']}.")
        return [self.B.paragraph(line, "note") for line in lines]

    def _event_notes(self, event: Event) -> list:
        B = self.B
        return [B.section("הערות מיוחדות לאירוע"), B.gap(4), B.paragraph(event.notes), B.gap()] if event.notes else []

    def _cloths(self, ctx: dict) -> list:
        """Both kinds are always printed, so a 0 is a decision and not a missing row (user 2026-12-27)."""
        B = self.B
        rows = [(_get(r, "name"), _fmt(_get(r, "quantity")) if _get(r, "is_reusable") else "0",
                 "0" if _get(r, "is_reusable") else _fmt(_get(r, "quantity"))) for r in self._cloth_reqs(ctx)]
        return [*B.titled("מפות", B.table(["מפות", "אמיתיות (בד)", "חד פעמיות"], rows or [("מפות", "0", "0")], [7, 4, 4],
                                          checkbox=True)), B.gap()]

    @staticmethod
    def _cloth_reqs(ctx: dict) -> list:
        return [r for r in ctx["summary"].tool_requirements if _get(r, "source_type") == "tablecloths" and (_get(r, "quantity") or 0) > 0]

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
        out = [self.B.new_page()] if index else []
        return out + [self.B.section(f"סעודה {index + 1} מתוך {total}: {self._meal_label(meal)}"), self.B.gap()]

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
        B = self.B
        return [B.section("כלים אמיתיים שמשמשים ביותר מסעודה אחת"), B.gap(3),
                B.paragraph("הכמויות מופיעות גם ברשימה של כל סעודה. אם שוטפים בין הסעודות מספיקה הכמות "
                            "בעמודה האחרונה; אם לא, לארוז את הסכום.", "small"),
                B.table(["כלי", "לפי סעודה", "סכום (בלי שטיפה)", "מספיק עם שטיפה"], rows, [7, 3.5, 3, 3]), B.gap()]

    def _accompanying(self, event: Event, ctx: dict) -> list:
        rows = [self._row(r) for r in self._reqs(ctx, "product") if not (_get(r, "details") or {}).get("dish_id")
                and _get(r, "source_type") not in HAMOTZI_VESSELS]
        if not rows:
            return []
        B = self.B
        return [*B.titled("שתייה ומוצרים נלווים", B.table(["פריט", "כמות", "יחידה"], rows, [9, 3, 3], checkbox=True, checkbox_label="הגיע")), B.gap()]

    def packing_list(self, event: Event, all_meals: bool = False) -> BytesIO:
        meals = self.meals(event) if all_meals else [event]
        f = self._shared_tools(meals) if len(meals) > 1 else []
        for index, meal in enumerate(meals):
            f += self._meal_break(meal, index, len(meals)) + self._packing_flowables(meal)
        return self.B.build(f, footer_text=f"{meals[0].name} – רשימת אריזה", plain=self.plain)

    def _packing_flowables(self, event: Event) -> list:
        B = self.B
        ctx = self._context(event)
        f = B.title("רשימת אריזה", self.display_name(event))
        f += [B.info_grid(self._header_pairs(event, ctx)), B.gap(), *self._event_notes(event)]

        def part(title: str, rows: list, headers=("פריט", "כמות", "יחידה / הערה")):
            if rows:
                f.extend([*B.titled(title, B.table(list(headers), rows, [8.5, 3, 4], checkbox=True, checkbox_label="נארז")), B.gap()])

        food = []
        for category, rows in self.dishes(event, ctx).items():
            food += [(r["name"] if category == "מנות נוספות" else f"{r['name']} – {category}", r["quantity"], r["addons"].replace("\n", ", ")) for r in rows]
        part("אוכל", food, ("מנה", "כמות", "תוספות למנה"))
        part("שתייה, לחמניות ומוצרים נלווים",
             [self._row(r) for r in self._reqs(ctx, "product") if not (_get(r, "details") or {}).get("dish_id")
              and _get(r, "source_type") not in ("fixed_item", "extra_product")])
        f += self._cloths(ctx)
        part("כלי עריכה", [self._row(r) for r in self._reqs(ctx, "tool", ("table_setting", "event_tool_set"))])
        part("כלים מרכזיים וכלי הגשה (לפי המנות שנבחרו)", [self._row(r) for r in self._reqs(ctx, "tool", ("serving", "tray_packaging"))])
        part("ספייר – אריזה פשוטה", self._spare_rows(event, ctx))
        per_event, per_waiter = self._waiter_tools(event, ctx)
        part("כלי מלצר – 1 לאירוע", per_event)
        part("כלי מלצר – לכל מלצר", per_waiter)
        part("תוספות וציוד נלווה", self._fixed(ctx, "extras") + [self._row(r) for r in self._reqs(ctx, "product", ("extra_product",))])
        part("פריטים שהוספו ידנית", [self._row(r) for r in self._reqs(ctx, "tool", ("manual",))])
        f += [B.paragraph('סה"כ ארגזים שנארזו: ____________   שם האורז: ________________________'), B.gap()]
        return f

    def _driver_text(self, event: Event, key: str) -> list:
        """Caterer text block: this event's copy, else the Settings default, else the built-in text."""
        return self.B.rich(DocumentTextService(self.db).resolve(key, event.id))

    def delivery_sheet(self, event: Event, all_meals: bool = False) -> BytesIO:
        """Order follows the caterer's driver instructions (user 2026-11-30). One delivery for every meal
        of the event: the place and contacts are the event's, the contents are listed meal by meal."""
        B = self.B
        meals = [(meal, self._context(meal)) for meal in (self.meals(event) if all_meals else [event])]
        ctx = self._context(event)
        f = B.title("דף הוראות למוביל – הלוך", self.display_name(event))
        f += [B.block(B.section(driver_title("driver_before")), B.gap(3), *self._driver_text(event, "driver_before")), B.gap()]
        f += [B.section("פרטי האירוע ואנשי קשר"), B.gap(4), B.info_grid(self._header_pairs(event, ctx, driver=True)), B.gap()]
        # User 2026-12-07: the box calculation was removed; the driver only writes the counted total.
        f += [B.paragraph("סה\"כ ארגזים שנספרו בפועל: ____________"), B.gap()]
        gifts = [f"{r['name']}: {r['quantity']}" for meal, meal_ctx in meals for rows in self.dishes(meal, meal_ctx).values() for r in rows if r["is_gift"]]
        if gifts:
            f += [B.block(B.section("מתנה ללקוח: למסור ולציין שזו מתנה"), B.gap(3), B.checklist(gifts)), B.gap()]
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
        heading = [B.section("הוראות הובלה"), B.gap(4)]  # kept with the first stage
        for key in DRIVER_STAGE_KEYS:
            body = self._driver_text(event, key)
            if body:
                f += [B.block(*heading, B.paragraph(driver_title(key), "label"), *body), B.gap(4)]
                heading = []
        notes = [link.template.note for link in self.db.query(EventDeliveryNote).filter(EventDeliveryNote.event_id == event.id) if link.template]
        special = [label for flag, label in (
            (getattr(event, "check_refrigerator", False), "לבדוק מקרר"), (getattr(event, "check_freezer", False), "לבדוק מקפיא"), (getattr(event, "check_hot_plate", False), "לבדוק פלטה"),
            (getattr(event, "connect_gas", False), "לחבר גז"), (getattr(event, "put_in_refrigerator", False), "להכניס למקרר"), (getattr(event, "put_in_freezer", False), "להכניס למקפיא"),
            (getattr(event, "put_on_hot_plate", False), "להניח על הפלטה"), (getattr(event, "count_boxes", False), "לספור ארגזים"), (getattr(event, "check_drinks", False), "לבדוק שתייה"),
            (getattr(event, "check_rolls", False), "לבדוק לחמניות")) if flag]
        for meal, meal_ctx in meals:
            contents = [(r["name"], r["quantity"].split("\n")[0]) for rows in self.dishes(meal, meal_ctx).values() for r in rows]
            contents += [(name, f"{quantity} {unit}") for name, quantity, unit in (
                self._row(r) for r in self._cloth_reqs(meal_ctx) + [
                    r for r in self._reqs(meal_ctx, "product") if not (_get(r, "details") or {}).get("dish_id")])]
            if contents:
                heading = f"מה במשלוח: {self._meal_label(meal)}" if len(meals) > 1 else "מה במשלוח"
                f += [*B.titled(heading, B.info_grid(contents)), B.gap()]
        if special or notes:
            f += [B.block(B.section("בדיקות מיוחדות לאירוע הזה"), B.gap(3), B.checklist(special + notes)), B.gap()]
        f += [B.section("אישור מסירה"), B.gap(4), B.paragraph("שם המאשר במקום: ____________________   שעת מסירה: __________"),
              B.paragraph("המוביל הודיע לבעלי הקייטרינג שהמשלוח נמסר: כן / לא")]
        return B.build(f, footer_text=f"{event.name} – מוביל הלוך", plain=self.plain)

    def return_sheet(self, event: Event, all_meals: bool = False) -> BytesIO:
        B = self.B
        ctx = self._context(event)
        f = B.title("דף למוביל – חזור", self.display_name(event))
        f += [B.info_grid(self._header_pairs(event, ctx, driver=True)[:9]), B.gap()]
        meals = self.meals(event) if all_meals else [event]
        groups = []
        for meal in meals:
            meal_ctx = self._context(meal) if meal is not event else ctx
            rows = [self._row(r) for r in self._reqs(meal_ctx, "tool") if _get(r, "is_reusable")]
            per_event, per_waiter = self._waiter_tools(meal, meal_ctx)
            groups.append((self._meal_label(meal), [(n, q, u, "") for n, q, u in rows + per_event + per_waiter]))
        fixed = [(name, "", "", "") for name in driver_lines(self.db, "driver_return_fixed")]
        headers, widths = ["פריט", "יצא", "יחידה", "חזר בפועל"], [8, 2, 3, 3]
        table = (B.grouped_table(headers, [*groups, ("בכל משלוח", fixed)], widths) if len(meals) > 1
                 else B.table(headers, groups[0][1] + fixed, widths))
        f += [B.section("פריטים שאמורים לחזור לקייטרינג"), B.gap(3), table, B.gap()]
        f += [B.block(B.section(driver_title("driver_return")), B.gap(3), *self._driver_text(event, "driver_return")), B.gap()]
        f += [B.paragraph("חסר / הערות: ______________________________________________"),
              B.paragraph("שם המוביל: ________________   שעת החזרה: __________")]
        return B.build(f, footer_text=f"{event.name} – מוביל חזור", plain=self.plain)

    # ── after the event (the caterer's form of 28.9.2025, user 2026-12-27) ──

    def event_summary(self, event: Event, all_meals: bool = False) -> BytesIO:
        """What was sent, already filled in, and room to write what came back and how it went."""
        meals = self.meals(event) if all_meals else [event]
        f = []
        for index, meal in enumerate(meals):
            f += self._meal_break(meal, index, len(meals)) + self._summary_flowables(meal)
        return self.B.build(f, footer_text=f"{meals[0].name} – סיכום אירוע", plain=self.plain)

    def _summary_flowables(self, event: Event) -> list:
        B = self.B
        ctx = self._context(event)
        f = B.title("סיכום אירוע", self.display_name(event))
        f += [B.info_grid(self._header_pairs(event, ctx)), B.gap()]
        f += [B.info_grid([("משתתפים בפועל", BLANK), ("ממלא הדף", BLANK), ("שעת התחלה", BLANK), ("שעת סיום", BLANK),
                           ("שמות המלצרים", BLANK), ("ציון כללי 1 עד 5", BLANK)]), B.gap()]
        f += self._event_notes(event) + self._setting_note(event, ctx)

        def rows(reqs) -> list:
            return [(name, f"{quantity} {unit}", "", "", "") for name, quantity, unit in reqs]

        groups = [(category, [(r["name"], r["quantity"].split("\n")[0], "", "", "") for r in dishes])
                  for category, dishes in self.dishes(event, ctx).items()]
        products = [r for r in self._reqs(ctx, "product") if not (_get(r, "details") or {}).get("dish_id")]
        parts = [("שתייה", lambda s: s.startswith("drink")), ("לחמניות ומציות", lambda s: s in HAMOTZI_VESSELS), ("מוצרים נלווים", lambda s: True)]
        for heading, wanted in parts:
            picked = [r for r in products if wanted(_get(r, "source_type"))]
            products = [r for r in products if r not in picked]
            groups.append((heading, rows(map(self._row, picked))))
        groups.append(("מפות", rows((f"{_get(r, 'name')} ({'אמיתיות' if _get(r, 'is_reusable') else 'חד פעמיות'})", *self._row(r)[1:]) for r in self._cloth_reqs(ctx))))
        groups.append(("כלי עריכה", rows(self._row(r) for r in self._reqs(ctx, "tool", ("table_setting", "event_tool_set")))))
        groups.append(("כלי הגשה", rows(self._row(r) for r in self._reqs(ctx, "tool", ("serving", "tray_packaging", "manual")))))
        per_event, per_waiter = self._waiter_tools(event, ctx)
        groups.append(("ספייר וכלי המלצר", rows(self._spare_rows(event, ctx) + per_event + per_waiter)))
        groups.append(("נוסף באירוע", [(B.gap(16), "", "", "", "")] * 3))
        f += [*B.titled("כמה נשלח וכמה נשאר", B.grouped_table(
            ["פריט", "נשלח", "נשאר", "איכות 1 עד 5", "הערות"], [g for g in groups if g[1]], [6, 3, 2, 2, 4.5])), B.gap()]
        questions = driver_lines(self.db, "event_summary_questions")
        if questions:
            f += [B.section("שאלות לסיכום עם המלצר"), B.gap(4)]
            f += [B.block(B.paragraph(question, "label"), B.write_line(), B.gap(6)) for question in questions]
        return f

    # ── one shopping list (user 2026-12-27) ───────────────────────────

    def shopping_groups(self, event: Event, all_meals: bool = False) -> tuple[list[tuple[str, list[dict]]], float]:
        """Everything the event needs by category: ingredients, side products, supplies, disposables,
        and real tools only when there are not enough of them. The same product of several meals is one
        row, so the stock is counted once."""
        from app.services.event_service import EventService  # EventService is the heavier module

        service = EventService(self.db)
        reserve = 1 + float(self.calc.config(event)["shopping"]["reserve_percent"] or 0) / 100
        rows: dict[tuple, dict] = {}

        def add(category: str, item: dict, unit: str, stock: float, **more) -> None:
            row = rows.setdefault((category, item["name"], unit), {
                "category": category, "name": item["name"], "unit": unit, "stock": stock, "quantity": 0, "details": [],
                "packages": None, "price": None, **more})
            row["quantity"] = round(row["quantity"] + item["quantity"], 4)
            row["details"] += [item["formula_label"]] if item["formula_label"] and item["formula_label"] not in row["details"] else []

        missing_tools: dict[str, dict] = {}
        for meal in self.meals(event) if all_meals else [event]:
            for item in service.get_shopping_list(meal.id)["items"]:
                if item["quantity"]:
                    add(item["category"] or product_categories.heading(None), item, item["unit"], item["quantity_in_stock"],
                        product_id=item["product_id"], package=item["package_quantity"])
            for tool in service.get_equipment_list(meal.id)["items"]:
                if not tool["is_reusable"]:
                    if tool["quantity"]:
                        add(product_categories.disposable_heading(tool["source_type"]), tool, "יחידות", tool["available_in_stock"] or 0)
                elif tool["shortage"] > missing_tools.get(tool["name"], {"buy": 0})["buy"]:  # used again in the next meal
                    missing_tools[tool["name"]] = {
                        "category": "כלים אמיתיים שחסרים", "name": tool["name"], "unit": "יחידות", "quantity": tool["quantity"], "price": None,
                        "stock": tool["available_in_stock"], "buy": tool["shortage"], "packages": None, "details": [tool["formula_label"] or ""]}
        total = 0.0
        for row in rows.values():
            wanted = row["quantity"] * reserve
            if reserve != 1 and float(row["quantity"]).is_integer():
                wanted = math.ceil(round(wanted, 6))
            row["buy"] = max(0, round(wanted - row["stock"], 4))
            if row.get("package") and row["buy"]:
                row["packages"] = math.ceil(row["buy"] / row["package"])
            product = self.db.get(Product, row["product_id"]) if row.get("product_id") else None
            if product and getattr(product.unit, "value", product.unit) == row["unit"]:
                row["price"] = round((product_unit_price(product) or 0) * row["buy"], 2)
                total += row["price"]
        groups: dict[str, list[dict]] = {}
        for row in sorted([*rows.values(), *missing_tools.values()], key=lambda r: (not r["buy"], r["name"])):
            groups.setdefault(row["category"], []).append({**row, "details": " | ".join(filter(None, row["details"]))})
        return product_categories.in_list_order(self.db, groups), round(total, 2)

    def shopping_list(self, event: Event, all_meals: bool = False) -> BytesIO:
        B = self.B
        meals = self.meals(event) if all_meals else [event]
        groups, total = self.shopping_groups(event, all_meals)
        f = B.title("רשימת קניות", self.display_name(event))
        if len(meals) > 1:
            f += [B.info_grid([(f"סעודה {index}", self._meal_label(meal)) for index, meal in enumerate(meals, 1)], columns=1), B.gap()]
        else:
            f += [B.info_grid([("תאריך", event.date.strftime("%d/%m/%Y") if event.date else ""), ("סועדים", event.guest_count),
                               ("סימון ביום", self._day_label(event))]), B.gap()]
        f.append(B.grouped_table(
            ["מוצר", "נדרש", "במלאי", "לקנות", "אריזות"],
            [(name, [(B.cell(r["name"], (r["details"], "small")), f"{_fmt(r['quantity'])} {r['unit']}", _fmt(r["stock"]),
                      f"{_fmt(r['buy'])} {r['unit']}" if r["buy"] else "יש במלאי", _fmt(r["packages"]) if r["packages"] else "") for r in rows])
             for name, rows in groups], [7, 2.8, 1.9, 2.8, 1.6], checkbox=True, checkbox_label="נקנה"))
        if total:
            f += [B.gap(), B.paragraph(f'סה"כ משוער לקנייה: {total:,.0f} ₪', "label")]
        return B.build(f, footer_text=f"{event.name} – רשימת קניות", plain=self.plain)

    def shopping_list_xlsx(self, event: Event, all_meals: bool = False) -> BytesIO:
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
        except ImportError:
            raise AppException(503, "חסר רכיב ליצירת קבצי אקסל. יש להריץ התקנה: pip install -r requirements.txt")
        book = Workbook()
        sheet = book.active
        sheet.title = "רשימת קניות"
        sheet.sheet_view.rightToLeft = True
        columns = [("קטגוריה", 20), ("מוצר", 32), ("נדרש", 11), ("יחידה", 12), ("במלאי", 11), ("לקנות", 11), ("אריזות", 10),
                   ("מחיר משוער", 14), ("נקנה", 9), ("איך חושב", 60)]
        sheet.append([title for title, _ in columns])
        for index, (_title, width) in enumerate(columns, 1):
            head = sheet.cell(1, index)
            head.font, head.fill = Font(bold=True), PatternFill("solid", fgColor="FDF0E1")
            sheet.column_dimensions[head.column_letter].width = width
        for category, rows in self.shopping_groups(event, all_meals)[0]:
            for r in rows:
                sheet.append([category, r["name"], r["quantity"], r["unit"], r["stock"], r["buy"], r["packages"], r["price"], None, r["details"]])
                for cell in sheet[sheet.max_row]:
                    if cell.data_type == "f":
                        cell.data_type = "s"  # a name that starts with = is text, not a formula
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        out = BytesIO()
        book.save(out)
        out.seek(0)
        return out


# kind -> (method, file name)
EVENT_DOCUMENTS = {
    "waiter": ("serving_instructions", "דף_למלצר"), "packing": ("packing_list", "רשימת_אריזה"),
    "delivery": ("delivery_sheet", "מוביל_הלוך"), "return": ("return_sheet", "מוביל_חזור"),
    "summary": ("event_summary", "סיכום_אירוע"), "shopping": ("shopping_list", "רשימת_קניות"),
}
