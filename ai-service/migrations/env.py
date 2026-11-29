"""Entorno de Alembic: usa la conexión del servicio o, desde la CLI, VOICELAB_DATA_DIR."""

from __future__ import annotations

from alembic import context

from app.config import ensure_storage, load_settings
from app.db import create_db_engine
from app.models import Base

config = context.config
target_metadata = Base.metadata


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return

    settings = load_settings()
    ensure_storage(settings)
    engine = create_db_engine(settings)
    with engine.begin() as cli_connection:
        _run(cli_connection)
    engine.dispose()


def _run(connection) -> None:
    # render_as_batch permite ALTER TABLE en SQLite en migraciones futuras.
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Voice Lab no usa migraciones offline.")
run_migrations_online()
