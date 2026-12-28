"""menu_templates.tray_tablecloths: the tablecloths of every event of a tray menu; null = the Settings default.
User 2026-12-28. Additive only."""
from alembic import op
import sqlalchemy as sa

revision = 'b8c9d0e1f2a4'
down_revision = 'a7b8c9d0e1f3'
branch_labels = None
depends_on = None


def upgrade():
    if 'tray_tablecloths' not in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('menu_templates')}:
        op.add_column('menu_templates', sa.Column('tray_tablecloths', sa.Integer(), nullable=True))


def downgrade():
    op.drop_column('menu_templates', 'tray_tablecloths')
