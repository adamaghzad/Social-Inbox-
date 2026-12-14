"""Verified physical Meta identities cannot route to two active organizations."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("connected_accounts", sa.Column("identity_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("CREATE UNIQUE INDEX uq_meta_active_identity ON connected_accounts (channel, external_id) "
               "WHERE enabled = true AND identity_verified = true AND channel IN ('whatsapp','facebook')")


def downgrade():
    op.drop_index("uq_meta_active_identity", table_name="connected_accounts")
    op.drop_column("connected_accounts", "identity_verified")
