"""Replace the catalogue with the user-approved recipe bundle (2026-11-24/25).

Dry run by default (prints the plan, touches nothing). --apply:
  1. consistent SQLite backup (data/backups/before_recipe_import_<ts>.db)
  2. alembic upgrade q0f1a2b3c4d5 -> r1a2b3c4d5e6 (dish yield/notes, nullable amounts)
  3. hard-delete events (+children), menus (+children), dishes (+children) and all products
     EXCEPT drink products (drink_type set). Tools are NOT touched (user decision).
  4. insert approved products and dishes; every written string must be Hebrew-only.

Usage: python scripts/apply_recipe_catalog_import.py --bundle <recipe-json dir> [--apply]
The bundle dir must contain dishes.json, products.json and approved/decisions.py.
"""
import argparse
import importlib.util
import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

LATIN = re.compile(r"[A-Za-z]")
FROM_REV, TO_REV = "q0f1a2b3c4d5", "r1a2b3c4d5e6"

# Yield units as written in the recipes -> list value (lookup dish_yield_units)
YIELD_UNIT_NORMALIZE = {
    "גסטרונומים": "גסטרונום",
    "גסטרונומים 3/4 מלאים": "גסטרונום",
    "מגשי שחור זהב קטנים": "מגש שחור זהב קטן",
    "מגשי שחור זהב גדולים": "מגש שחור זהב גדול",
    "מגש שחור זהב": "מגש שחור זהב",
    "קערות של 2.5 ליטר": "קערה 2.5 ליטר",
    "קערות מגשי אירוח": "קערת מגשי אירוח",
    "מגשים": "מגש",
    "ליטר בקירוב": "ליטר",
    "ק״ג": 'ק"ג',
}
GUEST_UNITS = {"אנשים"}

DELETE_ORDER = [
    # events and everything hanging on them
    "event_dish_serving_selections", "event_manual_tool_rows", "tool_reservations",
    "event_calculation_snapshots", "event_calculation_settings", "event_tray_selections",
    "event_delivery_notes", "event_boxes", "event_owners", "event_dishes", "events",
    # menus
    "dish_menu_mappings", "menu_categories", "menu_sub_meals", "menu_templates",
    # dishes
    "dish_calculation_rules", "dish_serving_set_items", "dish_serving_sets",
    "serving_dishes", "dish_ingredients", "dishes",
]


def load_decisions(bundle: Path):
    spec = importlib.util.spec_from_file_location("decisions", bundle / "approved" / "decisions.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def heb(text, dec):
    if text is None:
        return None
    for a, b in dec.HEBREW_TEXT:
        text = text.replace(a, b)
    return text


def fmt(q):
    return str(int(q)) if float(q).is_integer() else f"{q:g}"


def build_plan(bundle: Path, dec, unit_values: set[str]):
    dishes = json.loads((bundle / "dishes.json").read_text(encoding="utf-8"))["dishes"]
    products = json.loads((bundle / "products.json").read_text(encoding="utf-8"))["products"]
    assert len(dec.APPROVED_RECIPES) == len(dishes) == 160, "not every recipe is approved"

    # ── products ────────────────────────────────────────────────────
    src_products = {p["db_fields"]["name"]: p for p in products}
    final_products: dict[str, dict] = {}

    def product_for(name):
        if name in final_products:
            return name
        if name in dec.NEW_PRODUCTS:
            cat, unit = dec.NEW_PRODUCTS[name]
        else:
            src = src_products.get(name) or next(
                src_products[k] for k, v in dec.RENAME.items() if v == name and k in src_products)
            cat = dec.CATEGORY_BY_PRODUCT.get(name) or dec.CATEGORY[src["recommended_category"]]
            unit = src["db_fields"]["unit"]
        final_products[name] = {"name": name, "category": cat, "unit": unit, "kosher": dec.kosher_of(name)}
        return name

    # ── dishes ──────────────────────────────────────────────────────
    plan_dishes = []
    for d in dishes:
        ov = dec.RECIPE_OVERRIDES.get(d["recipe_key"], {})
        notes, rows, missing, has_decor = [], [], 0, False
        first_opt = {}
        for ing in d["ingredients"]:
            g = ing.get("alternative_group")
            if g and (g not in first_opt or ing.get("alternative_option") == "a"):
                first_opt[g] = ing.get("alternative_option")
        conflict_pick = ov.get("conflict_pick", {})
        for ing in d["ingredients"]:
            src, cond = ing["name"], ing.get("condition") or ""
            q, raw_unit = ing["quantity"], ing["unit"]
            qty_txt = f"{fmt(q)} {raw_unit or ''}".strip() if q is not None else ""
            if cond == "repeated_alternative" or cond == ov.get("drop_condition") or conflict_pick.get(cond) == "drop":
                continue
            if ing.get("alternative_group") and ing.get("alternative_option") != first_opt[ing["alternative_group"]]:
                notes.append(f"חלופה: {qty_txt} {src}".strip())
                continue
            if cond == "equivalent_measure":
                notes.append(f"שווה ערך: {qty_txt} {src}".strip())
                continue
            if cond == "mixture_parent" and ov.get("mixture") != "parent_only":
                notes.append(f'סה"כ תערובת: {qty_txt} {src}'.strip())
                continue
            if cond == "mixture_detail" and ov.get("mixture") == "parent_only":
                continue
            note_parts = [ing["source"]["text"].splitlines()[0].strip()]
            if cond.startswith("range:"):
                _, lo, hi = cond.split(":")
                q = float(hi)
                note_parts.append(f"טווח במקור {lo}–{hi}")
            if src in conflict_pick and isinstance(conflict_pick[src], (int, float)):
                q = float(conflict_pick[src])
            if cond == "optional":
                note_parts.append("לבחירה")
            serving = cond in ("serving", "optional_decoration")
            has_decor |= cond == "optional_decoration"
            # product link
            if src in dec.PREPARED:
                product, name = None, dec.PREPARED[src]
            elif d["recipe_key"] == "recipe_1_098" and cond == "per_50_people":
                product, name, q = None, ov["per_people_row_as_note"].split(" — ")[0], None
                note_parts.append(ov["per_people_row_as_note"])
            else:
                target = ov.get("product_override", {}).get(src) or dec.RENAME.get(src, src)
                product, name = product_for(target), None
            unit = raw_unit if raw_unit in unit_values else ing.get("api_unit_candidate")  # keep "קופסה" etc. as written
            if q is None or unit is None:
                missing += 1
            rows.append({"product": product, "name": name, "quantity": q, "unit": unit,
                         "serving": serving, "note": " | ".join(p for p in note_parts if p)})
        # dish level
        y = d["yield"]
        y_q, y_u = y.get("quantity"), y.get("unit")
        guests = ov.get("guests")
        if y_u in GUEST_UNITS:
            guests, y_q, y_u = guests or y_q, None, None
        if "yield" in ov:
            y_q, y_u = ov["yield"]
        if y_u:
            if y_u in ("גסטרונומים 3/4 מלאים", "ליטר בקירוב"):
                notes.append(f"תפוקה במקור: {fmt(y_q)} {y_u}")
            y_u = YIELD_UNIT_NORMALIZE.get(y_u, y_u)
        if missing:
            notes.insert(0, f"חסר מידע על כמויות ב-{missing} רכיבים — להשלים")
        if has_decor:
            notes.append("קישוטים לבחירה")
        if y.get("notes"):
            notes.append("מהמקור: " + y["notes"])
        if ov.get("dish_note"):
            notes.append(ov["dish_note"])
        kosher = ov.get("kosher")
        if not kosher:
            ks = {final_products[r["product"]]["kosher"] for r in rows if r["product"]}
            kosher = "בשרי" if "בשרי" in ks else "חלבי" if "חלבי" in ks else "פרווה"
        plan_dishes.append({
            "key": d["recipe_key"], "name": ov.get("name", d["name"]),
            "description": d["db_fields"].get("description"), "kosher": kosher,
            "serving_size": guests, "yield_quantity": y_q, "yield_unit": y_u,
            "notes": "\n".join(notes) or None, "rows": rows,
        })

    # Hebrew-only: translate, then refuse any Latin letter (user rule 2026-11-24)
    bad = []
    for p in final_products.values():
        p["name"] = heb(p["name"], dec)
        bad += [p["name"]] if LATIN.search(p["name"]) else []
    for d in plan_dishes:
        for k in ("name", "description", "yield_unit", "notes"):
            d[k] = heb(d[k], dec)
            if d[k] and LATIN.search(d[k]):
                bad.append(f"{d['key']}.{k}: {d[k]}")
        for r in d["rows"]:
            r["product"] = heb(r["product"], dec)
            for k in ("name", "note"):
                r[k] = heb(r[k], dec)
                if r[k] and LATIN.search(r[k]):
                    bad.append(f"{d['key']} ingredient {k}: {r[k]}")
    if bad:
        raise SystemExit("Latin letters found — fix decisions.HEBREW_TEXT:\n" + "\n".join(bad))
    return final_products, plan_dishes


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", required=True, type=Path)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    from app.core.enums import UnitType, ProductCategory, KosherType
    dec = load_decisions(args.bundle)
    products, dishes = build_plan(args.bundle, dec, {u.value for u in UnitType})
    n_rows = sum(len(d["rows"]) for d in dishes)
    n_missing = sum(1 for d in dishes for r in d["rows"] if r["quantity"] is None or r["unit"] is None)
    print(f"Plan: {len(products)} products, {len(dishes)} dishes, {n_rows} ingredient rows "
          f"({n_missing} without amount/unit), "
          f"{sum(1 for d in dishes if d['serving_size'])} dishes with guests, "
          f"{sum(1 for d in dishes if d['yield_unit'])} with yield")
    cats = {c.value for c in ProductCategory}
    assert all(p["category"] in cats for p in products.values()), "unknown category"

    from app.db.engine import engine
    from sqlalchemy import text
    if engine.dialect.name != "sqlite":
        raise RuntimeError("SQLite only")
    db_path = Path(engine.url.database).resolve()
    print("Target DB:", db_path)
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        counts = {t: conn.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar()
                  for t in ("products", "dishes", "menu_templates", "events", "tools")}
        drinks = conn.execute(text("SELECT COUNT(*) FROM products WHERE drink_type IS NOT NULL")).scalar()
    print("Revision:", rev, "| current rows:", counts, "| drink products kept:", drinks)
    if rev not in ([FROM_REV], [TO_REV]):
        raise RuntimeError("Unexpected migration baseline; no changes made")
    if not args.apply:
        print("Dry run only. Use --apply to back up, migrate, wipe and import.")
        return

    # 1. backup
    folder = db_path.parent / "backups"
    folder.mkdir(exist_ok=True)
    backup = folder / f"before_recipe_import_{datetime.now():%Y%m%d_%H%M%S}.db"
    raw = engine.raw_connection()
    try:
        with sqlite3.connect(backup) as target:
            raw.driver_connection.backup(target)
    finally:
        raw.close()
    print("Backup:", backup)

    # 2. migrate
    if rev == [FROM_REV]:
        from alembic.config import Config
        from alembic import command
        cfg = Config(str(BASE / "alembic.ini"))
        cfg.set_main_option("script_location", str(BASE / "alembic"))
        cfg.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False).replace("%", "%%"))
        command.upgrade(cfg, TO_REV)

    # 3. wipe (tools untouched) + 4. import, in one transaction
    from sqlalchemy.orm import Session
    from app.models.product import Product
    from app.models.dish import Dish, DishIngredient
    from app.models.lookup import LookupData
    valid_cat_names = {c.name for c in ProductCategory}
    with Session(engine) as s, s.begin():
        for t in DELETE_ORDER:
            s.execute(text(f'DELETE FROM "{t}"'))
        s.execute(text("DELETE FROM products WHERE drink_type IS NULL"))
        # kept drink products must carry a category that still exists
        s.execute(text("UPDATE products SET category='DRINKS' WHERE category NOT IN (%s)"
                       % ",".join(f"'{n}'" for n in valid_cat_names)))
        ids = {}
        for p in products.values():
            obj = Product(name=p["name"], category=ProductCategory(p["category"]), unit=UnitType(p["unit"]),
                          kosher_type=KosherType(p["kosher"]), quantity_in_stock=0, min_stock_level=0,
                          notes="יובא ממתכוני גינסברגר 24.11.2026 — מחיר, מלאי ואריזה להשלמה")
            s.add(obj)
            s.flush()
            ids[p["name"]] = obj.id
        for d in dishes:
            dish = Dish(name=d["name"], description=d["description"], kosher_type=KosherType(d["kosher"]),
                        serving_size=d["serving_size"], yield_quantity=d["yield_quantity"],
                        yield_unit=d["yield_unit"], notes=d["notes"], is_active=True)
            s.add(dish)
            s.flush()
            for r in d["rows"]:
                s.add(DishIngredient(dish_id=dish.id, product_id=ids.get(r["product"]) if r["product"] else None,
                                     name=r["name"], quantity=r["quantity"],
                                     unit=UnitType(r["unit"]) if r["unit"] else None,
                                     is_serving_component=r["serving"], note=r["note"]))
        # yield-unit lookup: defaults + every unit actually used
        from app.routers.lookup import DISH_YIELD_UNIT_DEFAULTS
        existing = [r.value for r in s.query(LookupData).filter(LookupData.category == "dish_yield_units")]
        values = existing or list(DISH_YIELD_UNIT_DEFAULTS)
        for u in sorted({d["yield_unit"] for d in dishes if d["yield_unit"]}):
            if u not in values:
                values.append(u)
        if not existing:
            for i, v in enumerate(values):
                s.add(LookupData(category="dish_yield_units", value=v, display_order=i, is_default=1))
        else:
            for i, v in enumerate(values[len(existing):], start=len(existing)):
                s.add(LookupData(category="dish_yield_units", value=v, display_order=i, is_default=0))

    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA quick_check")).scalar() == "ok"
        after = {t: conn.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar()
                 for t in ("products", "dishes", "dish_ingredients", "menu_templates", "events", "tools")}
    print("Done. Rows now:", after)


if __name__ == "__main__":
    main()
