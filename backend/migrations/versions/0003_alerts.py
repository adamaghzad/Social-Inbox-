"""Durable critical email/SMS alerts and administrator phone contacts."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("phone", sa.String(30), nullable=True))
    op.create_table("notification_outbox",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("org_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False), sa.Column("resource_id", sa.String(100), nullable=False),
        sa.Column("channel", sa.String(10), nullable=False), sa.Column("recipient", sa.String(254), nullable=False),
        sa.Column("status", sa.String(30), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt", sa.DateTime(timezone=True), nullable=False), sa.Column("error", sa.String(100)),
        sa.UniqueConstraint("org_id", "kind", "resource_id", "channel", "recipient"))
    op.create_index("ix_notification_outbox_org_id", "notification_outbox", ["org_id"])
    op.create_index("ix_notification_outbox_status", "notification_outbox", ["status"])


def downgrade():
    op.drop_table("notification_outbox")
    op.drop_column("users", "phone")
