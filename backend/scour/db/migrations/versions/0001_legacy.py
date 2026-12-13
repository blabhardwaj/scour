"""Tables from before the platform rebuild."""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    for statement in (
        "CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, "
        "salt BLOB NOT NULL, password_hash BLOB NOT NULL)",
        "CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(id), "
        "expires REAL NOT NULL)",
        "CREATE TABLE IF NOT EXISTS searches (id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(id), "
        "updated TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0)",
        "CREATE TABLE IF NOT EXISTS research_results (search_id TEXT PRIMARY KEY REFERENCES searches(id), "
        "result TEXT NOT NULL)",
        "CREATE INDEX IF NOT EXISTS searches_owner ON searches(owner, updated)",
    ):
        op.execute(statement)


def downgrade():
    raise NotImplementedError
