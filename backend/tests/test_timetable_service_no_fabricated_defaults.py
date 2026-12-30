"""Regression tests ensuring TimetableService never fabricates faculty/slot defaults
or swallows missing-relation ValueError checks."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.timetable_service import TimetableService


@pytest.mark.asyncio
async def test_get_faculty_timetable_empty_result_has_no_fabricated_defaults():
    res = await TimetableService.get_faculty_timetable(
        db=None,
        faculty_id=99999,
        faculty_name=None,
        version_id=None,
    )
    assert res["faculty_name"] is None
    assert res["designation"] is None
    assert res["max_hours_per_week"] is None
    assert res["entries"] == []
    assert res["slots"] == []
    assert res["assigned_hours"] == 0


@pytest.mark.asyncio
async def test_get_faculty_timetable_missing_section_raises_instead_of_swallowing(monkeypatch):
    bad_entry = SimpleNamespace(
        id=42,
        faculty_ids=[7],
        faculty_assignments=[],
        section=None,
        time_slot=SimpleNamespace(day="TUE", period=3),
        subject=SimpleNamespace(code="CS101", name="Intro", full_name="Intro CS"),
        room=None,
        raw_room_text=None,
        raw_subject_text=None,
        entry_type="L",
        span_periods=1,
        created_at=None,
    )

    class _FakeScalars:
        def all(self):
            return [bad_entry]

    class _FakeResult:
        def scalars(self):
            return _FakeScalars()

    class _FakeFacultyScalars:
        def all(self):
            return [SimpleNamespace(id=7, name="Dr. Real")]

    class _FakeFacultyResult:
        def scalars(self):
            return _FakeFacultyScalars()

    fake_db = SimpleNamespace(
        info={"institution_id": 1},
        bind=SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
        execute=AsyncMock(side_effect=[_FakeResult(), _FakeFacultyResult()]),
    )
    monkeypatch.setattr(TimetableService, "_resolve_version_id", AsyncMock(return_value=10))
    monkeypatch.setattr(
        "app.core.redis_cache.RedisCacheManager.get_version_timetable",
        AsyncMock(return_value=None),
    )

    with pytest.raises(ValueError, match="missing its linked section record"):
        await TimetableService.get_faculty_timetable(
            db=fake_db,
            faculty_id=7,
            faculty_name="Dr. Real",
            version_id=10,
        )


@pytest.mark.asyncio
async def test_get_faculty_timetable_missing_time_slot_raises_instead_of_swallowing(monkeypatch):
    bad_entry = SimpleNamespace(
        id=43,
        faculty_ids=[7],
        faculty_assignments=[],
        section=SimpleNamespace(name="II BIO-A"),
        time_slot=None,
        subject=SimpleNamespace(code="CS101", name="Intro", full_name="Intro CS"),
        room=None,
        raw_room_text=None,
        raw_subject_text=None,
        entry_type="L",
        span_periods=1,
        created_at=None,
    )

    class _FakeScalars:
        def all(self):
            return [bad_entry]

    class _FakeResult:
        def scalars(self):
            return _FakeScalars()

    class _FakeFacultyScalars:
        def all(self):
            return [SimpleNamespace(id=7, name="Dr. Real")]

    class _FakeFacultyResult:
        def scalars(self):
            return _FakeFacultyScalars()

    fake_db = SimpleNamespace(
        info={"institution_id": 1},
        bind=SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
        execute=AsyncMock(side_effect=[_FakeResult(), _FakeFacultyResult()]),
    )
    monkeypatch.setattr(TimetableService, "_resolve_version_id", AsyncMock(return_value=10))
    monkeypatch.setattr(
        "app.core.redis_cache.RedisCacheManager.get_version_timetable",
        AsyncMock(return_value=None),
    )

    with pytest.raises(ValueError, match="missing its linked time_slot record"):
        await TimetableService.get_faculty_timetable(
            db=fake_db,
            faculty_id=7,
            faculty_name="Dr. Real",
            version_id=10,
        )


def test_export_service_rejects_omitted_scope_defaults():
    import asyncio
    from app.services.export_service import ExportService

    with pytest.raises(ValueError, match="section_id is required"):
        asyncio.run(ExportService.generate_single_section_pdf(db=None, section_id=None, version_id=1))
    with pytest.raises(ValueError, match="version_id is required"):
        asyncio.run(ExportService.generate_single_section_pdf(db=None, section_id="1", version_id=None))
    with pytest.raises(ValueError, match="faculty_id is required"):
        asyncio.run(ExportService.generate_ical_export(db=None, faculty_id=None, version_id=1))
    with pytest.raises(ValueError, match="version_id is required"):
        asyncio.run(ExportService.generate_ical_export(db=None, faculty_id=1, version_id=None))


@pytest.mark.asyncio
async def test_get_version_timetable_does_not_truncate_on_invalid_middle_row(monkeypatch):
    valid_row_1 = SimpleNamespace(
        id=1,
        institution_id=1,
        section_id=10,
        subject_id=1,
        room_id=1,
        time_slot_id=101,
        section=SimpleNamespace(id=10, name="II BIO-A"),
        time_slot=SimpleNamespace(id=101, day="MON", period=1, shift_code="REGULAR", academic_year_id=1),
        subject=SimpleNamespace(code="BIO101", name="Cell Bio", full_name="Cell Biology"),
        room=SimpleNamespace(code="R101"),
        raw_room_text=None,
        raw_subject_text=None,
        faculty_ids=[],
        faculty_assignments=[],
        entry_type="L",
        span_periods=1,
        is_global_sync=False,
        version_token=1,
        created_at=None,
    )
    invalid_row_2 = SimpleNamespace(
        id=2,
        institution_id=1,
        section_id=10,
        subject_id=2,
        room_id=1,
        time_slot_id=None,
        section=SimpleNamespace(id=10, name="II BIO-A"),
        time_slot=None,
        subject=SimpleNamespace(code="BIO102", name="Genetics", full_name="Genetics"),
        room=SimpleNamespace(code="R101"),
        raw_room_text=None,
        raw_subject_text=None,
        faculty_ids=[],
        faculty_assignments=[],
        entry_type="L",
        span_periods=1,
        is_global_sync=False,
        version_token=1,
        created_at=None,
    )
    valid_row_3 = SimpleNamespace(
        id=3,
        institution_id=1,
        section_id=10,
        subject_id=3,
        room_id=1,
        time_slot_id=102,
        section=SimpleNamespace(id=10, name="II BIO-A"),
        time_slot=SimpleNamespace(id=102, day="MON", period=2, shift_code="REGULAR", academic_year_id=1),
        subject=SimpleNamespace(code="BIO103", name="Ecology", full_name="Ecology"),
        room=SimpleNamespace(code="R101"),
        raw_room_text=None,
        raw_subject_text=None,
        faculty_ids=[],
        faculty_assignments=[],
        entry_type="L",
        span_periods=1,
        is_global_sync=False,
        version_token=1,
        created_at=None,
    )

    class _FakeScalars:
        def __init__(self, items):
            self._items = items

        def all(self):
            return self._items

    class _FakeRes:
        def __init__(self, items):
            self._items = items

        def scalars(self):
            return _FakeScalars(self._items)

        def scalar_one_or_none(self):
            return self._items[0] if self._items else None

    fake_db = SimpleNamespace(
        info={"institution_id": 1},
        bind=SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
        execute=AsyncMock(side_effect=[
            _FakeRes([SimpleNamespace(id=10, version_label="V10", created_at=None, updated_at=None, session_contract_snapshot=None, constraint_config_snapshot=None)]),
            _FakeRes([valid_row_1, invalid_row_2, valid_row_3]),
        ]),
    )
    monkeypatch.setattr(TimetableService, "_resolve_version_id", AsyncMock(return_value=10))
    monkeypatch.setattr("app.core.redis_cache.RedisCacheManager.get_version_timetable", AsyncMock(return_value=None))

    with pytest.raises(ValueError, match="missing its linked time_slot"):
        await TimetableService.get_version_timetable(fake_db, version_id=10, section_name="ALL", bypass_cache=True)


@pytest.mark.asyncio
async def test_get_room_timetable_uses_dynamic_slot_count(monkeypatch):
    class _CountRes:
        def __init__(self, val):
            self._val = val

        def scalar(self):
            return self._val

        def scalar_one_or_none(self):
            return None

    fake_db = SimpleNamespace(
        info={"institution_id": 1},
        bind=SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
        execute=AsyncMock(side_effect=[_CountRes(None), _CountRes(7)]),
    )
    monkeypatch.setattr(
        TimetableService,
        "get_version_timetable",
        AsyncMock(return_value={
            "entries": [{"room": "R101", "day": "MON", "period": 1, "span_periods": 1}],
        }),
    )
    res = await TimetableService.get_room_timetable(fake_db, room_code="R101", version_id=10)
    assert res["total_weekly_slots"] == 7
    assert res["utilization_pct"] == 14.3
