"""Serialize sequence allocation for a tenant-scoped calendar UID."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def lock_calendar_uid_sequence(db: AsyncSession, institution_id: int, uid: str) -> None:
    """Take a transaction-scoped PostgreSQL lock shared by all UID writers.

    Series rows are version-scoped, while a calendar UID can span versions.
    Locking only one series row therefore cannot serialize sequence allocation
    against a concurrently published version. PostgreSQL advisory transaction
    locks cover both existing and first-time UIDs without a schema migration.
    SQLite serializes its write transactions and does not implement advisory
    locks, so it needs no extra statement here.
    """
    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        return
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:resource_key, 0))"),
        {"resource_key": f"calendar-uid-sequence:{institution_id}:{uid}"},
    )
