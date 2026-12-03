from types import SimpleNamespace

import pytest

from app.services.timetable_service import TimetableService
from app.services.tool_registry import ToolRegistry


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method_name", "message"),
    [
        ("get_room_availability", "room availability"),
        ("get_faculty_availability", "faculty availability"),
    ],
)
async def test_availability_does_not_claim_every_resource_is_free_without_a_version(
    monkeypatch, method_name, message
):
    async def no_version(_db, _requested_version_id):
        return None

    monkeypatch.setattr(
        TimetableService,
        "_resolve_version_id",
        staticmethod(no_version),
    )

    with pytest.raises(ValueError, match=message):
        await getattr(ToolRegistry, method_name)(
            db=SimpleNamespace(info={"institution_id": 73}),
            day="MON",
            period=1,
        )


@pytest.mark.asyncio
async def test_local_repair_does_not_run_without_a_resolved_timetable(monkeypatch):
    async def no_version(_db, _requested_version_id):
        return None

    async def unexpected_read(*_args, **_kwargs):
        raise AssertionError("repair must stop before loading or solving an absent version")

    monkeypatch.setattr(
        TimetableService,
        "_resolve_version_id",
        staticmethod(no_version),
    )
    monkeypatch.setattr(ToolRegistry, "get_current_timetable", staticmethod(unexpected_read))

    with pytest.raises(ValueError, match="version is required for local repair"):
        await ToolRegistry.run_local_repair(
            db=SimpleNamespace(info={"institution_id": 73}),
            session_id=12,
            room_code="ROOM-1",
        )
