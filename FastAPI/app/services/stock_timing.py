"""When an approved event takes its stock (Settings, user 2026-12-10).

Modes, relative to the event's start (date + event_time):
  next_day – the day after the event (the original behaviour, default)
  before   – N hours before the event starts
  at       – when the event starts
  after    – N hours after the event starts
The event itself turns "הסתיים" once its start has passed and its deduction time has come.
Stored as one lookup_data row: category "stock_deduction_timing", value "<mode>|<hours>".
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from sqlalchemy.orm import Session

from app.models.lookup import LookupData
from app.utils.errors import AppException

CATEGORY = "stock_deduction_timing"
MODES = ("next_day", "before", "at", "after")
DEFAULT = {"mode": "next_day", "hours": 0}


def get_timing(db: Session) -> dict:
    row = db.query(LookupData).filter(LookupData.category == CATEGORY).first()
    if not row or "|" not in (row.value or ""):
        return dict(DEFAULT)
    mode, hours = row.value.split("|", 1)
    try:
        hours_value = max(0.0, float(hours))
    except ValueError:
        hours_value = 0.0
    return {"mode": mode if mode in MODES else DEFAULT["mode"], "hours": hours_value}


def set_timing(db: Session, mode: str, hours: float) -> dict:
    if mode not in MODES:
        raise AppException(422, "מועד הורדת מלאי לא מוכר")
    if hours is None or hours < 0 or hours > 24 * 14:
        raise AppException(422, "מספר השעות צריך להיות בין 0 ל־336")
    if mode in ("next_day", "at"):
        hours = 0
    row = db.query(LookupData).filter(LookupData.category == CATEGORY).first()
    value = f"{mode}|{float(hours):g}"
    if row:
        row.value = value
    else:
        db.add(LookupData(category=CATEGORY, value=value, display_order=0, is_default=0))
    db.commit()
    return get_timing(db)


def event_start(event) -> datetime | None:
    """The event's real start: its date plus event_time ("HH:MM"), else the stored date/time."""
    if not event.date:
        return None
    text = (event.event_time or "").strip()
    try:
        hour, minute = (int(p) for p in text.split(":")[:2])
        return datetime.combine(event.date.date(), time(hour, minute))
    except (ValueError, TypeError):
        return event.date


def deduction_due_at(event, timing: dict) -> datetime | None:
    start = event_start(event)
    if start is None:
        return None
    hours = timedelta(hours=timing.get("hours") or 0)
    mode = timing.get("mode")
    if mode == "before":
        return start - hours
    if mode == "at":
        return start
    if mode == "after":
        return start + hours
    return datetime.combine(start.date() + timedelta(days=1), time.min)  # next_day


def completion_due_at(event, timing: dict) -> datetime | None:
    due = deduction_due_at(event, timing)
    start = event_start(event)
    if due is None or start is None:
        return None
    return max(due, start)


def describe(timing: dict) -> str:
    hours = timing.get("hours") or 0
    return {
        "next_day": "המלאי יורד ביום שאחרי האירוע",
        "before": f"המלאי יורד {hours:g} שעות לפני תחילת האירוע",
        "at": "המלאי יורד בשעת תחילת האירוע",
        "after": f"המלאי יורד {hours:g} שעות אחרי תחילת האירוע",
    }.get(timing.get("mode"), "")
