"""How a quantity is explained to the caterer (user 2026-12-30): a plain sentence, never a calculation such as
"120 × 1 × 70 / 8 / 2". Example: "70 מ״ל לכל 8 סועדים, חצי כמות בשולחן מתוק"."""
import re

from app.services.calculation_config import text


SET_PLACE = "סועד שעורכים לו מקום"  # on a sweet table places are set only for a part of the guests


def amount(value, unit: str) -> str:
    one = {"יחידות": "יחידה אחת", "חבילה": "חבילה אחת", "לחמניות": "לחמנייה אחת", "מגשים": "מגש אחד", "קערות": "קערה אחת",
           "קינוחים": "קינוח אחד"}
    return one[unit] if float(value) == 1 and unit in one else f"{text(value)} {unit}".strip()


def every(guests, who: str = "סועדים") -> str:
    """לכל 8 סועדים / לכל סועד"""
    one = {"סועדים": "סועד", "מקומות ערוכים": SET_PLACE, "שולחנות": "שולחן", "מלצרים": "מלצר"}
    return f"לכל {one.get(who, who)}" if float(guests) == 1 else f"לכל {text(guests)} {who}"


def times(multiplier) -> str:
    return "" if float(multiplier) == 1 else f", כפול {text(multiplier)}"


def part_of_guests(share) -> str:
    return "" if float(share) == 1 else f", ל־{text(float(share) * 100)}% מהסועדים"


def sweet_part(share) -> str:
    if float(share) == 1:
        return ""
    return ", חצי כמות בשולחן מתוק" if float(share) == 0.5 else f", {text(float(share) * 100)}% מהכמות בשולחן מתוק"


# ── events that were approved when the text was still a calculation ──
_N = r"(\d+(?:\.\d+)?)"


def _garnish(m, unit):
    return f"{amount(m[3], unit)} {every(m[4])}{part_of_guests(m[2])}" + (", חצי כמות בשולחן מתוק" if m[5] else sweet_part(m[6] or 1))


def _drink(m, unit):
    return f"בקבוק {every(m[1])}{times(m[2] or 1)}" + (", בעיגול למטה" if m[3] == "למטה" else "")


_OLD = [(re.compile(pattern), words) for pattern, words in [
    (rf"{_N} × {_N} × {_N} / {_N}(?:( / 2)| × {_N})?", _garnish),
    (rf"מנות / {_N}(?: \* {_N})?; עיגול (למעלה|למטה)", _drink),
    (rf"עיגול \S+?\(מנות \* {_N}(?: \* {_N})?\)", lambda m, unit: f"{amount(m[1], 'לחמניות')} לכל סועד{times(m[2] or 1)}"),
    (rf"עיגול \S+?\(מנות / {_N}(?: \* {_N})?\) = \d+; ספייר: מפה אחת לכל {_N} = (\d+); (.+)",
     lambda m, unit: f"מפה {every(m[1])}{times(m[2] or 1)}, ועוד {m[4]} ספייר; {m[5]}"),
    (rf"{_N} / {_N},? (?:עיגול .+|בלי עיגול)", lambda m, unit: f"חבילה אחת {every(m[2])}"),
    (rf"מנות / {_N}(; מתחלק .+| × .+)?", lambda m, unit: f"יחידה אחת {every(m[1])}{m[2] if (m[2] or '').startswith(';') else ''}"),
    (rf"סועדים / {_N} ([^,;]+)(?:, .*)?", lambda m, unit: f"{amount(1, m[2])} {every(m[1])}"),
    (rf"סועדים / {_N}, לפי התפריט(.*)", lambda m, unit: f"יחידה אחת {every(m[1])}, לפי התפריט{m[2]}"),
    (rf"סועדים × {_N} לסועד, לפי התפריט(.*)", lambda m, unit: f"{amount(m[1], 'יחידות')} לכל סועד, לפי התפריט{m[2]}"),
    (rf"סועדים × {_N} לסועד מהקטגוריה (.+?), לפי התפריט(.*)",
     lambda m, unit: f"{amount(m[1], 'יחידות')} לכל סועד מכל המנות של {m[2]}, לפי התפריט{m[3]}"),
    (rf"סועדים × {_N} מנות לאדם(.*)", lambda m, unit: f"{amount(m[1], 'יחידות')} לכל סועד מכל המגשים{m[2]}"),
    (rf"{_N} מגשים × {_N} יחידות", lambda m, unit: f"{amount(m[1], 'מגשים')}, {amount(m[2], 'יחידות')} בכל מגש"),
    (rf"עיגול למעלה\(סועדים × {_N}\) = \d+; חלוקה שווה בין (\d+) סוגים.*",
     lambda m, unit: f"{amount(m[1], 'יחידות')} לכל סועד" + (f", מתחלק שווה בין {m[2]} סוגים" if m[2] != "1" else "")),
    (rf"עיגול למעלה\(סועדים × {_N}\) = \d+", lambda m, unit: f"{amount(m[1], 'יחידות')} לכל סועד"),
    (rf"עיגול למעלה\((.+?) × {_N}%\) = \d+", lambda m, unit: f"{m[2]}% מ{'ה' if m[1] == 'סועדים' else '־'}{m[1]}"),
    (rf"{_N} (סועדים|מקומות ערוכים) × {_N}", lambda m, unit: f"{text(m[3])} {every(1, m[2])}"),
    (rf"{_N} שולחנות ערוכים × {_N}", lambda m, unit: f"{text(m[2])} לכל שולחן"),
    (rf"{_N} קבוצות של עד {_N} (סועדים|מקומות) × {_N}", lambda m, unit: f"{text(m[4])} {every(m[2], m[3])}"),
    (rf"(?:כלי לכל שולחן ערוך) × {_N}", lambda m, unit: f"{m[1]} לכל שולחן"),
    (rf"לפי מקומות ערוכים × {_N}", lambda m, unit: f"{m[1]} לכל {SET_PLACE}"),
    (rf"לפי סועדים × {_N}", lambda m, unit: f"{m[1]} לכל סועד"),
    (rf"לפי שולחנות × {_N}", lambda m, unit: f"{m[1]} לכל שולחן"),
    (rf"לפי יחידות מנה × {_N}", lambda m, unit: f"{m[1]} לכל יחידה של המנה"),
    (rf"לאירוע × {_N}", lambda m, unit: f"{m[1]} לאירוע"),
    (rf"{_N} (לשולחן|למלצר|לסועד) × \d+(.*)", lambda m, unit: f"{m[1]} לכל {m[2][1:]}{m[3]}"),
    (rf"סכום העסקה ([\d.,]+) × {_N}% × מע״מ {_N}; (\d+) תשלומים",
     lambda m, unit: f"{m[2]}% מסכום העסקה (₪{m[1]}), ועוד מע״מ; {m[4]} תשלומים"),
]]


def old_label(label: str | None, unit: str = "יחידות") -> str | None:
    """The text of a row that was approved earlier, in plain words. A text that is not a calculation stays as it is."""
    prefix, rest = "", label or ""
    if rest.startswith("פריט קבוע: "):
        prefix, rest = "פריט קבוע: ", rest[len("פריט קבוע: "):]
    for pattern, words in _OLD:
        found = pattern.fullmatch(rest)
        if found:
            return prefix + words(found, unit)
    return label


def with_old_labels(rows: list[dict], garnishes: list[dict] = ()) -> list[dict]:
    """Rows of an approved event; only the explanations change, never the quantities. A garnish was calculated in
    the unit of its Settings row, and the row itself may already be in the unit of the stock (70 מ״ל, 1.05 ליטר)."""
    units = {garnish["key"]: garnish["unit"] for garnish in garnishes}

    def plain(row: dict, unit: str) -> dict:
        return {**row, "formula_label": old_label(row.get("formula_label"), unit)} if row.get("formula_label") else row

    result = []
    for row in rows:
        details = row.get("details") or {}
        unit = units.get(details["formula_key"], "") if details.get("formula_key") else row.get("unit") or "יחידות"
        parts = details.get("contributions")
        row = plain(row, unit)
        if parts:
            row = {**row, "details": {**details, "contributions": [plain(part, unit) for part in parts]}}
        result.append(row)
    return result
