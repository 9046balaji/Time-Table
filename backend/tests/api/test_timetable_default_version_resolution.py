from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import timetable as timetable_api


class _IndexStore:
    requested_version_id = None

    @classmethod
    def get_or_create(cls, version_id, entries):
        cls.requested_version_id = version_id
        return cls()

    def validate_move(self, **_kwargs):
        return {"is_valid": True}


@pytest.mark.asyncio
async def test_validate_move_uses_version_resolved_from_timetable(monkeypatch):
    async def get_version_timetable(_db, *, version_id, section_name):
        assert version_id is None
        assert section_name == "ALL"
        return {"version_id": 73, "entries": []}

    monkeypatch.setattr(
        timetable_api.TimetableService,
        "get_version_timetable",
        get_version_timetable,
    )
    monkeypatch.setattr(
        "backend.solver.incremental_validator.ScheduleIndexStore",
        _IndexStore,
    )

    result = await timetable_api.validate_slot_move(
        {
            "entry_id": "entry-1",
            "section_name": "II AIML-A",
            "target_day": "MON",
            "target_period": 2,
        },
        SimpleNamespace(),
    )

    assert result["is_valid"] is True
    assert _IndexStore.requested_version_id == 73


@pytest.mark.asyncio
async def test_validate_move_rejects_invalid_explicit_version_before_read(monkeypatch):
    async def unexpected_read(*_args, **_kwargs):
        raise AssertionError("invalid version must be rejected before timetable lookup")

    monkeypatch.setattr(timetable_api.TimetableService, "get_version_timetable", unexpected_read)

    with pytest.raises(HTTPException) as error:
        await timetable_api.validate_slot_move(
            {"version_id": True, "entry_id": 1}, SimpleNamespace()
        )

    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_omitted_write_version_resolves_to_current_tenant_version(monkeypatch):
    async def resolve_version(_db, value):
        assert value is None
        return 73

    monkeypatch.setattr(
        timetable_api.TimetableService,
        "_resolve_version_id",
        resolve_version,
    )

    assert await timetable_api._resolve_requested_timetable_version(SimpleNamespace(), None) == 73
