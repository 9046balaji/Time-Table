from types import SimpleNamespace

import pytest

from app.services.timetable_service import TimetableService


@pytest.mark.asyncio
async def test_data_integrity_does_not_report_version_five_when_no_tenant_version_exists(
    monkeypatch,
):
    async def no_version(_db, requested_version_id):
        assert requested_version_id is None
        return None

    async def unexpected_read(*_args, **_kwargs):
        raise AssertionError("an unresolved tenant version must not trigger a timetable read")

    monkeypatch.setattr(
        TimetableService,
        "_resolve_version_id",
        staticmethod(no_version),
    )
    monkeypatch.setattr(
        TimetableService,
        "get_version_timetable",
        staticmethod(unexpected_read),
    )

    result = await TimetableService.check_data_integrity(
        SimpleNamespace(info={"institution_id": 73})
    )

    assert result["status"] == "UNAVAILABLE"
    assert result["version_id"] is None
    assert result["room_resolution_pct"] is None
    assert result["faculty_resolution_pct"] is None
