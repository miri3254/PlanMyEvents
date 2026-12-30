"""Tablecloths follow the number of tables (user 2026-12-30): the separate number of guests for one tablecloth is
gone. A category that had 0 there, no tablecloths, keeps having none. Approved events keep their own numbers."""
import json

from alembic import op
import sqlalchemy as sa

revision = 'c5d6e7f8a9b1'
down_revision = 'b4c5d6e7f8a0'
branch_labels = None
depends_on = None


def _payloads(db):
    if "calculation_config" not in sa.inspect(db).get_table_names():
        return
    for row_id, payload in db.execute(sa.text("SELECT id, payload FROM calculation_config")).fetchall():
        payload = json.loads(payload) if isinstance(payload, str) else payload
        if payload and payload.get("tablecloths"):
            yield row_id, payload, payload["tablecloths"]


def _save(db, row_id, payload):
    db.execute(sa.text("UPDATE calculation_config SET payload = :payload WHERE id = :id"),
               {"id": row_id, "payload": json.dumps(payload, ensure_ascii=False)})


def upgrade():
    db = op.get_bind()
    for row_id, payload, cloths in list(_payloads(db)):
        for key, portions in (cloths.pop("portions_per_cloth", None) or {}).items():
            if not portions:
                cloths.setdefault("multipliers", {})[key] = 0
        _save(db, row_id, payload)


def downgrade():
    db = op.get_bind()
    for row_id, payload, cloths in list(_payloads(db)):
        kinds = {row["key"]: row["kind"] for row in payload.get("menu_rows") or []}
        cloths["portions_per_cloth"] = {key: 16 if kinds.get(key, key) == "sweet" else 8 for key in cloths.get("multipliers") or {}}
        _save(db, row_id, payload)
