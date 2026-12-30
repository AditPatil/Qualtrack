"""Run the same versioned migrations at startup and through the Alembic CLI."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.database import session


def initialize_database(engine=None):
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    with (engine or session.engine).begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        tables = inspect(connection).get_table_names()
        if tables and "alembic_version" not in tables:
            raise RuntimeError("Unversioned database. Archive it and initialize a fresh QualTrack database.")
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
