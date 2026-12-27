"""A small database of the "previous system" for the test: python seed.py BACKEND_DIR FILE
It is one version old and stays open until stdin closes, so part of the data is still in the -wal file."""
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import sys

backend, target = Path(sys.argv[1]), Path(sys.argv[2])
target.parent.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{target}"
os.environ["LOG_FILE"] = str(target.parent / "app.log")
sys.path.insert(0, str(backend))

from alembic import command  # noqa: E402
from app.db import upgrade  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.engine import engine  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
import app.models  # noqa: E402,F401
from app.core.enums import UnitType  # noqa: E402
from app.models.dish import Dish  # noqa: E402
from app.models.event import Event, EventDish  # noqa: E402
from app.models.menu import MenuTemplate  # noqa: E402
from app.models.product import Product  # noqa: E402

Base.metadata.create_all(bind=engine)
command.stamp(upgrade._config(target), "head")
with SessionLocal() as db:
    dish = Dish(name="שניצל בדיקה", serving_size=1)
    db.add_all([dish, MenuTemplate(name="תפריט בדיקה", menu_type="תפריט בדיקה", kosher_type="בשרי", base_price_per_guest=100),
                Product(name="קמח בדיקה", unit=UnitType.UNIT, quantity_in_stock=3, package_quantity=1)])
    db.flush()
    event = Event(name="אירוע בדיקה", date=datetime(2030, 1, 6, 19), guest_count=80, menu_type="תפריט בדיקה")
    db.add(event)
    db.flush()
    db.add(EventDish(event_id=event.id, dish_id=dish.id, quantity=1))
    db.commit()
engine.dispose()
command.downgrade(upgrade._config(target), "-1")

late = sqlite3.connect(target)
late.execute("PRAGMA journal_mode = WAL")
late.execute("PRAGMA wal_autocheckpoint = 0")
late.execute("UPDATE products SET name = 'קמח שנשמר ברגע האחרון'")
late.commit()
print("READY", flush=True)
sys.stdin.read()
late.close()
