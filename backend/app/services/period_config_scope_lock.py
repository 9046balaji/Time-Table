"""Serialize period-calendar reads and writes for one tenant/year/shift scope."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def lock_period_config_scope(
    db: AsyncSession,
    institution_id: int,
    academic_year_id: int | None,
    shift_id: str,
) -> None:
    """Acquire a PostgreSQL transaction lock, including for an empty calendar.

    Row locks cannot serialize the first writer because an unconfigured
    period-config scope has no rows to lock. All writers that perform overlap
    checks must take this same tenant/year/shift lock before reading that scope.
    SQLite serializes writes at the database level and has no advisory-lock API.
    """
    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        return

    year_key = str(academic_year_id) if academic_year_id is not None else "global"
    shift_key = shift_id.strip().upper()
    resource_key = f"period-config-scope:{institution_id}:{year_key}:{shift_key}"
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:resource_key, 0))"),
        {"resource_key": resource_key},
    )
