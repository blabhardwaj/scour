"""Webhooks for run events."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "webhooks", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner", sa.Text, sa.ForeignKey("users.id"), nullable=False), sa.Column("url", sa.Text, nullable=False),
        sa.Column("secret", sa.Text, nullable=False), sa.Column("events", sa.JSON, nullable=False),
        sa.Column("created", sa.Text, nullable=False), sa.Column("last_sent", sa.Text),
        sa.Column("last_status", sa.Integer), sa.Column("last_error", sa.Text))
    op.create_index("webhooks_owner", "webhooks", ["owner"])


def downgrade():
    op.drop_table("webhooks")
