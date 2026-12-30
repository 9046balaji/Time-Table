from datetime import date, datetime
import inspect
from zoneinfo import ZoneInfo
import pytest

from app.schemas.session_contract import (
    CalendarDefinition,
    CalendarPeriod,
    FacultyAssignment,
    SessionRecurrence,
    TeachingSession,
)
from app.services.session_compatibility_bridge import (
    LegacyEntityBindings,
    LegacyFacultyBinding,
    LegacyPeriodBinding,
    LegacySectionBinding,
    LegacySubjectBinding,
    LegacyVenueBinding,
    build_session_contract_snapshot,
)
from app.services.timetable_service import TimetableService
from app.services.calendar_sync_service import CalendarExceptionContractUnavailable, CalendarSyncService


def test_canonical_calendar_exports_require_an_explicit_version():
    for export in (
        CalendarSyncService.generate_section_ical,
        CalendarSyncService.generate_cohort_ical,
        CalendarSyncService.generate_master_ical,
    ):
        assert inspect.signature(export).parameters["version_id"].default is inspect.Signature.empty


def _verified_timetable_snapshot():
    calendar = CalendarDefinition(
        calendar_id="calendar-sync-test",
        calendar_version="test-v1",
        institution_id=7,
        timezone="Asia/Kolkata",
        valid_from=date(2026, 11, 1),
        valid_to=date(2026, 11, 30),
        weekday_keys=("MON",),
        weekday_iso_numbers={"MON": 1},
        periods=(CalendarPeriod(
            period_id="monday-period-1",
            weekday_key="MON",
            order_index=10,
            label="Period 1",
            starts_at="09:15",
            ends_at="10:15",
        ),),
    )
    session = TeachingSession(
        teaching_session_id="calendar-session-42",
        institution_id=7,
        academic_year_id=2026,
        calendar_id="calendar-sync-test",
        calendar_version="test-v1",
        policy_version="policy-test",
        data_version="data-test",
        activity_kind="TEACHING",
        activity_type="L",
        subject_id=101,
        component_id="CS101-L",
        participating_section_ids=(10,),
        faculty=(FacultyAssignment(faculty_id=501, role="LEAD"),),
        venue_id=30,
        weekday_key="MON",
        occupied_period_ids=("monday-period-1",),
        starts_at=datetime(2026, 11, 2, 9, 15, tzinfo=ZoneInfo("Asia/Kolkata")),
        ends_at=datetime(2026, 11, 2, 10, 15, tzinfo=ZoneInfo("Asia/Kolkata")),
        recurrence=SessionRecurrence(
            frequency="WEEKLY",
            weekday_keys=("MON",),
            starts_on=date(2026, 11, 2),
            ends_on=date(2026, 11, 30),
        ),
    )
    snapshot = build_session_contract_snapshot(
        calendar=calendar,
        sessions=(session,),
        period_bindings=(LegacyPeriodBinding(
            period_id="monday-period-1",
            time_slot_id=1,
            day="MON",
            period=1,
            starts_at="09:15",
            ends_at="10:15",
        ),),
        entity_bindings=LegacyEntityBindings(
            sections=(LegacySectionBinding(section_id=10, section_name="II AIML-A", year_level=2),),
            subjects=(LegacySubjectBinding(subject_id=101, subject_code="CS101", subject_name="Synthetic Subject"),),
            venues=(LegacyVenueBinding(venue_id=30, room_code="NB-101"),),
            faculty=(LegacyFacultyBinding(faculty_id=501, faculty_name="Synthetic Faculty"),),
            entry_type_by_activity={"L": "L"},
        ),
    )
    return snapshot.model_dump(mode="json")


@pytest.fixture
def verified_snapshot(monkeypatch):
    snapshot = _verified_timetable_snapshot()

    async def canonical_read(*args, **kwargs):
        return {
            "entries": [],
            "session_contract_status": "VERIFIED",
            "session_contract_snapshot": snapshot,
        }

    monkeypatch.setattr(TimetableService, "get_version_timetable", canonical_read)
    return snapshot


def _assert_canonical_event(ics_text):
    assert "BEGIN:VCALENDAR" in ics_text
    assert "VERSION:2.0" in ics_text
    assert "END:VCALENDAR" in ics_text
    assert "UID:calendar-session-42@calendar-sync-test.timetable.local" in ics_text
    assert "DTSTART;TZID=Asia/Kolkata:20261102T091500" in ics_text
    assert "DTEND;TZID=Asia/Kolkata:20261102T101500" in ics_text
    assert "RRULE:FREQ=WEEKLY;BYDAY=MO;UNTIL=20261130T182959Z" in ics_text


@pytest.mark.asyncio
async def test_generate_section_ical_uses_verified_snapshot(verified_snapshot):
    ics_text = await CalendarSyncService.generate_section_ical(
        db=object(),
        section_identifier="II AIML-A",
        version_id=5,
    )
    _assert_canonical_event(ics_text)


@pytest.mark.asyncio
async def test_generate_cohort_ical_uses_verified_snapshot(verified_snapshot):
    ics_text = await CalendarSyncService.generate_cohort_ical(
        db=object(),
        cohort_key="YEAR_2",
        version_id=5,
    )
    assert "Timetable" in ics_text
    assert "VFSTR" not in ics_text
    _assert_canonical_event(ics_text)


@pytest.mark.asyncio
async def test_generate_master_ical_uses_verified_snapshot(verified_snapshot):
    ics_text = await CalendarSyncService.generate_master_ical(
        db=object(),
        version_id=5,
    )
    assert "Master Timetable V5" in ics_text
    assert "VFSTR" not in ics_text
    _assert_canonical_event(ics_text)


@pytest.mark.asyncio
async def test_entry_exception_service_fails_closed_without_durable_approved_mutation():
    class UnusedDB:
        async def execute(self, _statement):
            pytest.fail("the service must reject before reading event data")

    with pytest.raises(CalendarExceptionContractUnavailable, match="persisted approved timetable mutation"):
        await CalendarSyncService.generate_entry_exception_ical(
            UnusedDB(), entry_id=88, occurrence_date="2026-11-09", new_room="NB-204", sequence=0
        )
