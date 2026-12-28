"""calculation_config: the rows of the sweet table hold the dishes themselves (dish_ids) and not words to
look for in the dish name. User 2026-12-28. Every dish goes to the row its name matched until now, so no
quantity changes. Approved events keep the words inside their own snapshot."""
import json
from datetime import datetime

from alembic import op
import sqlalchemy as sa

revision = 'e1f2a3b4c5d7'
down_revision = 'd0e1f2a3b4c6'
branch_labels = None
depends_on = None

# The rows a system that never saved its Settings was using.
ORIGINAL = [
    ("pie", "פשטידות", "פשטיד", 0),
    ("blintz", "בלינצ'ס", "בלינצ", 1.5),
    ("tortilla", "טורטיה", "טורטי", 3),
    ("cigars", "סיגרים", "סיגר", 2),
    ("filo", "פילו", "פילו", 3),
    ("noodles", "נודלס", "נודל", 3),
    ("noodle_kugel", "קוגל איטריות", "קוגל איטר, קוגל אטר", 3),
    ("potato_kugel", 'קוגל תפו"א', "קוגל תפו", 3),
    ("cholent", "צ'ולנט / תפו\"א פיקנטי", "צולנט, צונט, חמין, תפו פיקנט", 3),
    ("rice", "אורז", "אורז", 3),
]


def _normal(text):
    for mark in ("׳", "'", "״", '"', "’"):
        text = text.replace(mark, "")
    return text


def _matches(keywords, name):
    name = _normal(name)
    return any(words and all(word in name for word in words)
               for words in (part.split() for part in _normal(keywords or "").split(",")))


def upgrade():
    db = op.get_bind()
    tables = set(sa.inspect(db).get_table_names())
    if not {"calculation_config", "dishes"} <= tables:
        return
    dishes = db.execute(sa.text("SELECT id, name FROM dishes WHERE is_deleted = 0 ORDER BY id")).fetchall()
    saved = db.execute(sa.text("SELECT id, payload FROM calculation_config ORDER BY id")).fetchall()

    def linked(rows):
        result = [{**{k: v for k, v in row.items() if k != "keywords"}, "dish_ids": list(row.get("dish_ids") or [])} for row in rows]
        for dish_id, name in dishes:
            index = next((i for i, row in enumerate(rows) if "keywords" in row and _matches(row["keywords"], name or "")), None)
            if index is not None:
                result[index]["dish_ids"].append(dish_id)
        return result

    original = [{"key": key, "name": name, "keywords": words, "portions_per_unit": amount} for key, name, words, amount in ORIGINAL]
    for row_id, payload in saved:
        payload = json.loads(payload) if isinstance(payload, str) else (payload or {})
        payload["sweet_dishes"] = linked(payload.get("sweet_dishes", original))
        db.execute(sa.text("UPDATE calculation_config SET payload = :payload WHERE id = :id"),
                   {"payload": json.dumps(payload), "id": row_id})
    if not saved:
        rows = linked(original)
        if any(row["dish_ids"] for row in rows):
            now = datetime.utcnow().isoformat(sep=" ")
            db.execute(sa.text("INSERT INTO calculation_config (payload, created_at, updated_at, is_deleted) "
                               "VALUES (:payload, :now, :now, 0)"), {"payload": json.dumps({"sweet_dishes": rows}), "now": now})


def downgrade():
    db = op.get_bind()
    words = {key: text for key, _, text, _ in ORIGINAL}
    names = dict(db.execute(sa.text("SELECT id, name FROM dishes")).fetchall())
    for row_id, payload in db.execute(sa.text("SELECT id, payload FROM calculation_config")).fetchall():
        payload = json.loads(payload) if isinstance(payload, str) else payload
        for row in payload.get("sweet_dishes", []):
            ids = row.pop("dish_ids", [])
            row["keywords"] = words.get(row["key"]) or ", ".join(names[i].replace(",", " ") for i in ids if i in names) or row["name"]
        db.execute(sa.text("UPDATE calculation_config SET payload = :payload WHERE id = :id"),
                   {"payload": json.dumps(payload), "id": row_id})
