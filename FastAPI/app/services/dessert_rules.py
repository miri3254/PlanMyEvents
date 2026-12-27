"""Dessert quantities and client charge (pure; user 2026-12-26: everything is editable in Settings).

config  = {"per_guest", "pricing_mode", "price", "items": [{"id", "name", "product_id", "units_per_guest",
           "client_price", "is_default"}]}
choice  = {"selected": [ids] | None, "quantities": {"<id>": units}} of one event; None = the default desserts.

Quantity: ceil(guests × per_guest) is shared as equally as possible between the chosen desserts, the
remainder to the first ones (70 × 1.5 = 105 = 27/26/26/26). A dessert with its own units_per_guest is
counted apart, on top of the shared total. A quantity typed in the event replaces the computed one, and
the other shared desserts split what is left of the total.
"""
from __future__ import annotations

import math
from fractions import Fraction

PRICING_LABELS = {
    "included": "כלול במחיר התפריט",
    "per_guest": "מחיר לסועד",
    "per_unit": "מחיר ליחידה",
    "per_event": "מחיר קבוע לאירוע",
}

# The rule used until 2026-12-26 (caterer list, user 2026-11-24). Starting point of the Settings screen,
# and still the rule of events that were approved before the desserts became editable.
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


def selected_ids(config: dict, choice: dict | None) -> list[int]:
    chosen = (choice or {}).get("selected")
    if chosen is None:
        return [item["id"] for item in config["items"] if item.get("is_default", True)]
    wanted = set(chosen)
    return [item["id"] for item in config["items"] if item["id"] in wanted]


def quantities(config: dict, choice: dict | None, guests: int) -> list[dict]:
    """One row per chosen dessert: {"item", "quantity", "manual", "formula"}."""
    ids = set(selected_ids(config, choice))
    items = [item for item in config["items"] if item["id"] in ids]
    typed = {int(key): int(value) for key, value in ((choice or {}).get("quantities") or {}).items() if value is not None}
    total = shared_total(config, guests)
    shared = [item for item in items if item.get("units_per_guest") is None]
    automatic = [item for item in shared if item["id"] not in typed]
    left = max(0, total - sum(typed[item["id"]] for item in shared if item["id"] in typed))
    base, extra = divmod(left, len(automatic)) if automatic else (0, 0)
    split = {item["id"]: base + (1 if index < extra else 0) for index, item in enumerate(automatic)}
    rows = []
    for item in items:
        own = item.get("units_per_guest")
        if item["id"] in typed:
            quantity, formula = typed[item["id"]], "כמות שהוזנה באירוע"
        elif own is not None:
            quantity = math.ceil(max(0, guests or 0) * _exact(own))
            formula = f"עיגול למעלה(סועדים × {own:g}) = {quantity}"
        else:
            quantity = split[item["id"]]
            formula = f"עיגול למעלה(סועדים × {config['per_guest']:g}) = {total}; חלוקה שווה בין {len(automatic)} סוגים"
            if left != total:
                formula += f" אחרי הכמויות שהוזנו ({left})"
        rows.append({"item": item, "quantity": quantity, "manual": item["id"] in typed, "formula": formula})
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
                "formula": f"{guests} סועדים × ₪{float(price):g}"}
    if mode == "per_event":
        return {"amount": round(float(price), 2), "per_guest": None, "formula": PRICING_LABELS["per_event"]}
    amount = sum((row["quantity"] * _exact(row["item"].get("client_price")) for row in rows), Fraction(0))
    formula = " + ".join(f"{row['item']['name']} {row['quantity']} × ₪{row['item']['client_price']:g}"
                         for row in rows if row["quantity"] and row["item"].get("client_price"))
    return {"amount": round(float(amount), 2), "per_guest": None, "formula": formula}
