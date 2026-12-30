from datetime import datetime as RealDateTime, time
from types import SimpleNamespace

import pytest

from app.services import studio_faculty_cover, version_calendar_scope


class _ScalarResult:
    def scalar_one_or_none(self):
        return "UTC"


def _fake_db(institution_id: int):
    async def _execute(*_args, **_kwargs):
        return _ScalarResult()
    return SimpleNamespace(info={"institution_id": institution_id}, execute=_execute)


@pytest.mark.asyncio
async def test_faculty_cover_resolves_slots_from_requested_tenant_version(monkeypatch):
    calls = []
    scoped_slots = [
        SimpleNamespace(id=101, shift_code="MORNING", day="MON", period=1,
                        start_time=time(8, 0), end_time=time(8, 25)),
        SimpleNamespace(id=102, shift_code="MORNING", day="MON", period=2,
                        start_time=time(8, 30), end_time=time(9, 15)),
    ]

    async def resolve_slots(db, *, institution_id, version_id):
        calls.append((institution_id, version_id))
        return scoped_slots

    class FixedDateTime:
        @staticmethod
        def now(tz):
            return RealDateTime(2026, 11, 30, 8, 30, tzinfo=tz)

    async def find_candidate_substitutes(*args, **kwargs):
        return {"candidates": [{
            "id": 22,
            "name": "Substitute",
            "current_weekly_hours": 1,
            "max_weekly_hours": 16,
            "daily_hours_at_target_day": 1,
        }]}

    monkeypatch.setattr(version_calendar_scope, "resolve_all_version_calendar_slots", resolve_slots)
    monkeypatch.setattr(studio_faculty_cover, "datetime", FixedDateTime)
    monkeypatch.setattr(
        studio_faculty_cover.SubstituteDispatcher,
        "find_candidate_substitutes",
        find_candidate_substitutes,
    )
    entries = [
        {"id": 1, "time_slot_id": 101, "section": "A", "day": "MON", "period": 1, "subject": "CS", "faculty": ["Absent"]},
        {"id": 2, "time_slot_id": 102, "section": "A", "day": "MON", "period": 2, "subject": "CS", "faculty": ["Absent"]},
    ]

    result = await studio_faculty_cover.preview_faculty_cover(
        _fake_db(17),
        entries,
        [{"id": 22, "name": "Substitute", "max_daily_classes": 4}],
        "Absent",
        {"scope": "REST_OF_WEEK"},
        55,
    )

    assert calls == [(17, 55)]
    assert result["moved_count"] == 1
    assert result["entries"][0]["faculty"] == ["Absent"]
    assert result["entries"][1]["faculty"] == ["Substitute"]


@pytest.mark.asyncio
async def test_faculty_cover_selects_shift_from_saved_entry_and_passes_it_to_candidate_lookup(monkeypatch):
    scoped_slots = [
        SimpleNamespace(id=201, shift_code="MORNING", day="MON", period=1,
                        start_time=time(8, 0), end_time=time(8, 50)),
        SimpleNamespace(id=202, shift_code="EVENING", day="MON", period=1,
                        start_time=time(14, 0), end_time=time(14, 50)),
    ]
    candidate_calls = []

    async def resolve_slots(_db, *, institution_id, version_id):
        assert institution_id == 17 and version_id == 56
        return scoped_slots

    async def find_candidate_substitutes(*args, **kwargs):
        candidate_calls.append(kwargs)
        return {"candidates": [{
            "id": 23,
            "name": "Morning Substitute",
            "current_weekly_hours": 1,
            "max_weekly_hours": 16,
            "daily_hours_at_target_day": 1,
        }]}

    class FixedDateTime:
        @staticmethod
        def now(tz):
            return RealDateTime(2026, 11, 30, 7, 0, tzinfo=tz)

    monkeypatch.setattr(version_calendar_scope, "resolve_all_version_calendar_slots", resolve_slots)
    monkeypatch.setattr(studio_faculty_cover, "datetime", FixedDateTime)
    monkeypatch.setattr(
        studio_faculty_cover.SubstituteDispatcher,
        "find_candidate_substitutes",
        find_candidate_substitutes,
    )
    result = await studio_faculty_cover.preview_faculty_cover(
        _fake_db(17),
        [{
            "id": 3,
            "time_slot_id": 201,
            "section": "CSE-M",
            "day": "MON",
            "period": 1,
            "subject": "CS",
            "faculty": ["Absent"],
        }],
        [{"id": 23, "name": "Morning Substitute", "max_daily_classes": 4}],
        "Absent",
        {"scope": "FULL_WEEK"},
        56,
    )

    assert result["moved_count"] == 1
    assert candidate_calls == [{"shift_code": "MORNING", "section": "CSE-M"}]


@pytest.mark.asyncio
async def test_faculty_cover_rejects_explicit_shift_conflicting_with_saved_entry(monkeypatch):
    slots = [
        SimpleNamespace(id=301, shift_code="MORNING", day="MON", period=1,
                        start_time=time(8, 0), end_time=time(8, 50)),
        SimpleNamespace(id=302, shift_code="EVENING", day="MON", period=1,
                        start_time=time(14, 0), end_time=time(14, 50)),
    ]

    async def resolve_slots(*_args, **_kwargs):
        return slots

    monkeypatch.setattr(version_calendar_scope, "resolve_all_version_calendar_slots", resolve_slots)
    with pytest.raises(ValueError, match="does not match the saved timetable entry"):
        await studio_faculty_cover.preview_faculty_cover(
            _fake_db(17),
            [{
                "id": 4,
                "time_slot_id": 301,
                "shift_code": "EVENING",
                "section": "CSE-M",
                "day": "MON",
                "period": 1,
                "subject": "CS",
                "faculty": ["Absent"],
            }],
            [],
            "Absent",
            {"scope": "FULL_WEEK"},
            57,
        )


@pytest.mark.asyncio
async def test_faculty_cover_fails_closed_without_tenant_context(monkeypatch):
    from app.core import tenant_context

    monkeypatch.setattr(tenant_context, "current_institution_id", lambda: None)
    with pytest.raises(ValueError, match="authenticated institution"):
        await studio_faculty_cover.preview_faculty_cover(
            SimpleNamespace(info={}), [], [], "Absent", {"scope": "FULL_WEEK"}, 55,
        )
