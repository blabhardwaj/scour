"""Drop the old saved-search tables; 0002 copied them into scouts."""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("DROP INDEX IF EXISTS searches_owner")
    op.execute("DROP TABLE IF EXISTS research_results")
    op.execute("DROP TABLE IF EXISTS searches")


def downgrade():
    raise NotImplementedError
