"""Read-only: which events had their stock taken more than once, before the 2026-12-26 fix.

The dashboard asked for several things at once, and each request took the stock of an event that was due.
Every automatic deduction left a row in audit_logs, so the affected events and items can be listed.
Nothing is changed. The amounts cannot be corrected safely from here: count the listed items instead.

    .venv\\Scripts\\python.exe scripts/check_double_deductions.py [path to a database]
"""
import json
from pathlib import Path
import sqlite3
import sys

DEFAULT = Path(__file__).resolve().parents[1] / "data" / "planmyevents.db"


def find(conn: sqlite3.Connection) -> list[dict]:
    """Events with two deductions and no return of the stock between them."""
    rows = conn.execute("SELECT entity_id, details, created_at FROM audit_logs WHERE entity_type = 'event' ORDER BY id")
    open_since: dict[int, bool] = {}
    extra: dict[int, int] = {}
    for event_id, details, _ in rows:
        details = (json.loads(details) if details else None) or {}
        if "restored_stock" in details or details.get("to") in ("טיוטה", "בוטל"):  # the stock came back
            open_since[event_id] = False
        if details.get("stock_deducted"):
            if open_since.get(event_id):
                extra[event_id] = extra.get(event_id, 0) + 1
            open_since[event_id] = True
    result = []
    for event_id, times in extra.items():
        row = conn.execute("SELECT name, date, stock_plan FROM events WHERE id = ?", (event_id,)).fetchone()
        if not row:
            continue
        plan = json.loads(row[2]) if row[2] else {}
        taken = (plan or {}).get("deducted") or {}
        names = []
        for kind, table in (("products", "products"), ("tools", "tools")):
            for key in taken.get(kind) or {}:
                found = conn.execute(f"SELECT name FROM {table} WHERE id = ?", (int(key),)).fetchone()
                names.append(found[0] if found else f"#{key}")
        result.append({"id": event_id, "name": row[0], "date": str(row[1])[:10], "extra": times, "items": sorted(set(names))})
    return result


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    if not path.is_file():
        raise SystemExit(f"Database not found: {path}")
    conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        events = find(conn)
    finally:
        conn.close()
    if not events:
        print("לא נמצאו אירועים שהמלאי שלהם ירד יותר מפעם אחת.")
        return
    for event in events:
        print(f"אירוע {event['id']} – {event['name']} ({event['date']}): המלאי ירד {event['extra'] + 1} פעמים")
    items = sorted({name for event in events for name in event["items"]})
    print(f"\nכדאי לספור במלאי {len(items)} פריטים:")
    for name in items:
        print(" -", name)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
