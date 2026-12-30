from types import SimpleNamespace

import pytest

from app.services.timetable_service import TimetableService


pytestmark = pytest.mark.no_db


def _postgres_session(institution_id: int = 1):
    return SimpleNamespace(
        info={"institution_id": institution_id},
        bind=SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
    )


@pytest.mark.asyncio
async def test_faculty_timetable_does_not_use_foreign_version_id_as_cache_key(monkeypatch):
    db = _postgres_session()
    cache_calls = []

    async def resolve_version(_db, requested, *, institution_id):
        assert requested == 902
        assert institution_id == 1
        return None

    async def read_cache(version_id):
        cache_calls.append(version_id)
        return {
            "institution_id": 2,
            "version_id": version_id,
            "entries": [{"id": 45, "faculty_ids": [77], "institution_id": 2}],
        }

    monkeypatch.setattr(TimetableService, "_resolve_version_id", resolve_version)
    monkeypatch.setattr(
        "app.services.timetable_service.RedisCacheManager.get_version_timetable",
        read_cache,
    )

    result = await TimetableService.get_faculty_timetable(
        db, faculty_id=77, version_id=902
    )

    assert cache_calls == []
    assert result["entries"] == []
    assert result["count"] == 0


@pytest.mark.asyncio
async def test_faculty_timetable_ignores_cache_payload_from_another_tenant(monkeypatch):
    db = _postgres_session()

    async def resolve_version(_db, requested, *, institution_id):
        assert requested == 9
        assert institution_id == 1
        return 9

    async def read_cache(version_id):
        assert version_id == 9
        return {
            "institution_id": 2,
            "version_id": 9,
            "entries": [{"id": 45, "faculty_ids": [77], "institution_id": 2}],
        }

    async def no_database(*_args, **_kwargs):
        raise RuntimeError("database should not be needed to reject this cache payload")

    db.execute = no_database
    monkeypatch.setattr(TimetableService, "_resolve_version_id", resolve_version)
    monkeypatch.setattr(
        "app.services.timetable_service.RedisCacheManager.get_version_timetable",
        read_cache,
    )

    result = await TimetableService.get_faculty_timetable(
        db, faculty_id=77, version_id=9
    )

    assert result["entries"] == []
    assert result["count"] == 0


@pytest.mark.asyncio
async def test_faculty_timetable_rejects_faculty_id_outside_current_tenant(monkeypatch):
    db = _postgres_session()
    cache_calls = []

    async def resolve_version(_db, requested, *, institution_id):
        assert institution_id == 1
        return 9

    async def execute(_statement):
        return SimpleNamespace(scalar_one_or_none=lambda: None)

    async def read_cache(version_id):
        cache_calls.append(version_id)
        return {
            "institution_id": 1,
            "version_id": 9,
            "entries": [{"id": 45, "faculty_ids": [77], "institution_id": 1}],
        }

    db.execute = execute
    monkeypatch.setattr(TimetableService, "_resolve_version_id", resolve_version)
    monkeypatch.setattr(
        "app.services.timetable_service.RedisCacheManager.get_version_timetable",
        read_cache,
    )

    result = await TimetableService.get_faculty_timetable(
        db, faculty_id=77, version_id=9
    )

    assert cache_calls == []
    assert result["entries"] == []


@pytest.mark.asyncio
async def test_room_timetable_resolves_aliases_only_inside_current_tenant(monkeypatch):
    db = _postgres_session()
    observed = {"sqls": []}

    async def get_version_timetable(_db, *, version_id, section_name):
        assert version_id == 9
        assert section_name == "ALL"
        return {
            "entries": [
                {"room": "SCI-LAB", "day": "MON", "period": 1, "span_periods": 1}
            ]
        }

    async def execute(statement):
        observed["sqls"].append(str(statement.compile(compile_kwargs={"literal_binds": True})))
        return SimpleNamespace(scalar_one_or_none=lambda: None, scalar=lambda: 0)

    db.execute = execute
    monkeypatch.setattr(TimetableService, "get_version_timetable", get_version_timetable)

    result = await TimetableService.get_room_timetable(
        db, room_code="R1", version_id=9
    )

    assert any("rooms.institution_id = 1" in sql for sql in observed["sqls"])
    assert any("time_slots.institution_id = 1" in sql for sql in observed["sqls"])
    assert result["session_count"] == 0
