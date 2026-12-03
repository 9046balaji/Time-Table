"""Version calendar resolution helpers for consumers that can preserve shifts."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.timetable import TimetableVersion
from app.services.version_calendar_slots import resolve_version_calendar_time_slots


async def resolve_all_version_calendar_slots(
    db: AsyncSession,
    *,
    institution_id: int,
    version_id: int,
) -> list[Any]:
    """Resolve every shift separately, preserving shift identity in returned rows.

    Consumers that flatten their representation by `(day, period)` must keep
    calling `resolve_version_calendar_time_slots` without a shift so v2
    multi-shift versions fail closed for them.
    """
    version = (await db.execute(select(TimetableVersion).where(
        TimetableVersion.id == version_id,
        TimetableVersion.institution_id == institution_id,
    ))).scalar_one_or_none()
    if version is None:
        raise ValueError("Timetable version is unavailable in this institution")
    snapshot = getattr(version, "period_config_snapshot", None)
    if isinstance(snapshot, dict) and snapshot.get("schema_version") == 2:
        from app.services.wizard_generation_provenance import verify_period_config_snapshot

        if not verify_period_config_snapshot(snapshot):
            raise ValueError("Version calendar snapshot integrity check failed")
        calendars = snapshot.get("shift_calendars")
        if not isinstance(calendars, dict) or not calendars:
            raise ValueError("Version calendar snapshot has no shift calendars")
        resolved = []
        for shift in sorted(calendars):
            resolved.extend(await resolve_version_calendar_time_slots(
                db,
                institution_id=institution_id,
                version_id=version_id,
                shift_code=shift,
            ))
        return resolved
    return await resolve_version_calendar_time_slots(
        db,
        institution_id=institution_id,
        version_id=version_id,
    )
