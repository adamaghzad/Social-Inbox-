"""Journal historical CV extraction so category rollback can reverse its own changes."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("job_items", sa.Column("extraction_snapshot", sa.JSON(), nullable=False, server_default="{}"))


def downgrade():
    op.drop_column("job_items", "extraction_snapshot")
