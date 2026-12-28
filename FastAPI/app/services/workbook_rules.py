"""Garnishes, sauces and salads by the client's workbook, and the credit clearing fee.

The numbers are edited in Settings (calculation_config.py); nothing typed is ever evaluated as code.
Fractional bowls are intentional for food; whole serving vessels use another basis.
"""
from fractions import Fraction
from decimal import Decimal, ROUND_HALF_UP

from app.services.calculation_config import DEFAULTS, number, rounded, text

_SHEETS = {"תוספות ורטבים": "חישוב תוספות לסלטים ומנות", "סלטים חיים": "חישוב סלטים חיים",
           "סלטים לשליחה": "חישוב כמות סלטים לשליחה לאירוע"}
_CELLS = {"salad_liters": "C3:C4", "salad_women_liters": "C8:C9"}
_CELLS.update({key: f"F{row}/H{row}" for key, row in {
    "pecan": 5, "gala": 6, "cranberry_almond": 7, "blanched_almond": 8, "almond_sesame": 9, "munchies": 10,
    "pine_nuts": 11, "rice_topping": 12, "snacks": 13, "citrus_sauce": 18, "soy_sauce": 19, "mayo_sauce": 20}.items()})
_CELLS.update({f"fresh_{key}": f"{column}5/{column}6" for key, column in {
    "iceberg": "C", "lettuce": "D", "purple_cabbage": "E", "white_cabbage": "F", "cherry": "G", "green_onion": "H",
    "parsley": "I", "mushrooms": "J", "sprouts": "K"}.items()})

_BUILT_IN = {rule["key"]: rule for rule in DEFAULTS["garnishes"]}


def presets(config: dict | None = None) -> dict[str, dict]:
    return {rule["key"]: {**rule, "sheet": _SHEETS.get(rule["group"]), "cell": _CELLS.get(rule["key"])}
            for rule in (config or DEFAULTS)["garnishes"]}


def _value(key: str, field: str, params: dict, rule: dict):
    """A dish's own number wins. The dish card used to store a copy of the built-in number, so a value
    that still equals the built-in one follows Settings."""
    typed = params.get(field)
    built_in = _BUILT_IN.get(key, {}).get(field)
    if typed is None or typed == built_in or (typed == "" and field != "unit"):
        return rule[field]
    return typed


def calculate_preset(key, guests, profile, params=None, config: dict | None = None):
    config = config or DEFAULTS
    rule, params = presets(config)[key], params or {}
    factor, divisor, audience = (number(_value(key, field, params, rule)) for field in ("factor", "divisor", "audience_fraction"))
    if factor < 0 or divisor <= 0 or not 0 <= audience <= 1:
        raise ValueError("Invalid workbook factor, divisor or audience fraction")
    share = number(config["tables"]["sweet_share"]) if profile == "sweet" else Fraction(1)
    raw = Fraction(max(0, guests)) * audience * factor / divisor * share
    unit = _value(key, "unit", params, rule)
    quantity = rounded(raw, "up" if params.get("round_up") else config["rounding"]["garnishes"])
    formula = f"{guests} × {text(audience)} × {text(factor)} / {text(divisor)}"
    if share != 1:
        formula += " / 2" if share == Fraction(1, 2) else f" × {text(share)}"
    return quantity, float(raw), unit, formula


def vat_multiplier(config: dict | None = None) -> float:
    return round(1 + float((config or DEFAULTS)["fees"]["vat_percent"]) / 100, 6)


def clearing_rate(settings, config: dict | None = None):
    override = getattr(settings, "credit_card_rate", None)
    return float(override if override is not None else (config or DEFAULTS)["fees"]["percent"])


def clearing_fee(amount, settings, config: dict | None = None):
    vat = getattr(settings, "credit_card_vat_multiplier", None) or vat_multiplier(config)
    return float((Decimal(str(amount or 0)) * Decimal(str(clearing_rate(settings, config))) / 100 * Decimal(str(vat))).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))

# Only mass↔mass and volume↔volume conversions are implicit. No density guesses.
UNIT_SCALE = {'גרם': ('mass', 1), 'ק״ג': ('mass', 1000), 'ק"ג': ('mass', 1000),
              'מ״ל': ('volume', 1), 'מ"ל': ('volume', 1), 'ליטר': ('volume', 1000)}
def convert_quantity(quantity, source_unit, target_unit):
    if source_unit == target_unit:
        return quantity
    source, target = UNIT_SCALE.get(source_unit), UNIT_SCALE.get(target_unit)
    if source and target and source[0] == target[0]:
        return quantity * source[1] / target[1]
    return None
