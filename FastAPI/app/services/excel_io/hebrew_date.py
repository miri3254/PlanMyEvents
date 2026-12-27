"""Hebrew date of a day, as the event form writes it. The form computes it in the browser; an imported
event has no form, and its Hebrew date is printed on the documents."""
from __future__ import annotations

from datetime import date

_EPOCH = -1373427  # added to the days since year 1, it gives the day number of date.toordinal()
_MONTHS = ["תשרי", "חשון", "כסלו", "טבת", "שבט", "אדר", "ניסן", "אייר", "סיון", "תמוז", "אב", "אלול"]
_LEAP_MONTHS = _MONTHS[:5] + ["אדר א׳", "אדר ב׳"] + _MONTHS[6:]
_LETTERS = [(400, "ת"), (300, "ש"), (200, "ר"), (100, "ק"), (90, "צ"), (80, "פ"), (70, "ע"), (60, "ס"), (50, "נ"),
            (40, "מ"), (30, "ל"), (20, "כ"), (10, "י"), (9, "ט"), (8, "ח"), (7, "ז"), (6, "ו"), (5, "ה"), (4, "ד"),
            (3, "ג"), (2, "ב"), (1, "א")]


def _is_leap(year: int) -> bool:
    return (7 * year + 1) % 19 < 7


def _elapsed(year: int) -> int:
    """Days from the epoch to 1 Tishrei of the year, with the postponements."""
    months = (235 * year - 234) // 19
    parts = 12084 + 13753 * months
    day = 29 * months + parts // 25920
    return day + 1 if (3 * (day + 1)) % 7 < 3 else day


def _new_year(year: int) -> int:
    before, this, after = _elapsed(year - 1), _elapsed(year), _elapsed(year + 1)
    return _EPOCH + this + (2 if after - this == 356 else 1 if this - before == 382 else 0)


def _letters(number: int) -> str:
    text = ""
    while number:
        if number in (15, 16):
            text += "טו" if number == 15 else "טז"
            break
        value, letter = next(pair for pair in _LETTERS if pair[0] <= number)
        text += letter
        number -= value
    return f"{text}׳" if len(text) == 1 else f"{text[:-1]}״{text[-1]}"


def hebrew_date(day: date) -> str:
    number = date(day.year, day.month, day.day).toordinal()
    year = day.year + 3761
    while _new_year(year) > number:
        year -= 1
    start = _new_year(year)
    length = _new_year(year + 1) - start
    lengths = [30, 30 if length % 10 == 5 else 29, 29 if length % 10 == 3 else 30, 29, 30]
    lengths += [30, 29] if _is_leap(year) else [29]
    lengths += [30, 29, 30, 29, 30, 29]
    names = _LEAP_MONTHS if _is_leap(year) else _MONTHS
    left = number - start
    for name, days in zip(names, lengths):
        if left < days:
            return f"{_letters(left + 1)} {name} {_letters(year % 1000)}"
        left -= days
    raise ValueError(day)
