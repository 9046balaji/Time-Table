from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import sqlite

from app.api.v1.timetable import get_timetable_version_calendar
from app.services.wizard_generation_provenance import build_period_config_snapshot


def _calendar_snapshot():
    return build_period_config_snapshot(
        institution_id=17,
        academic_year_id=29,
        shift_code="DAY",
        calendar_status="APPROVED",
        teaching_slots=[{
            "id": 1, "shift_id": "DAY", "day": "MON", "period": 1,
            "slot_name": "Period 1", "start_time": "08:30:00", "end_time": "09:20:00",
            "duration_minutes": 50, "is_blocked": False,
        }],
        blocked_intervals=[{
            "id": 2, "shift_id": "DAY", "day": "MON", "period": 0,
            "slot_name": "BREAK", "start_time": "09:20:00", "end_time": "09:30:00",
            "duration_minutes": 10, "is_blocked": True,
        }],
    )


class _FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _FakeSession:
    def __init__(self, tenant_id, version):
        self.info = {"institution_id": tenant_id} if tenant_id is not None else {}
        self.version = version
        self.statement = None

    async def execute(self, statement):
        self.statement = statement
        return _FakeResult(self.version)


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_version_calendar_returns_only_bound_verified_snapshot():
    snapshot = _calendar_snapshot()
    version = SimpleNamespace(id=8, academic_year_id=29, period_config_snapshot=snapshot)
    db = _FakeSession(17, version)

    payload = await get_timetable_version_calendar(8, db)

    assert payload == {
        "version_id": 8,
        "academic_year_id": 29,
        "status": "VERIFIED",
        "snapshot": snapshot,
    }
    assert db.statement is not None
    compiled = str(db.statement.compile(dialect=sqlite.dialect()))
    assert "timetable_versions.institution_id" in compiled


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_version_calendar_marks_legacy_and_tampered_snapshots_unavailable():
    legacy = SimpleNamespace(id=8, academic_year_id=29, period_config_snapshot=None)
    assert (await get_timetable_version_calendar(8, _FakeSession(17, legacy)))["status"] == "UNAVAILABLE_LEGACY"

    tampered_snapshot = _calendar_snapshot()
    tampered_snapshot["teaching_slots"][0]["start_time"] = "10:00:00"
    tampered = SimpleNamespace(id=8, academic_year_id=29, period_config_snapshot=tampered_snapshot)
    payload = await get_timetable_version_calendar(8, _FakeSession(17, tampered))
    assert payload["status"] == "UNVERIFIED"
    assert payload["snapshot"] is None


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_version_calendar_rejects_missing_tenant_and_hidden_version(monkeypatch):
    monkeypatch.setattr("app.core.tenant_context.current_institution_id", lambda: None)
    with pytest.raises(HTTPException) as missing_tenant:
        await get_timetable_version_calendar(8, _FakeSession(None, None))
    assert missing_tenant.value.status_code == 401

    with pytest.raises(HTTPException) as hidden:
        await get_timetable_version_calendar(8, _FakeSession(17, None))
    assert hidden.value.status_code == 404
