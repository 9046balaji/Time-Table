import os
import asyncio
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from app.core.config import settings
from app.models.base import BaseModel
import app.models  # register metadata
from app.core.alembic_filter import include_object

# Alembic may use a temporary administrative connection for DDL. Runtime
# services only receive DATABASE_URL for the restricted application role.
target_db_url = (
    os.environ.get("MIGRATION_DATABASE_URL")
    or os.environ.get("DATABASE_URL")
    or settings.DATABASE_URL
)


def migrate(connection):
    context.configure(
        connection=connection,
        target_metadata=BaseModel.metadata,
        include_object=include_object,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def online():
    engine = create_async_engine(target_db_url, poolclass=NullPool)
    print(f"[Alembic] Resolved database target: {engine.url.database}", file=sys.stderr)
    async with engine.connect() as connection:
        await connection.run_sync(migrate)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(url=target_db_url, target_metadata=BaseModel.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(online())
