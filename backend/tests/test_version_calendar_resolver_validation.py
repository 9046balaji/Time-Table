from datetime import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize("period", [True, 1.5])
async def test_version_snapshot_resolver_rejects_coercible_noninteger_period(
    async_db_session, period,
):
    from app.models.academic_year import AcademicYear
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion
    from app.services.version_calendar_slots import resolve_version_calendar_time_slots
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    year = AcademicYear(institution_id=1, year=2043, semester=1, label=f"Bad period {period}")
    async_db_session.add(year)
    await async_db_session.flush()
    async_db_session.add(TimeSlot(
        institution_id=1, academic_year_id=year.id, shift_code="REGULAR",
        day="MON", period=1, slot_label="P1", start_time=time(8, 0), end_time=time(8, 50),
    ))
    snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        shift_code="REGULAR",
        calendar_status="DYNAMIC",
        teaching_slots=[{
            "day": "MON", "period": period,
            "start_time": "08:00", "end_time": "08:50",
        }],
        blocked_intervals=[],
    )
    version = TimetableVersion(
        institution_id=1, academic_year_id=year.id, version_label=f"BAD-PERIOD-{period}",
        source="TEST", is_current=False, period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    with pytest.raises(ValueError, match="positive integer"):
        await resolve_version_calendar_time_slots(
            async_db_session, institution_id=1, version_id=version.id,
        )


@pytest.mark.asyncio
@pytest.mark.no_db
@pytest.mark.parametrize("period", [True, 1.5])
async def test_calendar_slot_persistence_rejects_coercible_noninteger_period(period):
    from app.services.version_calendar_slots import ensure_version_calendar_time_slots

    db = SimpleNamespace(
        scalar=AsyncMock(side_effect=[1, 1]),
        execute=AsyncMock(),
        add_all=Mock(),
        flush=AsyncMock(),
    )

    with pytest.raises(ValueError, match="positive integer"):
        await ensure_version_calendar_time_slots(
            db,
            institution_id=1,
            academic_year_id=7,
            shift_code="REGULAR",
            teaching_slots=[{
                "day": "MON", "period": period,
                "start_time": "08:00", "end_time": "08:50",
            }],
        )

    db.execute.assert_not_awaited()
    db.add_all.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_calendar_slot_persistence_requires_year_scoped_shift_owner():
    from unittest.mock import AsyncMock, Mock
    from types import SimpleNamespace
    from app.services.version_calendar_slots import ensure_version_calendar_time_slots

    db = SimpleNamespace(
        scalar=AsyncMock(side_effect=[None, None]),
        execute=AsyncMock(),
        add_all=Mock(),
        flush=AsyncMock(),
    )

    with pytest.raises(ValueError, match="not configured for institution"):
        await ensure_version_calendar_time_slots(
            db,
            institution_id=7,
            academic_year_id=11,
            shift_code="REGULAR",
            teaching_slots=[{
                "day": "MON", "period": 1,
                "start_time": "08:00", "end_time": "08:50",
            }],
        )

    db.execute.assert_not_awaited()
    db.add_all.assert_not_called()
    db.flush.assert_not_awaited()
