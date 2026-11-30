"""Focused dashboard summary contract checks without a database connection."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.api.v1.dashboard import get_dashboard_summary
from app.services.dashboard_service import DashboardService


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
