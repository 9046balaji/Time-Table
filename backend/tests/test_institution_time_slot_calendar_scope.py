from datetime import time
from types import SimpleNamespace

import pytest

from app.models.institution import Institution
from app.models.academic_year import AcademicYear
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.room import Room
from app.models.faculty import Faculty
from app.models.campus import SubjectProfile
from app.models.institution_config import SectionBatch
from app.services import institution_service
from app.services.institution_service import (
    InstitutionService,
    _load_scoped_time_slots,
    _resolve_calendar_scope,
)


class _Scalars:
    def __init__(self, values):
        self.values = list(values)

    def all(self):
        return self.values


class _Result:
    def __init__(self, values):
        self.values = list(values)

    def scalars(self):
        return _Scalars(self.values)

    def scalar_one_or_none(self):
        return self.values[0] if self.values else None


class _Session:
    def __init__(self, values_by_model):
        self.values_by_model = values_by_model
        self.info = {}
        self.statements = []

    def get_bind(self):
        return SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    async def execute(self, statement, *args, **kwargs):
        self.statements.append(statement)
        model = statement.column_descriptions[0].get("entity")
        return _Result(self.values_by_model.get(model, []))


@pytest.mark.asyncio
async def test_calendar_scope_can_preserve_explicit_institution_wide_default():
    session = _Session({
        AcademicYear: [SimpleNamespace(id=2026, is_current=True, year=2026, semester=1)],
    })

    default_scope = await _resolve_calendar_scope(
        session, 17, academic_year_id=None, shift_code="REGULAR", resolve_default=False,
    )
    assert default_scope == (None, "REGULAR")
    assert session.statements == []

    legacy_omitted_scope = await _resolve_calendar_scope(
        session, 17, academic_year_id=None, shift_code="REGULAR",
    )
    assert legacy_omitted_scope == (2026, "REGULAR")
    assert len(session.statements) == 1


@pytest.mark.asyncio
async def test_readiness_slot_loader_uses_global_regular_only_as_empty_year_fallback():
    legacy_slot = SimpleNamespace(id=5, academic_year_id=None, shift_code="REGULAR")
    session = _Session({TimeSlot: []})
    results = iter([_Result([]), _Result([legacy_slot])])

    async def execute(statement, *args, **kwargs):
        session.statements.append(statement)
        return next(results)

    session.execute = execute
    rows = await _load_scoped_time_slots(session, institution_id=17, academic_year_id=203, shift_code="REGULAR")

    assert rows == [legacy_slot]
    assert len(session.statements) == 2
    compiled = [str(statement.compile(compile_kwargs={"literal_binds": True})) for statement in session.statements]
    assert all("time_slots.institution_id = 17" in query for query in compiled)
    assert "time_slots.academic_year_id = 203" in compiled[0]
    assert "time_slots.shift_code = 'REGULAR'" in compiled[0]
    assert "time_slots.academic_year_id IS NULL" in compiled[1]
    assert "time_slots.shift_code = 'REGULAR'" in compiled[1]


@pytest.mark.asyncio
async def test_readiness_slot_loader_does_not_mix_legacy_when_year_rows_exist():
    year_slot = SimpleNamespace(id=7, academic_year_id=203, shift_code="EVENING")
    session = _Session({TimeSlot: [year_slot]})

    rows = await _load_scoped_time_slots(session, institution_id=17, academic_year_id=203, shift_code="EVENING")

    assert rows == [year_slot]
    assert len(session.statements) == 1


@pytest.mark.asyncio
async def test_certificate_uses_referenced_time_slot_shift_not_mutable_section_profile(monkeypatch):
    tenant_id, year_id, version_id = 17, 203, 44
    institution = SimpleNamespace(
        id=tenant_id, name="College", short_name="COL", working_days=["MON"], daily_periods=1,
    )
    version = SimpleNamespace(
        id=version_id, institution_id=tenant_id, academic_year_id=year_id,
        version_label="V44", is_current=False,
    )
    entry = SimpleNamespace(
        id=8, institution_id=tenant_id, timetable_version_id=version_id,
        section_id=9, subject_id=10, room_id=11, time_slot_id=12,
        faculty_ids=[], span_periods=1, entry_type="L", raw_subject_text=None,
    )
    section = SimpleNamespace(id=9, institution_id=tenant_id, academic_year_id=year_id, name="II-A", strength=30)
    subject = SimpleNamespace(id=10, institution_id=tenant_id, code="CS101")
    room = SimpleNamespace(id=11, institution_id=tenant_id, code="R1", room_type="classroom", capacity=40)
    slot = SimpleNamespace(
        id=12, institution_id=tenant_id, academic_year_id=year_id,
        shift_code="EVENING", day="MON", period=1, is_blocked=False,
        slot_label="P1", start_time=time(18, 0), end_time=time(18, 50),
    )
    session = _Session({
        Institution: [institution],
        TimetableVersion: [version],
        TimetableEntry: [entry],
        Section: [section],
        Subject: [subject],
        Room: [room],
        TimeSlot: [slot],
        Faculty: [],
        SubjectProfile: [],
        SectionBatch: [],
    })

    async def no_op_scope(*args, **kwargs):
        return None

    async def resolve_scope(db, institution_id, academic_year_id, shift_code):
        return academic_year_id, (shift_code or "REGULAR").upper()

    async def scoped_period_config(db, institution_id, academic_year_id, shift_code):
        assert shift_code == "EVENING"
        return [SimpleNamespace(
            day="MON", period=1, is_blocked=False, slot_label="P1",
            start_time=time(18, 0), end_time=time(18, 50),
        )]

    class _Report:
        is_valid = True
        total_hard_violations = 0
        physical_room_clashes = 0
        faculty_clashes = 0
        student_clashes = 0
        soft_violations = 0

    class _Checker:
        def __init__(self, **kwargs):
            pass

        def detect(self, entries, context=None):
            assert entries[0]["shift_code"] == "EVENING"
            return _Report()

    monkeypatch.setattr(institution_service, "_activate_tenant_scope", no_op_scope)
    monkeypatch.setattr(institution_service, "_resolve_calendar_scope", resolve_scope)
    monkeypatch.setattr(institution_service, "_load_scoped_period_configs", scoped_period_config)
    from backend.solver import conflict_checker
    monkeypatch.setattr(conflict_checker, "ConflictChecker", _Checker)

    certificate = await InstitutionService.generate_schedule_certificate(
        session, institution_id=tenant_id, version_id=version_id,
    )

    assert certificate.shift_codes == ["EVENING"]
    assert certificate.entries_count == 1


@pytest.mark.asyncio
async def test_certificate_uses_saved_v1_calendar_snapshot_after_calendar_edit(monkeypatch):
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    tenant_id, year_id, version_id = 17, 203, 45
    snapshot = build_period_config_snapshot(
        institution_id=tenant_id,
        academic_year_id=year_id,
        shift_code="EVENING",
        calendar_status="verified_calendar_snapshot",
        teaching_slots=[{
            "day": "MON", "period": 1, "slot_name": "P1",
            "start_time": "18:00:00", "end_time": "18:50:00",
            "is_blocked": False, "shift_id": "EVENING",
        }],
        blocked_intervals=[],
    )
    institution = SimpleNamespace(
        id=tenant_id, name="College", short_name="COL", working_days=["MON"], daily_periods=1,
    )
    version = SimpleNamespace(
        id=version_id, institution_id=tenant_id, academic_year_id=year_id,
        version_label="V45", is_current=False, period_config_snapshot=snapshot,
    )
    entry = SimpleNamespace(
        id=9, institution_id=tenant_id, timetable_version_id=version_id,
        section_id=9, subject_id=10, room_id=11, time_slot_id=12,
        faculty_ids=[], span_periods=1, entry_type="L", raw_subject_text=None,
    )
    slot = SimpleNamespace(
        id=12, institution_id=tenant_id, academic_year_id=year_id,
        shift_code="EVENING", day="MON", period=1, is_blocked=False,
        slot_label="P1", start_time=time(18, 0), end_time=time(18, 50),
    )
    session = _Session({
        Institution: [institution],
        TimetableVersion: [version],
        TimetableEntry: [entry],
        Section: [SimpleNamespace(id=9, institution_id=tenant_id, academic_year_id=year_id, name="II-A", strength=30)],
        Subject: [SimpleNamespace(id=10, institution_id=tenant_id, code="CS101")],
        Room: [SimpleNamespace(id=11, institution_id=tenant_id, code="R1", room_type="classroom", capacity=40)],
        TimeSlot: [slot],
        Faculty: [],
        SubjectProfile: [],
        SectionBatch: [],
    })

    async def no_op_scope(*args, **kwargs):
        return None

    async def resolve_scope(db, institution_id, academic_year_id, shift_code):
        return academic_year_id, (shift_code or "REGULAR").upper()

    async def current_calendar_must_not_be_read(*args, **kwargs):
        raise AssertionError("certificate must use the version-bound calendar snapshot")

    class _Report:
        is_valid = True
        total_hard_violations = 0
        physical_room_clashes = 0
        faculty_clashes = 0
        student_clashes = 0
        soft_violations = 0

    class _Checker:
        def __init__(self, **kwargs):
            assert kwargs["time_slots"][0]["start_time"] == "18:00"

        def detect(self, entries, context=None):
            assert entries[0]["shift_code"] == "EVENING"
            return _Report()

    monkeypatch.setattr(institution_service, "_activate_tenant_scope", no_op_scope)
    monkeypatch.setattr(institution_service, "_resolve_calendar_scope", resolve_scope)
    monkeypatch.setattr(institution_service, "_load_scoped_period_configs", current_calendar_must_not_be_read)
    from backend.solver import conflict_checker
    monkeypatch.setattr(conflict_checker, "ConflictChecker", _Checker)

    certificate = await InstitutionService.generate_schedule_certificate(
        session, institution_id=tenant_id, version_id=version_id,
    )

    assert certificate.shift_codes == ["EVENING"]
    assert certificate.entries_count == 1


@pytest.mark.asyncio
async def test_certificate_rejects_tampered_calendar_snapshot(monkeypatch):
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    from fastapi import HTTPException

    snapshot = build_period_config_snapshot(
        institution_id=17,
        academic_year_id=203,
        shift_code="EVENING",
        calendar_status="verified_calendar_snapshot",
        teaching_slots=[{
            "day": "MON", "period": 1, "slot_name": "P1",
            "start_time": "18:00:00", "end_time": "18:50:00",
            "is_blocked": False, "shift_id": "EVENING",
        }],
        blocked_intervals=[],
    )
    snapshot["teaching_slots"][0]["start_time"] = "17:00:00"
    session = _Session({
        Institution: [SimpleNamespace(id=17, name="College", short_name="COL")],
        TimetableVersion: [SimpleNamespace(
            id=46, institution_id=17, academic_year_id=203,
            version_label="V46", is_current=False, period_config_snapshot=snapshot,
        )],
    })

    async def no_op_scope(*args, **kwargs):
        return None

    monkeypatch.setattr(institution_service, "_activate_tenant_scope", no_op_scope)
    with pytest.raises(HTTPException) as exc:
        await InstitutionService.generate_schedule_certificate(session, institution_id=17, version_id=46)
    assert exc.value.status_code == 409
    assert "snapshot" in str(exc.value.detail).lower()


def _multi_shift_certificate_snapshot():
    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    return build_multi_shift_period_config_snapshot(
        institution_id=17,
        academic_year_id=203,
        calendar_status="verified_calendar_snapshot",
        shift_calendars={
            "MORNING": {
                "teaching_slots": [{
                    "day": "MON", "period": 1, "slot_name": "Morning P1",
                    "start_time": "08:00:00", "end_time": "08:50:00",
                    "is_blocked": False, "shift_id": "MORNING",
                }],
                "blocked_intervals": [{
                    "day": "MON", "period": None, "slot_name": "Morning break",
                    "start_time": "08:50:00", "end_time": "09:05:00",
                    "is_blocked": True, "shift_id": "MORNING",
                }],
            },
            "EVENING": {
                "teaching_slots": [{
                    "day": "MON", "period": 1, "slot_name": "Evening P1",
                    "start_time": "18:00:00", "end_time": "18:50:00",
                    "is_blocked": False, "shift_id": "EVENING",
                }],
                "blocked_intervals": [{
                    "day": "MON", "period": None, "slot_name": "Evening break",
                    "start_time": "18:50:00", "end_time": "19:05:00",
                    "is_blocked": True, "shift_id": "EVENING",
                }],
            },
        },
    )


def _multi_shift_certificate_session(snapshot):
    institution_id, year_id, version_id = 17, 203, 47
    return _Session({
        Institution: [SimpleNamespace(
            id=institution_id, name="College", short_name="COL", working_days=["MON"], daily_periods=1,
        )],
        TimetableVersion: [SimpleNamespace(
            id=version_id, institution_id=institution_id, academic_year_id=year_id,
            version_label="V47", is_current=False, period_config_snapshot=snapshot,
        )],
        TimetableEntry: [
            SimpleNamespace(
                id=10, institution_id=institution_id, timetable_version_id=version_id,
                section_id=9, subject_id=10, room_id=11, time_slot_id=12,
                faculty_ids=[], span_periods=1, entry_type="L",
            ),
            SimpleNamespace(
                id=11, institution_id=institution_id, timetable_version_id=version_id,
                section_id=13, subject_id=14, room_id=15, time_slot_id=16,
                faculty_ids=[], span_periods=1, entry_type="L",
            ),
        ],
        Section: [
            SimpleNamespace(id=9, institution_id=institution_id, academic_year_id=year_id, name="II-M", strength=30),
            SimpleNamespace(id=13, institution_id=institution_id, academic_year_id=year_id, name="II-E", strength=30),
        ],
        Subject: [
            SimpleNamespace(id=10, institution_id=institution_id, code="CS101"),
            SimpleNamespace(id=14, institution_id=institution_id, code="CS102"),
        ],
        Room: [
            SimpleNamespace(id=11, institution_id=institution_id, code="R-M", room_type="classroom", capacity=40),
            SimpleNamespace(id=15, institution_id=institution_id, code="R-E", room_type="classroom", capacity=40),
        ],
        TimeSlot: [
            SimpleNamespace(
                id=12, institution_id=institution_id, academic_year_id=year_id,
                shift_code="MORNING", day="MON", period=1, is_blocked=False,
                slot_label="Morning P1", start_time=time(8, 0), end_time=time(8, 50),
            ),
            SimpleNamespace(
                id=16, institution_id=institution_id, academic_year_id=year_id,
                shift_code="EVENING", day="MON", period=1, is_blocked=False,
                slot_label="Evening P1", start_time=time(18, 0), end_time=time(18, 50),
            ),
        ],
        Faculty: [],
        SubjectProfile: [],
        SectionBatch: [],
    })


@pytest.mark.asyncio
async def test_certificate_validates_duplicate_coordinates_per_shift_from_v2_snapshot(monkeypatch):
    snapshot = _multi_shift_certificate_snapshot()
    session = _multi_shift_certificate_session(snapshot)

    async def no_op_scope(*args, **kwargs):
        return None

    async def resolve_scope(db, institution_id, academic_year_id, shift_code):
        return academic_year_id, (shift_code or "REGULAR").upper()

    async def current_calendar_must_not_be_read(*args, **kwargs):
        raise AssertionError("certificate must use the version-bound multi-shift calendar")

    class _Report:
        is_valid = True
        total_hard_violations = 0
        physical_room_clashes = 0
        faculty_clashes = 0
        student_clashes = 0
        soft_violations = 0

    checker_calendars = {}

    class _Checker:
        def __init__(self, **kwargs):
            checker_calendars[kwargs["time_slots"][0]["slot_label"]] = kwargs["time_slots"]

        def detect(self, entries, context=None):
            assert len(entries) == 1
            return _Report()

    monkeypatch.setattr(institution_service, "_activate_tenant_scope", no_op_scope)
    monkeypatch.setattr(institution_service, "_resolve_calendar_scope", resolve_scope)
    monkeypatch.setattr(institution_service, "_load_scoped_period_configs", current_calendar_must_not_be_read)
    from backend.solver import conflict_checker
    monkeypatch.setattr(conflict_checker, "ConflictChecker", _Checker)

    certificate = await InstitutionService.generate_schedule_certificate(
        session, institution_id=17, version_id=47,
    )

    assert certificate.shift_codes == ["EVENING", "MORNING"]
    assert certificate.entries_count == 2
    assert len(checker_calendars["Morning P1"]) == 2
    assert len(checker_calendars["Evening P1"]) == 2
    assert checker_calendars["Morning P1"][0]["start_time"] == "08:00"
    assert checker_calendars["Evening P1"][0]["start_time"] == "18:00"


@pytest.mark.asyncio
async def test_certificate_rejects_tampered_v2_snapshot(monkeypatch):
    from fastapi import HTTPException

    snapshot = _multi_shift_certificate_snapshot()
    snapshot["shift_calendars"]["MORNING"]["teaching_slots"][0]["start_time"] = "07:00:00"
    session = _multi_shift_certificate_session(snapshot)

    async def no_op_scope(*args, **kwargs):
        return None

    monkeypatch.setattr(institution_service, "_activate_tenant_scope", no_op_scope)
    with pytest.raises(HTTPException) as exc:
        await InstitutionService.generate_schedule_certificate(session, institution_id=17, version_id=47)
    assert exc.value.status_code == 409
    assert "snapshot" in str(exc.value.detail).lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("mapping_change", ["omit", "extra"])
async def test_certificate_rejects_v2_shift_mapping_mismatch(monkeypatch, mapping_change):
    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot
    from fastapi import HTTPException

    valid = _multi_shift_certificate_snapshot()
    calendars = dict(valid["shift_calendars"])
    if mapping_change == "omit":
        calendars.pop("EVENING")
    else:
        calendars["NIGHT"] = {
            "teaching_slots": [{
                "day": "MON", "period": 1, "slot_name": "Night P1",
                "start_time": "20:00:00", "end_time": "20:50:00",
                "is_blocked": False, "shift_id": "NIGHT",
            }],
            "blocked_intervals": [],
        }
    mismatched = build_multi_shift_period_config_snapshot(
        institution_id=17, academic_year_id=203,
        calendar_status="verified_calendar_snapshot", shift_calendars=calendars,
    )
    session = _multi_shift_certificate_session(mismatched)

    async def no_op_scope(*args, **kwargs):
        return None

    async def resolve_scope(db, institution_id, academic_year_id, shift_code):
        return academic_year_id, (shift_code or "REGULAR").upper()

    monkeypatch.setattr(institution_service, "_activate_tenant_scope", no_op_scope)
    monkeypatch.setattr(institution_service, "_resolve_calendar_scope", resolve_scope)
    with pytest.raises(HTTPException) as exc:
        await InstitutionService.generate_schedule_certificate(session, institution_id=17, version_id=47)
    assert exc.value.status_code == 409
    assert "shift" in str(exc.value.detail).lower()

