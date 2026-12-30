"""A dish can be of the type "מגש אירוח", with how many guests or portions one tray has (user 2026-12-30).
The type is added to the list of a system that already keeps its own list of dish types. Additive only."""
from alembic import op
import sqlalchemy as sa

revision = 'd6e7f8a9b0c2'
down_revision = 'c5d6e7f8a9b1'
branch_labels = None
depends_on = None

TYPE = "מגש אירוח"


def upgrade():
    db = op.get_bind()
    tables = set(sa.inspect(db).get_table_names())
    columns = {c["name"] for c in sa.inspect(db).get_columns("dishes")}
    if "tray_guests" not in columns:
        op.add_column("dishes", sa.Column("tray_guests", sa.String(30), nullable=True))
    if "tray_portions" not in columns:
        op.add_column("dishes", sa.Column("tray_portions", sa.Integer(), nullable=True))
    if "lookup_data" not in tables:
        return
    lookup = sa.Table("lookup_data", sa.MetaData(), autoload_with=db)
    rows = db.execute(sa.select(lookup.c.value, lookup.c.display_order).where(lookup.c.category == "dish_types")).fetchall()
    if rows and TYPE not in [value for value, _ in rows]:  # without rows the list of the program is used
        db.execute(lookup.insert().values(category="dish_types", value=TYPE, is_default=0,
                                          display_order=max(order or 0 for _, order in rows) + 1))


def downgrade():
    op.drop_column("dishes", "tray_portions")
    op.drop_column("dishes", "tray_guests")
