"""Product categories become an editable list (user 2026-12-27): products keep the category's text instead of
an enum name. "מוצרי בשר ועוף" gets the client's name "בשרים"; no product changes its place."""
from alembic import op
import sqlalchemy as sa

revision = 'a7b8c9d0e1f3'
down_revision = 'f6a7b8c9d0e1'
branch_labels = None
depends_on = None

NAMES = {
    'VEGETABLES': 'ירקות', 'DOUGH': 'בצק', 'LEAFY_HERBS': 'ירקות עלים ועשבי תיבול', 'FRUITS': 'פירות', 'LEGUMES': 'קטניות',
    'GRAINS': 'דגנים', 'PASTA_FLOURS': 'פסטה וקמחים', 'DRY': 'מוצרים יבשים', 'EGGS': 'ביצים', 'MEAT': 'בשרים', 'FISH': 'דגים',
    'DAIRY': 'מוצרי חלב', 'OILS_FATS': 'שמנים ושומנים', 'SPICES': 'תבלינים ואבקות מרק', 'SAUCES_SPREADS': 'רטבים ממרחים',
    'CANNED': 'שימורים', 'NUTS_SEEDS': 'אגוזים זרעים ופירות יבשים', 'BAKING_SWEETS': 'אפייה קינוחים וממתיקים', 'LIQUIDS': 'נוזלים',
    'DRINKS': 'שתיה', 'CLEANING': 'ניקיון ועזרים', 'OTHER': 'אחר', 'FROZEN': 'קפואים',
}


def _replace(pairs):
    for old, new in pairs:
        op.execute(sa.text('UPDATE products SET category = :new WHERE category = :old').bindparams(new=new, old=old))


def upgrade():
    # SQLite does not enforce the length of a text column, so the table itself is not rebuilt.
    _replace(NAMES.items())


def downgrade():
    _replace((new, old) for old, new in NAMES.items())
    known = ', '.join(f"'{name}'" for name in NAMES)
    op.execute(f"UPDATE products SET category = 'OTHER' WHERE category NOT IN ({known})")
