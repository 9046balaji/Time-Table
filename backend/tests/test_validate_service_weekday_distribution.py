from types import SimpleNamespace

import pytest

from app.services.timetable_service import TimetableService
from app.services.validate_service import ValidateService
from backend.solver.conflict_checker import ConflictChecker


@pytest.mark.asyncio
async def test_validation_distribution_counts_sunday_conflicts(monkeypatch):
    async def fake_get_version_timetable(_db, version_id=None, section_name=None):
        return {
            "version_id": version_id,
            "version_label": "Sunday schedule",
            "entries": [{"day": "SUN", "period": 9}],
        }

    sunday_room_conflict = SimpleNamespace(
        clash_type="ROOM",
        day="SUN",
        period=9,
        key="R-1",
        section_a="A",
        subject_a="Math",
        section_b="B",
        subject_b="Physics",
        message="Room conflict",
        is_violation=True,
    )
    report = SimpleNamespace(
        total_hard_violations=1,
        room_type_clashes=0,
        soft_violations=0,
        physical_room_clashes=1,
        faculty_clashes=0,
        details=[sunday_room_conflict],
    )

    monkeypatch.setattr(TimetableService, "get_version_timetable", fake_get_version_timetable)
    def fake_detect(self, entries, check_extended_rules=False, context=None):
        assert check_extended_rules is True
        return report

    monkeypatch.setattr(ConflictChecker, "detect", fake_detect)

    result = await ValidateService.validate_timetable(db=object(), version_id=22)

    sunday = next(day for day in result["clash_distribution"] if day["day"] == "SUN")
    assert sunday["roomClashes"] == 1
    assert sunday["total"] == 1
    assert result["details"][0]["day"] == "SUN"


@pytest.mark.asyncio
async def test_empty_validation_distribution_includes_sunday(monkeypatch):
    async def fake_get_version_timetable(_db, version_id=None, section_name=None):
        return {"version_id": version_id, "version_label": "Empty", "entries": []}

    monkeypatch.setattr(TimetableService, "get_version_timetable", fake_get_version_timetable)

    result = await ValidateService.validate_timetable(db=object(), version_id=22)

    assert [day["day"] for day in result["clash_distribution"]] == [
        "MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN",
    ]
