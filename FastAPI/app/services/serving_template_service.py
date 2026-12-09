"""Serving templates: reusable tool combinations managed in Settings (user 2026-12-07).

A template holds tools from the inventory for disposable and/or real dishware and one serving
mode. A dish links to a template (DishServingSet.template_id, items read live from the template)
or keeps its own tools. A dish type may have a default template, used when the dish has no
serving set at all. Quantities follow the serving mode unless an item sets an explicit basis.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.dish_types import DISH_TYPES
from app.core.enums import ToolCategory, ToolSubCategory
from app.models.calculation import DishServingSet, DishServingSetItem, DishTypeServingTemplate, ServingTemplate, ServingTemplateItem
from app.models.dish import Dish
from app.models.tool import Tool

DISHWARE = ("disposable", "real")
MODES = ("personal", "central")
BASES = ("auto", "event", "table", "guest", "dish_unit", "place_setting", "serving_group")
SOURCE = "workbook:serving-templates:v1"

# Workbook "חישוב כלים" (disposable) and "חישוב כלים אמיתיים" (real), one row per serving form.
# (name, mode, disposable tools, real tools); a tool is (name) or (name, basis).
WORKBOOK_TEMPLATES = [
    ("סלט כרוב – קערה גלאס + כף יפה", "central", ["קערה גלאס", "כף יפה"], ["קערה לכרוב", "כף יפה"]),
    ("סלט חסה – קערה שקופה עגולה גדולה + כף יפה", "central", ["קערה שקופה עגולה גדולה", "כף יפה"], ["קערה לחסה", "כף יפה"]),
    ("חציל סירות – צלחת גדולה + סכין ומזלג יפים", "central", ["צלחת גדולה מהסוג של העריכה", "סכין יפה", "מזלג יפה"], ["צלחת לחציל סירות", "סכין יפה", "מזלג יפה"]),
    ("חומוס – צלחת קטנה + כפית יפה", "central", ["צלחת קטנה מהסוג של העריכה", "כפית יפה"], ["צלחת חומוס", "כפית יפה"]),
    ("סלט במרקית + כפית יפה (גזר / חמוצים / שרי)", "central", ["מרקית מהסט של העריכה", "כפית יפה"], ["מרקית לסלט", "כפית יפה"]),
    ("סלט בקסרול + כפית יפה (בטטה / סלט נוסף)", "central", ["קסרול מהסט של העריכה", "כפית יפה"], ["קסרול לסלט", "כפית יפה"]),
    ("מרק – מרקית אישית + כף יפה, קרוטונים בקסרול מרכזי", "personal",
     ["מרקית אישית", "כף יפה", ("קסרול לקרוטונים", "serving_group"), ("כפית יפה", "serving_group")],
     ["מרקית אישית", "כף יפה", ("קסרול לקרוטונים", "serving_group"), ("כפית יפה", "serving_group")]),
    ("מנה אישית – צלחת שקופה פשוטה + מזלג פשוט", "personal", ["צלחת שקופה פשוטה", "מזלג פשוט"], ["צלחת פשוטה", "מזלג פשוט"]),
    ("אובל נמוך + כף יפה", "central", ["אובל נמוך", "כף יפה"], ["אובל נמוך", "כף יפה"]),
    ("אובל עמוק + כף יפה", "central", ["אובל עמוק", "כף יפה"], ["אובל עמוק", "כף יפה"]),
    ("אורז – קערה כלנית + כף יפה", "central", ["קערה כלנית", "כף יפה"], ["קערה לאורז", "כף יפה"]),
    ('תפו"א – קערה כלנית + כף יפה', "central", ["קערה כלנית", "כף יפה"], ['קערה לתפו"א', "כף יפה"]),
    ("פסטה – קערה כלנית + כף יפה", "central", ["קערה כלנית", "כף יפה"], ["קערה לפסטה", "כף יפה"]),
    ("שעועית – מרקית + כף יפה", "central", ["מרקית מהסט של העריכה", "כף יפה"], ["מרקית או קערה דומה לשעועית", "כף יפה"]),
    ("צ'ולנט – קערה שקופה כפולה", "central", ["קערה שקופה כפולה"], ["קערה לצ'ונט"]),
    ("לחמניות – קערה", "central", ["קערה"], ["קערה"]),
    ("מצות – קסרול שקוף", "central", ["קסרול שקוף"], ["קסרול שקוף"]),
    ("קינוחים – אובל גדול / מגש זהב + כפית", "central", ["אובל גדול", "כפית"], ["אובל גדול", "כפית"]),
    ("תוספת – קערה כלנית + כף יפה", "central", ["קערה כלנית", "כף יפה"], ["קערה כלנית", "כף יפה"]),
]

# Default combination per dish type, where the workbook repeats one form (user 2026-12-07: "set some
# yourself by what repeats"). Salads vary (6 different vessels), so they get no default.
DEFAULT_TEMPLATE_BY_TYPE = {
    "המוציא": "לחמניות – קערה",
    "מנה ראשונה": "מנה אישית – צלחת שקופה פשוטה + מזלג פשוט",  # 4 first courses, all personal
    "מנה עיקרית": "אובל עמוק + כף יפה",                       # chicken + salmon (schnitzel: low oval)
    "תוספת": "תוספת – קערה כלנית + כף יפה",                   # rice, potatoes, pasta
    "קינוח": "קינוחים – אובל גדול / מגש זהב + כפית",
}

# Dish type from the menu category name (first match wins; order matters: "לחמים ותוספות" → תוספת).
CATEGORY_TYPE_RULES = [
    (("סלט", "מטבל"), "סלט"),
    (("ראשונ", "מרק"), "מנה ראשונה"),
    (("עיקרי",), "מנה עיקרית"),
    (("תוספ", "פשטיד", "קוגל"), "תוספת"),
    (("קינוח",), "קינוח"),
    (("לחמ", "המוציא"), "המוציא"),
]
# Fallback from the dish name (workbook rows + catalogue names); first match wins.
NAME_TYPE_RULES = [
    (("סלט", "חומוס", "חציל", "כרוב", "חסה", "מטבוחה", "טחינה", "סחוג", "חמוצ", "מטבל", "בטטה", "עגבני", "שרי",
      "זית", "טפנד", "גבינת שמנת", "מטבלים"), "סלט"),
    (("מרק", "טורטי", "בלינצ", "פלפל ממולא", "פילו", "ביצים וכבד", "קיש", "קישים", "לזניה", "שקשוקה"), "מנה ראשונה"),
    (("שניצל", "עוף", "סלמון", "סלומון", "בשר", "צלי", "קציצ", "דג", "דגים", "מושט", "חזה", "שוקיים", "כרעיים",
      "רולדה", "פרגית", "פרגיות", "פסטרמה", "שווארמה"), "מנה עיקרית"),
    (("אורז", "תפוחי", "תפו\"א", "תפוא", "תפוחיאדמה", "שעועית", "פסטה", "קוגל", "סיגר", "סיגרי", "פשטיד", "צולנט",
      "צ'ולנט", "נודלס", "קישקע", "אנטיפסטי", "פתיתים", "בורגול", "קינואה", "הום פרייז"), "תוספת"),
    (("עוג", "מוס", "קינוח", "פחזני", "טארט", "מקרונ", "בראוני", "סופלה", "אקלר", "פנקוט", "שייק", "קרם", "מוזלי"), "קינוח"),
    (("לחמני", "חלה", "חלות", "מצות", "מציות", "לחם", "פוקאצ"), "המוציא"),
]


def _match(text: str, rules, head_first: bool = False) -> str | None:
    """First rule with a token at the start of a word (an optional ו/ה prefix allowed), so "שרי"
    does not match "בשרי"; a token with a space matches anywhere."""
    text = (text or "").replace("׳", "'").replace("״", '"')
    words = text.split()

    def hit(token: str) -> bool:
        if " " in token:
            return token in text
        return any(w.startswith(token) or (w[:1] in ("ו", "ה") and w[1:].startswith(token)) for w in words)

    # Hebrew names lead with the head noun ("צ'ולנט בשרי", "סיגרי פילו", "אורז ... וחמוציות"),
    # so the first word decides before the rest of the name is searched.
    head = words[:1] if head_first else []
    for tokens, dish_type in rules:
        if any(" " not in t and any(w.startswith(t) or (w[:1] in ("ו", "ה") and w[1:].startswith(t)) for w in head)
               for t in tokens):
            return dish_type
    for tokens, dish_type in rules:
        if any(hit(token) for token in tokens):
            return dish_type
    return None


def _error(message: str, status: int = 422):
    raise HTTPException(status_code=status, detail=message)


class ServingTemplateService:
    def __init__(self, db: Session):
        self.db = db

    # ── read ──────────────────────────────────────────────────────────
    def _active(self):
        return self.db.query(ServingTemplate).filter(ServingTemplate.is_deleted == False)  # noqa: E712

    def get(self, template_id: int) -> ServingTemplate:
        template = self._active().filter(ServingTemplate.id == template_id).first()
        if not template:
            _error("צירוף הכלים לא נמצא", 404)
        return template

    def serialize(self, template: ServingTemplate) -> dict:
        dish_names = sorted({name for (name,) in self.db.query(Dish.name).join(DishServingSet, DishServingSet.dish_id == Dish.id)
                             .filter(DishServingSet.template_id == template.id, Dish.is_deleted == False)})  # noqa: E712
        mode_label = {"personal": "אישית", "central": "מרכזית"}
        return {
            "id": template.id, "name": template.name, "serving_mode": template.serving_mode, "notes": template.notes,
            "used_by_dishes": len(dish_names), "used_by_dish_names": dish_names,
            "dish_types": [f"{row.dish_type} ({mode_label.get(row.serving_mode, row.serving_mode)})"
                           for row in self.db.query(DishTypeServingTemplate).filter(
                DishTypeServingTemplate.template_id == template.id, DishTypeServingTemplate.is_deleted == False)],  # noqa: E712
            "items": [{"id": i.id, "tool_id": i.tool_id, "tool_name": i.tool.name if i.tool else None,
                       "dishware_type": i.dishware_type, "quantity": i.quantity, "quantity_basis": i.quantity_basis}
                      for i in template.items],
        }

    def list(self) -> list[dict]:
        return [self.serialize(t) for t in self._active().order_by(ServingTemplate.name)]

    # ── write ─────────────────────────────────────────────────────────
    def _validate(self, data: dict) -> None:
        if not (data.get("name") or "").strip():
            _error("יש להזין שם לצירוף")
        if data.get("serving_mode") not in MODES:
            _error("יש לבחור הגשה אישית או מרכזית")
        items = data.get("items") or []
        if not items:
            _error("יש לבחור לפחות כלי אחד מהמלאי")
        for item in items:
            if item.get("dishware_type") not in DISHWARE:
                _error("יש לבחור חד פעמי או אמיתי לכל כלי")
            if (item.get("quantity_basis") or "auto") not in BASES:
                _error("בסיס כמות לא מוכר")
            if not item.get("tool_id") or not self.db.query(Tool).filter(Tool.id == item["tool_id"], Tool.is_deleted == False).first():  # noqa: E712
                _error("כל כלי בצירוף חייב להיות כלי קיים במלאי")

    def _set_items(self, template: ServingTemplate, items: list[dict]) -> None:
        template.items.clear()
        for item in items:
            template.items.append(ServingTemplateItem(
                tool_id=item["tool_id"], dishware_type=item["dishware_type"],
                quantity=float(item.get("quantity") or 1), quantity_basis=item.get("quantity_basis") or "auto"))

    def create(self, data: dict) -> dict:
        self._validate(data)
        template = ServingTemplate(name=data["name"].strip(), serving_mode=data["serving_mode"], notes=data.get("notes"))
        self._set_items(template, data["items"])
        self.db.add(template)
        self.db.commit()
        return self.serialize(template)

    def update(self, template_id: int, data: dict) -> dict:
        self._validate(data)
        template = self.get(template_id)
        template.name, template.notes = data["name"].strip(), data.get("notes")
        # The template's mode is its suggested use; a dish that linked it for a mode keeps that mode.
        template.serving_mode = data["serving_mode"]
        self._set_items(template, data["items"])
        existing_kinds = {item.dishware_type for item in template.items}
        for row in self.db.query(DishServingSet).filter(DishServingSet.template_id == template.id):
            row.name = template.name
        # A linked dish gets a row for a dishware kind the template newly covers.
        linked = self.db.query(DishServingSet).filter(DishServingSet.template_id == template.id).all()
        for dish_id, mode in {(row.dish_id, row.serving_mode) for row in linked}:
            have = {row.dishware_type for row in linked if row.dish_id == dish_id and row.serving_mode == mode}
            for kind in sorted(existing_kinds - have):
                self.db.add(DishServingSet(dish_id=dish_id, name=template.name, set_type="serving", dishware_type=kind,
                                           serving_mode=mode, template_id=template.id, is_default=True,
                                           notes="מקושר לצירוף כלים מההגדרות"))
        self.db.commit()
        return self.serialize(template)

    def delete(self, template_id: int) -> None:
        template = self.get(template_id)
        self.db.query(DishServingSet).filter(DishServingSet.template_id == template.id).delete()
        self.db.query(DishTypeServingTemplate).filter(DishTypeServingTemplate.template_id == template.id).delete()
        self.db.delete(template)
        self.db.commit()

    # ── dish types ────────────────────────────────────────────────────
    def dish_type_defaults(self) -> list[dict]:
        """One row per dish type: its default template for personal and for central serving."""
        links = {(row.dish_type, row.serving_mode): row.template_id for row in self.db.query(DishTypeServingTemplate).filter(
            DishTypeServingTemplate.is_deleted == False)}  # noqa: E712
        return [{"dish_type": t, "personal_template_id": links.get((t, "personal")),
                 "central_template_id": links.get((t, "central"))} for t in DISH_TYPES]

    def set_dish_type_defaults(self, rows: list[dict]) -> list[dict]:
        for row in rows:
            dish_type = row.get("dish_type")
            if dish_type not in DISH_TYPES:
                _error("סוג מנה לא מוכר")
            for mode in MODES:
                key = f"{mode}_template_id"
                if key not in row:
                    continue
                template_id = row.get(key)
                self.db.query(DishTypeServingTemplate).filter(DishTypeServingTemplate.dish_type == dish_type,
                                                              DishTypeServingTemplate.serving_mode == mode).delete()
                if template_id:
                    self.get(template_id)
                    self.db.add(DishTypeServingTemplate(dish_type=dish_type, serving_mode=mode, template_id=template_id))
        self.db.commit()
        return self.dish_type_defaults()

    def type_default(self, dish_type: str | None, mode: str) -> ServingTemplate | None:
        if not dish_type:
            return None
        row = self.db.query(DishTypeServingTemplate).filter(
            DishTypeServingTemplate.dish_type == dish_type, DishTypeServingTemplate.serving_mode == mode,
            DishTypeServingTemplate.is_deleted == False).first()  # noqa: E712
        return row.template if row and row.template and not row.template.is_deleted else None

    # ── a dish's serving per mode (user 2026-12-09: one simple choice per serving mode) ──
    def _dish(self, dish_id: int) -> Dish:
        dish = self.db.query(Dish).filter(Dish.id == dish_id, Dish.is_deleted == False).first()  # noqa: E712
        if not dish:
            _error("מנה לא נמצאה", 404)
        return dish

    def _mode_sets(self, dish_id: int, mode: str) -> list[DishServingSet]:
        return self.db.query(DishServingSet).filter(DishServingSet.dish_id == dish_id, DishServingSet.set_type == "serving",
                                                    DishServingSet.serving_mode == mode).order_by(DishServingSet.id).all()

    def set_dish_mode(self, dish_id: int, mode: str, template_id: int | None) -> list[DishServingSet]:
        """Replace the dish's serving for one mode: link a template (any template, used for this mode),
        or clear it (None: the dish falls back to its dish type's default)."""
        if mode not in MODES:
            _error("יש לבחור הגשה אישית או מרכזית")
        self._dish(dish_id)
        template = self.get(template_id) if template_id else None
        for row in self._mode_sets(dish_id, mode):
            self.db.delete(row)
        self.db.flush()
        created = []
        if template:
            for kind in DISHWARE:
                row = DishServingSet(dish_id=dish_id, name=template.name, set_type="serving", dishware_type=kind,
                                     serving_mode=mode, template_id=template.id, is_default=True,
                                     notes="מקושר לצירוף כלים מההגדרות")
                self.db.add(row)
                created.append(row)
        self.db.commit()
        return created

    def customize_dish_mode(self, dish_id: int, mode: str) -> list[DishServingSet]:
        """Make the dish's tools for one mode its own editable copy (from its linked template, else from
        its dish type's default, else empty), one row per dishware kind."""
        if mode not in MODES:
            _error("יש לבחור הגשה אישית או מרכזית")
        dish = self._dish(dish_id)
        rows = {row.dishware_type: row for row in self._mode_sets(dish_id, mode)}
        source = next((self.db.get(ServingTemplate, row.template_id) for row in rows.values() if row.template_id), None)
        if source is None and not rows:
            source = self.type_default(dish.dish_type, mode)
        result = []
        for kind in DISHWARE:
            row = rows.get(kind)
            if row is None:
                row = DishServingSet(dish_id=dish_id, set_type="serving", dishware_type=kind, serving_mode=mode, is_default=True)
                self.db.add(row)
            if row.template_id or row.id is None:
                template = self.db.get(ServingTemplate, row.template_id) if row.template_id else source
                row.items.clear()
                for item in (template.items if template else []):
                    if item.dishware_type == kind:
                        row.items.append(DishServingSetItem(tool_id=item.tool_id, name=item.tool.name if item.tool else None,
                                                            quantity=item.quantity, quantity_basis=item.quantity_basis))
                row.name = f"{template.name} (מותאם למנה)" if template else "כלים מיוחדים למנה"
                row.template_id = None
                row.notes = None
            result.append(row)
        self.db.commit()
        return result

    # ── dishes ────────────────────────────────────────────────────────
    def apply_to_dish(self, dish_id: int, template_id: int) -> list[DishServingSet]:
        if not self.db.query(Dish).filter(Dish.id == dish_id, Dish.is_deleted == False).first():  # noqa: E712
            _error("מנה לא נמצאה", 404)
        template = self.get(template_id)
        kinds = sorted({item.dishware_type for item in template.items})
        existing = self.db.query(DishServingSet).filter(DishServingSet.dish_id == dish_id, DishServingSet.set_type == "serving").all()
        clash = [row for row in existing if row.serving_mode == template.serving_mode and row.dishware_type in kinds]
        if clash:
            mode = "אישית" if template.serving_mode == "personal" else "מרכזית"
            _error(f"למנה כבר יש הגשה {mode} ({clash[0].name}). יש למחוק אותה לפני בחירת צירוף אחר")
        created = []
        for kind in kinds:
            has_default = any(row.is_default and row.dishware_type == kind for row in existing)
            row = DishServingSet(dish_id=dish_id, name=template.name, set_type="serving", dishware_type=kind,
                                 serving_mode=template.serving_mode, template_id=template.id, is_default=not has_default,
                                 notes="מקושר לצירוף כלים מההגדרות")
            self.db.add(row)
            created.append(row)
        self.db.commit()
        return created

    def serialize_set(self, serving_set: DishServingSet) -> dict:
        """DishServingSetResponse payload; a linked set shows its template's tools for its dishware."""
        template = self.db.get(ServingTemplate, serving_set.template_id) if serving_set.template_id else None
        if template:
            items = [{"id": i.id, "set_id": serving_set.id, "tool_id": i.tool_id, "name": i.tool.name if i.tool else None,
                      "quantity": i.quantity, "quantity_basis": i.quantity_basis, "is_reusable": None}
                     for i in template.items if i.dishware_type == serving_set.dishware_type]
        else:
            items = [{"id": i.id, "set_id": i.set_id, "tool_id": i.tool_id, "name": i.name, "quantity": i.quantity,
                      "quantity_basis": i.quantity_basis, "is_reusable": i.is_reusable} for i in serving_set.items]
        return {"id": serving_set.id, "dish_id": serving_set.dish_id, "name": serving_set.name, "set_type": serving_set.set_type,
                "is_default": serving_set.is_default, "dishware_type": serving_set.dishware_type,
                "serving_mode": serving_set.serving_mode, "notes": serving_set.notes,
                "template_id": serving_set.template_id, "template_name": template.name if template else None, "items": items}

    # ── dish types + defaults autofill ────────────────────────────────
    def suggest_dish_type(self, dish: Dish) -> tuple[str | None, str]:
        """(type, source): majority of the dish's menu categories, else its name, else (None, "")."""
        votes: dict[str, int] = {}
        for mapping in dish.menu_mappings:
            category = mapping.category
            if mapping.is_deleted or not category or category.is_deleted:
                continue
            found = _match(category.name_hebrew or category.name or "", CATEGORY_TYPE_RULES)
            if found:
                votes[found] = votes.get(found, 0) + 1
        if votes:
            # Ties keep the first category's type (dict keeps insertion order; max returns the first).
            return max(votes, key=votes.get), "menu"
        found = _match(dish.name, NAME_TYPE_RULES, head_first=True)
        return (found, "name") if found else (None, "")

    def autofill(self) -> dict:
        """Idempotent: fills only dishes WITHOUT a type and dish types WITHOUT a default."""
        imported = self.import_workbook()
        stats = {"templates_created": imported["templates_created"], "tools_created": imported["tools_created"],
                 "by_menu": 0, "by_name": 0, "already_set": 0, "unknown": [], "defaults_set": []}
        for dish in self.db.query(Dish).filter(Dish.is_deleted == False).order_by(Dish.name):  # noqa: E712
            if dish.dish_type:
                stats["already_set"] += 1
                continue
            dish_type, source = self.suggest_dish_type(dish)
            if not dish_type:
                stats["unknown"].append(dish.name)
                continue
            dish.dish_type = dish_type
            stats["by_menu" if source == "menu" else "by_name"] += 1
        by_name = {t.name: t for t in self._active()}
        existing = {(row.dish_type, row.serving_mode) for row in self.db.query(DishTypeServingTemplate).filter(DishTypeServingTemplate.is_deleted == False)}  # noqa: E712
        for dish_type, template_name in DEFAULT_TEMPLATE_BY_TYPE.items():
            template = by_name.get(template_name)
            if template and (dish_type, template.serving_mode) not in existing:
                self.db.add(DishTypeServingTemplate(dish_type=dish_type, serving_mode=template.serving_mode, template_id=template.id))
                stats["defaults_set"].append(dish_type)
        self.db.commit()
        return stats

    # ── workbook import ───────────────────────────────────────────────
    def _tool(self, name: str, kind: str, stats: dict) -> Tool:
        material = ToolSubCategory.REAL if kind == "real" else ToolSubCategory.DISPOSABLE
        label = name + (" — אמיתי" if kind == "real" else " — חד פעמי")
        candidates = self.db.query(Tool).filter(Tool.name.in_([name, label]), Tool.sub_category == material,
                                                Tool.is_deleted == False).order_by(Tool.id).all()  # noqa: E712
        if candidates:
            return candidates[0]
        tool = Tool(name=label, sub_category=material, category=ToolCategory.SERVING, description=SOURCE,
                    quantity_in_stock=0, price_per_unit=0)
        self.db.add(tool)
        self.db.flush()
        stats["tools_created"] += 1
        return tool

    def import_workbook(self) -> dict:
        """Additive and repeatable: a template whose name already exists is left untouched."""
        stats = {"templates_created": 0, "templates_skipped": 0, "tools_created": 0}
        names = {t.name for t in self._active()}
        for name, mode, disposable, real in WORKBOOK_TEMPLATES:
            if name in names:
                stats["templates_skipped"] += 1
                continue
            template = ServingTemplate(name=name, serving_mode=mode, notes="מתוך האקסל: חישוב כלים / חישוב כלים אמיתיים")
            for kind, tools in (("disposable", disposable), ("real", real)):
                for entry in tools:
                    tool_name, basis = (entry, "auto") if isinstance(entry, str) else entry
                    template.items.append(ServingTemplateItem(tool_id=self._tool(tool_name, kind, stats).id,
                                                              dishware_type=kind, quantity=1, quantity_basis=basis))
            self.db.add(template)
            stats["templates_created"] += 1
        self.db.commit()
        return stats
