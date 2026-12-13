from alembic import context

from scour.db.models import Base
from scour.db.session import engine_for

url = context.config.get_main_option("sqlalchemy.url")
engine = engine_for(url.removeprefix("sqlite:///"))
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
