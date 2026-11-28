"""
alembic/env.py

Alembic migration environment configuration.
Reads the database URL from app.config so there is a single source of truth.
Supports both sync (offline) and async (online) migration modes.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

# ── Alembic config object ─────────────────────────────────────────────────────
config = context.config

# Interpret the config file for Python logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# ── Import all models so autogenerate can detect them ─────────────────────────
# This is critical — if a model is not imported here, Alembic will not
# generate a migration for it.
from app.database import Base  # noqa: E402
import app.models  # noqa: E402, F401 — registers all models onto Base.metadata

target_metadata = Base.metadata

# ── Override sqlalchemy.url from our app settings ────────────────────────────
from app.config import settings  # noqa: E402

# Alembic needs a sync URL; asyncpg → psycopg2 for the migration runner
_sync_url = settings.database_url.replace(
    "postgresql+asyncpg://", "postgresql+psycopg2://"
)
config.set_main_option("sqlalchemy.url", _sync_url)


# ── Offline mode (generates SQL without connecting to DB) ─────────────────────
def run_migrations_offline() -> None:
    """
    Run migrations without a live database connection.
    Outputs SQL to stdout or a file for review.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


# ── Online async mode (applies migrations to live DB) ────────────────────────
def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an async engine and run migrations through it."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        url=settings.database_url,  # use asyncpg URL for the actual connection
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


# ── Entry point ───────────────────────────────────────────────────────────────
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
