"""Bind exact rendered template parameters to the draft version."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("drafts", sa.Column("template", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("drafts", "template")
