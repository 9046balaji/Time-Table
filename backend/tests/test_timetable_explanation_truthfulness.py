from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.timetable import _section_calendar_shift_code, explain_timetable_cell
from app.services.timetable_service import TimetableService


class _ScalarResult:
    def __init__(self, value=None, values=None):
        self.value = value
        self.values = list(values or [])

    def scalar_one_or_none(self):
        return self.value

    def scalars(self):
        return self

    def all(self):
        return self.values


class _EmptySession:
    def __init__(self, *, version_exists=True):
        self.info = {"institution_id": 1}
        self.version_exists = version_exists
        self.statements = []

    async def execute(self, statement):
        self.statements.append(str(statement))
        if "timetable_versions" in str(statement).lower():
            return _ScalarResult(
                SimpleNamespace(
                    id=12,
                    academic_year_id=2,
                    period_config_snapshot=None,
                ) if self.version_exists else None
            )
        return _ScalarResult()


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_section_calendar_shift_code_is_tenant_scoped_and_fails_closed_when_missing():
    class _SectionProfileSession:
        def __init__(self, shift):
            self.shift = shift
            self.statement = None

        async def execute(self, statement):
            self.statement = statement
            return _ScalarResult(self.shift)

    db = _SectionProfileSession(" evening ")
    assert await _section_calendar_shift_code(
        db, institution_id=7, section_id=81
    ) == "EVENING"
    assert "section_profiles.institution_id" in str(db.statement)
    assert "section_profiles.section_id" in str(db.statement)
    assert db.statement is not None
    assert set(db.statement.compile().params.values()) == {7, 81}

    missing = _SectionProfileSession(None)
    assert await _section_calendar_shift_code(
        missing, institution_id=7, section_id=81
    ) is None


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_explanation_returns_not_found_for_unknown_entry(monkeypatch):
    async def empty_version(*_args, **_kwargs):
        return {"entries": []}

    monkeypatch.setattr(TimetableService, "get_version_timetable", empty_version)

    with pytest.raises(HTTPException) as raised:
        await explain_timetable_cell(entry_id=900001, version_id=12, db=_EmptySession())

    assert raised.value.status_code == 404


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_explanation_rejects_foreign_version_before_loading_entries(monkeypatch):
    async def should_not_load(*_args, **_kwargs):
        pytest.fail("foreign version must be rejected before timetable lookup")

    monkeypatch.setattr(TimetableService, "get_version_timetable", should_not_load)
    db = _EmptySession(version_exists=False)

    with pytest.raises(HTTPException) as raised:
        await explain_timetable_cell(entry_id=5, version_id=12, db=db)

    assert raised.value.status_code == 404
    assert "timetable_versions.institution_id" in db.statements[0]


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_explanation_does_not_claim_unchecked_constraints(monkeypatch):
    async def one_version_entry(*_args, **_kwargs):
        return {
            "entries": [{
                "id": 5,
                "entry_id": 5,
                "section": "II TEST-A",
                "subject": "TEST101",
                "room": "ROOM-1",
                "day": "SUN",
                "period": 9,
                "faculty": "Test Faculty",
            }]
        }

    monkeypatch.setattr(TimetableService, "get_version_timetable", one_version_entry)

    db = _EmptySession()
    result = await explain_timetable_cell(entry_id=5, version_id=12, db=db)

    assert (result["day"], result["period"]) == ("SUN", 9)
    assert result["verification_status"] == "NOT_EVALUATED"
    assert result["hard_constraints_satisfied"] == []
    assert result["soft_objective_score"] is None
    assert result["room_rationale"]["capacity_fit"] is None
    entry_query = next(statement for statement in db.statements if "timetable_entries" in statement.lower())
    assert "timetable_entries.institution_id" in entry_query
    assert "timetable_entries.timetable_version_id" in entry_query


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_explanation_scopes_calendar_and_faculty_reads_to_tenant(monkeypatch):
    entry = SimpleNamespace(
        id=5,
        institution_id=1,
        timetable_version_id=12,
        version_id=12,
        time_slot_id=7,
        raw_section_text="II TEST-A",
        raw_subject_text="TEST101",
        raw_room_text="ROOM-1",
        entry_type="L",
    )
    version = SimpleNamespace(id=12, academic_year_id=2, period_config_snapshot=None)
    slot = SimpleNamespace(day="TUE", period=3)

    class _ResolvedSession(_EmptySession):
        async def execute(self, statement):
            sql = str(statement).lower()
            self.statements.append(str(statement))
            if "timetable_versions" in sql:
                return _ScalarResult(version)
            if "distinct" in sql and "time_slots.shift_code" in sql:
                return _ScalarResult(values=["REGULAR"])
            if "timetable_entry_faculty" in sql:
                return _ScalarResult(values=["Alice"])
            if "timetable_entries" in sql:
                return _ScalarResult(entry)
            if "time_slots" in sql:
                return _ScalarResult(slot)
            return _ScalarResult()

    async def unused_version_lookup(*_args, **_kwargs):
        return {"entries": []}

    monkeypatch.setattr(TimetableService, "get_version_timetable", unused_version_lookup)
    db = _ResolvedSession()
    result = await explain_timetable_cell(entry_id=5, version_id=12, db=db)

    assert (result["day"], result["period"]) == ("TUE", 3)
    assert result["faculty_rationale"]["instructors"] == ["Alice"]
    slot_query = next(statement for statement in db.statements if "time_slots" in statement.lower())
    faculty_query = next(statement for statement in db.statements if "timetable_entry_faculty" in statement.lower())
    assert "time_slots.institution_id" in slot_query
    assert "time_slots.academic_year_id IS NULL" in slot_query
    assert "time_slots.shift_code" in slot_query
    assert "timetable_entry_faculty.institution_id" in faculty_query
    assert "faculty.institution_id" in faculty_query
    assert "timetable_entries.institution_id" in faculty_query
    assert "timetable_entries.timetable_version_id" in faculty_query


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_explanation_resolves_entry_against_its_v2_shift_calendar(monkeypatch):
    from datetime import time

    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=2,
        calendar_status="DYNAMIC",
        shift_calendars={
            shift: {
                "teaching_slots": [{
                    "shift_id": shift, "day": "MON", "period": 1,
                    "start_time": start, "end_time": end,
                }],
                "blocked_intervals": [],
            }
            for shift, start, end in (
                ("MORNING", "08:00", "08:50"),
                ("EVENING", "14:00", "14:50"),
            )
        },
    )
    entry = SimpleNamespace(
        id=8, institution_id=1, timetable_version_id=12, version_id=12,
        time_slot_id=81, raw_section_text="EVENING-A", raw_subject_text="TEST101",
        raw_room_text="ROOM-1", entry_type="L",
    )
    version = SimpleNamespace(id=12, academic_year_id=2, period_config_snapshot=snapshot)
    slot = SimpleNamespace(
        id=81, institution_id=1, academic_year_id=2, shift_code="EVENING",
        day="MON", period=1, start_time=time(14, 0), end_time=time(14, 50),
    )

    class _V2Session(_EmptySession):
        async def execute(self, statement):
            sql = str(statement).lower()
            self.statements.append(str(statement))
            if "timetable_versions" in sql:
                return _ScalarResult(version)
            if "timetable_entries" in sql:
                return _ScalarResult(entry)
            if "time_slots" in sql:
                return _ScalarResult(slot)
            return _ScalarResult()

    async def unused_version_lookup(*_args, **_kwargs):
        return {"entries": []}

    monkeypatch.setattr(TimetableService, "get_version_timetable", unused_version_lookup)
    db = _V2Session()
    result = await explain_timetable_cell(entry_id=8, version_id=12, db=db)

    assert (result["day"], result["period"]) == ("MON", 1)
    time_slot_query = next(statement for statement in db.statements if "time_slots" in statement.lower())
    assert "time_slots.academic_year_id" in time_slot_query


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_explanation_rejects_v2_entry_slot_outside_saved_shift_calendars(monkeypatch):
    from datetime import time

    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=2,
        calendar_status="DYNAMIC",
        shift_calendars={"MORNING": {
            "teaching_slots": [{
                "shift_id": "MORNING", "day": "MON", "period": 1,
                "start_time": "08:00", "end_time": "08:50",
            }],
            "blocked_intervals": [],
        }},
    )
    entry = SimpleNamespace(
        id=9, institution_id=1, timetable_version_id=12, version_id=12,
        time_slot_id=91, raw_section_text="NIGHT-A", raw_subject_text="TEST101",
        raw_room_text="ROOM-1", entry_type="L",
    )
    version = SimpleNamespace(id=12, academic_year_id=2, period_config_snapshot=snapshot)
    slot = SimpleNamespace(
        id=91, institution_id=1, academic_year_id=2, shift_code="NIGHT",
        day="MON", period=1, start_time=time(22, 0), end_time=time(22, 50),
    )

    class _V2Session(_EmptySession):
        async def execute(self, statement):
            sql = str(statement).lower()
            self.statements.append(str(statement))
            if "timetable_versions" in sql:
                return _ScalarResult(version)
            if "timetable_entries" in sql:
                return _ScalarResult(entry)
            if "time_slots" in sql:
                return _ScalarResult(slot)
            return _ScalarResult()

    async def unused_version_lookup(*_args, **_kwargs):
        return {"entries": []}

    monkeypatch.setattr(TimetableService, "get_version_timetable", unused_version_lookup)
    with pytest.raises(HTTPException) as raised:
        await explain_timetable_cell(entry_id=9, version_id=12, db=_V2Session())

    assert raised.value.status_code == 409
    assert "outside the version's saved shift calendars" in raised.value.detail
