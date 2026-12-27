"""Create 10 demo events (draft) through the running API, after backing up the DB.

Usage (server must run on :8000):
  .venv/Scripts/python.exe scripts/create_demo_events.py --hdates <hdates.json> [--apply]
Without --apply it only prints the plan. Events stay טיוטה: no stock deduction, no tool reservations.
"""
import argparse
import json
import sqlite3
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

API = "http://127.0.0.1:8000/api"
DB = Path(__file__).resolve().parents[1] / "data" / "planmyevents.db"
BACKUPS = DB.parent / "backups"

# per-category pick count by Hebrew category name (None = all)
PICKS = {"סלטים": 4, "ראשונות": 2, "תוספות": 2, "עיקריות": 2, "קינוחים": 2}

EVENTS = [
    dict(date="2026-09-10", time="19:00", cat="בר מצווה", family="כהן", menu=8, guests=150, city="בני ברק",
         address="רחוב רבי עקיבא 120", venue="אולמי הנסיכה", floor=1, elevator=True,
         owners=[("משה כהן", "050-1234567"), ("רחל כהן", "052-7654321")], contact=("יוסי כהן", "054-1112233"),
         hall=("אבי מנהל אולם", "03-5701234"), dishware="כלים אמיתיים",
         sides=[("גברים", 90, "ארוכים"), ("נשים", 60, "עגולים")], notes="בר מצווה לבן הבכור. מנה ללא גלוטן לשני אורחים."),
    dict(date="2026-09-25", time="18:30", cat="שבת", family="לוי", menu=10, guests=80, city="ירושלים",
         address="רחוב בר אילן 15", venue="בית משפחת לוי", floor=3, elevator=False,
         owners=[("דוד לוי", "050-2223344")], contact=("דוד לוי", "050-2223344"),
         hall=None, dishware="חד פעמי",
         sides=[("משפחה", 80, "ארוכים")], notes="סעודת ליל שבת משפחתית. משלוח עד 13:00 ביום שישי."),
    dict(date="2026-10-08", time="19:30", cat="אירוסים", family="פרידמן", menu=9, guests=90, city="אלעד",
         address="רחוב רבי יהודה הנשיא 8", venue="אולם שמחות אלעד", floor=0, elevator=False,
         owners=[("שמעון פרידמן", "053-3334455"), ("חיה פרידמן", "058-5556677")], contact=("שמעון פרידמן", "053-3334455"),
         hall=("משה אחראי אולם", "03-9001122"), dishware="חד פעמי",
         sides=[("גברים", 50, "ארוכים"), ("נשים", 40, "עגולים")], notes="אירוסי הבת. צריך שולחן כיבוד בכניסה."),
    dict(date="2026-10-22", time="20:00", cat="שבע ברכות", family="גולדברג", menu=11, guests=70, city="בית שמש",
         address="רחוב נהר הירדן 22", venue="בית הכנסת אוהל משה", floor=-1, elevator=True,
         owners=[("אהרן גולדברג", "052-4445566")], contact=("שרה גולדברג", "054-6667788"),
         hall=("גבאי בית הכנסת", "02-9912345"), dishware="כלים אמיתיים",
         sides=[("גברים", 40, "ארוכים"), ("נשים", 30, "ארוכים")], notes="שבע ברכות ביום הרביעי. החתן והכלה ישבו בראש השולחן."),
    dict(date="2026-11-05", time="17:00", cat="אירוע מתוק", family="וייס", menu=12, guests=60, city="מודיעין עילית",
         address="רחוב אבני נזר 40", venue="גן אירועים הדקל", floor=0, elevator=False,
         owners=[("מרים וייס", "050-7778899")], contact=("מרים וייס", "050-7778899"),
         hall=("נחום בעל הגן", "08-9745566"), dishware="חד פעמי",
         sides=[("מעורב", 60, "עגולים")], notes="שולחן מתוק לאירוע הודיה. עיצוב בגווני זהב."),
    dict(date="2026-11-19", time="19:00", cat="בר מצווה", family="רוזנברג", menu=9, guests=180, city="פתח תקווה",
         address="רחוב ההסתדרות 55", venue="אולמי גלי", floor=2, elevator=True,
         owners=[("יעקב רוזנברג", "054-8889900"), ("לאה רוזנברג", "052-9990011")], contact=("יעקב רוזנברג", "054-8889900"),
         hall=("ציון מנהל אירועים", "03-9301234"), dishware="כלים אמיתיים",
         sides=[("גברים", 100, "ארוכים"), ("נשים", 80, "עגולים")], notes="בר מצווה. 10 מנות ילדים בנפרד."),
    dict(date="2026-11-28", time="12:00", cat="שבת", family="שפירא", menu=15, guests=75, city="בני ברק",
         address="רחוב חזון איש 30", venue="בית הכנסת זכרון מאיר", floor=0, elevator=False,
         owners=[("ישראל שפירא", "053-1231231")], contact=("נתן שפירא", "058-3213213"),
         hall=("גבאי", "03-6181818"), dishware="חד פעמי",
         sides=[("גברים", 45, "ארוכים"), ("נשים", 30, "ארוכים")], notes="קידושא רבא אחרי התפילה. משלוח ביום שישי, חימום על פלטה."),
    dict(date="2026-12-03", time="19:30", cat="אירוסים", family="קליין", menu=8, guests=100, city="רמת גן",
         address="רחוב ז'בוטינסקי 90", venue="אולם מגדל השמחות", floor=5, elevator=True,
         owners=[("ברוך קליין", "050-4564564"), ("אסתר קליין", "052-6546546")], contact=("ברוך קליין", "050-4564564"),
         hall=("רונן מנהל אולם", "03-6123456"), dishware="חד פעמי",
         sides=[("גברים", 55, "ארוכים"), ("נשים", 45, "עגולים")], notes="אירוסין. החניה בחניון הבניין בקומה מינוס 2."),
    dict(date="2026-12-06", time="17:30", cat="אירוע מתוק", family="הורוביץ", menu=13, guests=50, city="ירושלים",
         address="רחוב סורוצקין 12", venue="בית משפחת הורוביץ", floor=4, elevator=True,
         owners=[("פנינה הורוביץ", "054-7897897")], contact=("פנינה הורוביץ", "054-7897897"),
         hall=None, dishware="חד פעמי",
         sides=[("מעורב", 50, "עגולים")], notes="מסיבת חנוכה משפחתית. סופגניות מסופקות על ידי הלקוח."),
    dict(date="2026-12-12", time="12:00", cat="שבע ברכות", family="אדלר", menu=14, guests=85, city="אלעד",
         address="רחוב שמעון הצדיק 3", venue="אולם בית יעקב", floor=1, elevator=False,
         owners=[("מנחם אדלר", "050-9879879"), ("גיטי אדלר", "053-7417417")], contact=("מנחם אדלר", "050-9879879"),
         hall=("אחראית אולם", "03-9071234"), dishware="כלים אמיתיים",
         sides=[("גברים", 45, "ארוכים"), ("נשים", 40, "ארוכים")], notes="שבע ברכות בסעודת שבת בבוקר. משלוח ביום שישי."),
]


def call(method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as res:
        return json.loads(res.read().decode("utf-8"))


def pick_dishes(menu):
    rows = []
    for cat in menu["categories"]:
        maps = cat["dish_mappings"]
        n = cat["quota"] or PICKS.get(cat["name_hebrew"])
        for m in maps[: n or len(maps)]:
            rows.append({"dish_id": m["dish_id"], "category_id": cat["id"], "quantity": 1})
    return rows


def backup():
    BACKUPS.mkdir(exist_ok=True)
    target = BACKUPS / f"planmyevents_{datetime.now():%Y-%m-%d_%H%M%S}_before_demo_events.db"
    src, dst = sqlite3.connect(DB), sqlite3.connect(target)
    src.backup(dst)
    dst.close(); src.close()
    return target


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--hdates", required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    hdates = json.loads(Path(args.hdates).read_text(encoding="utf-8"))

    plans = []
    for e in EVENTS:
        menu = call("GET", f"/menus/{e['menu']}")
        dishes = pick_dishes(menu)
        plans.append((e, menu, dishes))
        print(f"{e['date']} {e['cat']} {e['family']} | {menu['name']} | {e['guests']} אורחים | {len(dishes)} מנות")
    if not args.apply:
        print("dry-run; pass --apply to create")
        return

    print("backup:", backup())
    for e, menu, dishes in plans:
        real = e["dishware"] == "כלים אמיתיים"
        payload = {
            "name": f"{e['cat']} {e['family']}",
            "event_category": e["cat"],
            "menu_type": menu["name"],
            "date": f"{e['date']}T{e['time']}:00",
            "event_time": e["time"],
            "hebrew_date": hdates[e["date"]],
            "address": e["address"],
            "city": e["city"],
            "guest_count": e["guests"],
            "is_real_dishes": real,
            "notes": e["notes"],
            "owners": [{"name": n, "phone": p, "order": i} for i, (n, p) in enumerate(e["owners"])],
            "venue_name": e["venue"],
            "floor": e["floor"],
            "has_elevator": e["elevator"],
            "onsite_contact_name": e["contact"][0],
            "onsite_contact_phone": e["contact"][1],
            "hall_owner_name": e["hall"][0] if e["hall"] else None,
            "hall_owner_phone": e["hall"][1] if e["hall"] else None,
            "has_nearby_parking": True,
            "has_back_entrance": e["floor"] in (0, -1),
            "requires_carts": e["guests"] >= 100,
            "access_notes": "כניסת ספקים מהצד האחורי" if e["floor"] in (0, -1) else "עלייה במעלית משא" if e["elevator"] else "מדרגות, להביא עגלה",
            "seating_sides": [{"side": s, "places": p, "arrangement": a} for s, p, a in e["sides"]],
            "dishware_type": e["dishware"],
            "delivery_contents_notes": "מגשים מכוסים, רטבים בנפרד",
            "last_minute_items": "לחמניות טריות, ירק טרי לקישוט",
            "equipment_dropoff_location": "מטבחון האולם" if e["hall"] else "מטבח הבית",
            "check_refrigerator": True,
            "check_hot_plate": True,
            "put_in_refrigerator": True,
            "put_on_hot_plate": e["cat"] == "שבת" or e["time"] == "12:00",
            "count_boxes": True,
            "check_drinks": True,
            "check_rolls": True,
        }
        ev = call("POST", "/events", payload)
        res = call("POST", f"/events/{ev['id']}/dishes/bulk", {"dishes": dishes, "is_draft": False, "replace": True})
        print(f"created #{ev['id']} {payload['name']} dishes: {res.get('count', res)}")


if __name__ == "__main__":
    main()
