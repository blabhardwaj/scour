from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

MIGRATIONS = Path(__file__).with_name("migrations")


def database_url(path):
    return f"sqlite:///{Path(path).as_posix()}"


def engine_for(path):
    engine = create_engine(database_url(path), connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def pragmas(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def sessions_for(engine):
    return sessionmaker(engine, expire_on_commit=False)


def alembic_config(path):
    config = Config()
    config.set_main_option("script_location", MIGRATIONS.as_posix())
    config.set_main_option("sqlalchemy.url", database_url(path))
    return config


def upgrade(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_config(path), "head")
