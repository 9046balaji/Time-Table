"""Focused dashboard summary contract checks without a database connection."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.v1.dashboard import get_dashboard_inventory, get_dashboard_summary
from app.services.dashboard_service import DashboardService


@pytest.mark.asyncio
async def test_dashboard_inventory_isolated_across_tenants_without_versions():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with AsyncSession(engine) as db:
            for sql in (
                "CREATE TABLE sections (id INTEGER, institution_id INTEGER, strength INTEGER, is_active BOOLEAN)",
                "CREATE TABLE faculty (id INTEGER, institution_id INTEGER)",
                "CREATE TABLE subjects (id INTEGER, institution_id INTEGER)",
                "CREATE TABLE rooms (id INTEGER, institution_id INTEGER, room_type TEXT)",
                "INSERT INTO sections VALUES (1,7,31,true),(2,7,19,false),(3,9,90,true)",
                "INSERT INTO faculty VALUES (1,7),(2,9)",
                "INSERT INTO subjects VALUES (1,9)",
                "INSERT INTO rooms VALUES (1,7,'lab'),(2,7,'lab'),(3,7,'studio'),(4,9,'studio')",
            ):
                await db.execute(text(sql))
            await db.commit()
            with pytest.raises(HTTPException) as error:
                await get_dashboard_inventory(db)
            assert error.value.status_code == 403
            db.info["institution_id"] = 7
            assert await get_dashboard_inventory(db) == {
                "total_sections": 2, "total_students": 31, "total_faculty": 1,
                "total_subjects": 0, "total_rooms": 3, "rooms_by_type": {"lab": 2, "studio": 1},
            }
            db.info["institution_id"] = 9
            assert (await get_dashboard_inventory(db))["rooms_by_type"] == {"studio": 1}
            db.info["institution_id"] = 11
            assert (await get_dashboard_inventory(db))["total_rooms"] == 0
    finally:
        await engine.dispose()


def _entry(*, period, span=1, subject_id=1, section_id=1, room=None):
    entry = SimpleNamespace(span_periods=span, subject_id=subject_id)
    section = SimpleNamespace(id=section_id)
    slot = SimpleNamespace(day="MON", period=period)
    return entry, section, None, slot, room


def test_room_periods_do_not_double_count_projected_lab_siblings():
    room = SimpleNamespace(id=10, is_available=True, room_type="computer_lab")
    rows = [_entry(period=3, span=2, room=room), _entry(period=4, span=2, room=room)]
    coordinates = {("MON", 3), ("MON", 4), ("MON", 5)}

    assert DashboardService._booked_room_periods(rows, coordinates) == 2


def test_room_periods_expand_unprojected_span_and_ignore_unavailable_rooms():
    room = SimpleNamespace(id=10, is_available=True, room_type="computer_lab")
    unavailable = SimpleNamespace(id=11, is_available=False, room_type="classroom")
    rows = [_entry(period=3, span=2, room=room), _entry(period=5, room=unavailable)]

    assert DashboardService._booked_room_periods(rows, {("MON", 3), ("MON", 4), ("MON", 5)}) == 2


@pytest.mark.asyncio
async def test_summary_route_passes_tenant_and_version_scope():
    db = SimpleNamespace(info={"institution_id": 7})
    expected = {"version": {"id": 25}}
    with patch.object(DashboardService, "summary", new_callable=AsyncMock, return_value=expected) as summary:
        result = await get_dashboard_summary(version_id=25, db=db)

    assert result is expected
    summary.assert_awaited_once_with(db, 7, 25)


@pytest.mark.asyncio
async def test_summary_route_rejects_missing_tenant_scope():
    with pytest.raises(HTTPException) as error:
        await get_dashboard_summary(version_id=25, db=SimpleNamespace(info={}))

    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_summary_survives_incompatible_calendar_snapshot_and_blocks_publish():
    from app.models.timetable import TimetableVersion

    version = SimpleNamespace(
        id=42,
        institution_id=7,
        academic_year_id=3,
        version_label="Snapshot Drift v1",
        is_current=True,
        source="SOLVER",
        notes=None,
        hard_violations_count=0,
        period_config_snapshot={"schema_version": 2, "shift_calendars": {"DAY": {"teaching_slots": [{"day": "MON", "period": 1}]}}},
        constraint_config_snapshot=None,
        session_contract_snapshot=None,
    )

    class _FakeResult:
        def __init__(self, scalar=None, rows=None):
            self._scalar = scalar
            self._rows = rows or []

        def scalar_one_or_none(self):
            return self._scalar

        def scalars(self):
            return self

        def all(self):
            return self._rows

    execute_calls = 0

    async def _fake_execute(_stmt):
        nonlocal execute_calls
        execute_calls += 1
        if execute_calls == 1:
            return _FakeResult(scalar=version)
        return _FakeResult(rows=[])

    async def _fake_scalar(_stmt):
        return 0

    db = SimpleNamespace(execute=_fake_execute, scalar=_fake_scalar)
    with patch(
        "app.services.version_calendar_scope.resolve_all_version_calendar_slots",
        new_callable=AsyncMock,
        side_effect=ValueError("Version calendar snapshot cannot resolve slot ('MON', 1) unambiguously"),
    ):
        result = await DashboardService.summary(db, 7, 42)

    assert result["schedule"]["calendar_metrics_status"] == "INCOMPATIBLE_SNAPSHOT"
    assert result["schedule"]["booked_physical_room_periods"] is None
    assert result["version"]["can_publish"] is False
    assert any("saved calendar" in reason.lower() for reason in result["version"]["publish_block_reasons"])
