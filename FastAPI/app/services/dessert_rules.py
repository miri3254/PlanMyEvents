"""Dessert quantities and client charge (pure; user 2026-12-26: everything is editable in Settings).

config  = {"per_guest", "pricing_mode", "price", "items": [{"id", "name", "product_id", "units_per_guest",
           "client_price", "is_default"}], "sets": [{"id", "name", "is_default", "items": [{"dessert_id", "percent"}]}]}
choice  = {"set_id": id | None, "selected": [ids] | None, "quantities": {"<id>": units}} of one event;
          no set_id = the default set, no selected = the desserts of the set.

Quantity: ceil(guests × per_guest) is shared as equally as possible between the chosen desserts, the
remainder to the first ones (70 × 1.5 = 105 = 27/26/26/26). A dessert with its own units_per_guest is
counted apart, on top of the shared total. A quantity typed in the event replaces the computed one, and
the other shared desserts split what is left of the total.

Sets (user 2026-12-27): each dessert of a set may have a percent, its share of all the desserts of the event
(user 2026-12-28): ceil(shared total × percent / 100), always rounded up. A config that was frozen at approval
before that has no "percent_of" and keeps the older meaning, the share of the guests. The desserts of the set without a percent split what is
left of the total. A config without sets (approved before 2026-12-27) works by is_default, as before.
"""
from __future__ import annotations

import math
from fractions import Fraction
from app.services.plain_words import amount as words_for

PRICING_LABELS = {
    "included": "כלול במחיר התפריט",
    "per_guest": "מחיר לסועד",
    "per_unit": "מחיר ליחידה",
    "per_event": "מחיר קבוע לאירוע",
}

# The rule used until 2026-12-26 (caterer list, user 2026-11-24). No longer offered to a new system (user
# 2026-12-27: no ready-made data; migration d4e5f6a7b8c9 saved it where it was in use), but still the rule of events that were approved before the desserts became editable.
EMPTY_CONFIG = {"per_guest": 1.5, "pricing_mode": "included", "price": 0.0, "items": []}  # Settings of a new system
DEFAULT_CONFIG = {
    "per_guest": 1.5,
    "pricing_mode": "included",
    "price": 0.0,
    "items": [
        {"id": index, "name": name, "product_id": None, "units_per_guest": None, "client_price": 0.0, "is_default": True}
        for index, name in enumerate(["מוס", "פחזנייה", "טארטלטים", "מקרונים"], start=1)
    ],
}


def _exact(value) -> Fraction:
    return Fraction(str(value or 0))


def shared_total(config: dict, guests: int) -> int:
    return math.ceil(max(0, guests or 0) * _exact(config.get("per_guest")))


def default_set(config: dict) -> dict:
    """The set of a config that was saved before sets existed: the desserts ticked in advance, equal parts."""
    return {"id": 1, "name": "הסט הקבוע", "is_default": True, "items": [
        {"dessert_id": item["id"], "percent": None} for item in config["items"] if item.get("is_default", True)]}


def active_set(config: dict, choice: dict | None) -> dict | None:
    """The set the event chose, else (never chose, or the set was deleted) the default one."""
    sets = config.get("sets") or []
    wanted = (choice or {}).get("set_id")
    return (next((s for s in sets if s["id"] == wanted), None)
            or next((s for s in sets if s.get("is_default")), None)
            or (sets[0] if sets else None))


def selected_ids(config: dict, choice: dict | None) -> list[int]:
    chosen = (choice or {}).get("selected")
    if chosen is None:
        chosen = [entry["dessert_id"] for entry in (active_set(config, choice) or default_set(config))["items"]]
    wanted = set(chosen)
    return [item["id"] for item in config["items"] if item["id"] in wanted]


def percents(config: dict, choice: dict | None) -> dict[int, float]:
    entries = (active_set(config, choice) or {}).get("items") or []
    return {entry["dessert_id"]: entry["percent"] for entry in entries if entry.get("percent") is not None}


PERCENT_OF_TOTAL = {"percent_of": "total"}


def quantities(config: dict, choice: dict | None, guests: int) -> list[dict]:
    """One row per chosen dessert: {"item", "quantity", "manual", "percent", "formula"}."""
    guests = max(0, guests or 0)
    ids = set(selected_ids(config, choice))
    items = [item for item in config["items"] if item["id"] in ids]
    typed = {int(key): int(value) for key, value in ((choice or {}).get("quantities") or {}).items() if value is not None}
    percent = {key: value for key, value in percents(config, choice).items() if key in ids}
    total = shared_total(config, guests)
    of_total = config.get("percent_of") == "total"
    whole, whole_label = (total, f"מ־{total} הקינוחים של האירוע") if of_total else (guests, "מהסועדים")
    by_percent = {key: math.ceil(whole * _exact(value) / 100) for key, value in percent.items()}
    in_total = [item for item in items if item["id"] in percent or item.get("units_per_guest") is None]
    automatic = [item for item in in_total if item["id"] not in typed and item["id"] not in percent]
    left = max(0, total - sum(typed.get(item["id"], by_percent.get(item["id"], 0)) for item in in_total))
    base, extra = divmod(left, len(automatic)) if automatic else (0, 0)
    split = {item["id"]: base + (1 if index < extra else 0) for index, item in enumerate(automatic)}
    rows = []
    for item in items:
        own = item.get("units_per_guest")
        if item["id"] in typed:
            quantity, formula = typed[item["id"]], "כמות שהוזנה באירוע"
        elif item["id"] in percent:
            quantity = by_percent[item["id"]]
            formula = f"{percent[item['id']]:g}% {whole_label}"
        elif own is not None:
            quantity = math.ceil(guests * _exact(own))
            formula = f"{words_for(own, 'יחידות')} לכל סועד"
        else:
            quantity = split[item["id"]]
            formula = f"{words_for(config['per_guest'], 'קינוחים')} לכל סועד" + (f", מתחלק שווה בין {len(automatic)} סוגים" if len(automatic) > 1 else "")
            if left != total:
                formula += ", אחרי הקינוחים שנקבעה להם כמות"
        rows.append({"item": item, "quantity": quantity, "manual": item["id"] in typed,
                     "percent": percent.get(item["id"]), "formula": formula})
    return rows


def client_charge(config: dict, choice: dict | None, guests: int) -> dict:
    """What the client pays for the desserts: {"amount", "per_guest", "formula"}."""
    mode = config.get("pricing_mode") or "included"
    price = _exact(config.get("price"))
    guests = max(0, guests or 0)
    rows = quantities(config, choice, guests)
    if mode == "included" or not any(row["quantity"] for row in rows):
        return {"amount": 0.0, "per_guest": None, "formula": PRICING_LABELS["included"] if mode == "included" else ""}
    if mode == "per_guest":
        return {"amount": round(float(price * guests), 2), "per_guest": float(price),
                "formula": f"₪{float(price):g} לכל סועד"}
    if mode == "per_event":
        return {"amount": round(float(price), 2), "per_guest": None, "formula": PRICING_LABELS["per_event"]}
    amount = sum((row["quantity"] * _exact(row["item"].get("client_price")) for row in rows), Fraction(0))
    formula = "; ".join(f"{row['item']['name']}: {words_for(row['quantity'], 'יחידות')}, ₪{row['item']['client_price']:g} ליחידה"
                         for row in rows if row["quantity"] and row["item"].get("client_price"))
    return {"amount": round(float(amount), 2), "per_guest": None, "formula": formula}
