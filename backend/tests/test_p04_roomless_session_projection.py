"""Test P04 Roomless Session Contract & API Projection.

Verifies that canonical sessions with activity_kind='TEACHING_ROOM_PENDING',
venue_id=None, and empty faculty assignments serialize and project cleanly
into legacy structures without inventing synthetic room codes or throwing errors.
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo
import pytest

from app.schemas.session_contract import (
    CalendarDefinition,
    CalendarPeriod,
    FacultyAssignment,
    SessionRecurrence,
    TeachingSession,
    validate_session_against_calendar,
)
from app.services.session_compatibility_bridge import (
    LegacyEntityBindings,
    LegacyFacultyBinding,
    LegacyPeriodBinding,
    LegacySectionBinding,
    LegacySubjectBinding,
    LegacyVenueBinding,
    build_session_contract_snapshot,
    snapshot_digest,
    verify_snapshot_digest,
)


def make_test_calendar() -> CalendarDefinition:
    periods = (
        CalendarPeriod(
            period_id="p1-mon",
            weekday_key="MON",
            order_index=1,
            label="P1",
            starts_at="08:15",
            ends_at="09:05",
        ),
        CalendarPeriod(
            period_id="p2-mon",
            weekday_key="MON",
            order_index=2,
            label="P2",
            starts_at="09:05",
            ends_at="09:55",
        ),
    )
    return CalendarDefinition(
        calendar_id="cal-vfstr-test",
        calendar_version="2026.1",
        institution_id=1,
        timezone="Asia/Kolkata",
        valid_from=date(2026, 1, 1),
        valid_to=date(2026, 12, 31),
        weekday_keys=("MON",),
        weekday_iso_numbers={"MON": 1},
        periods=periods,
        breaks=(),
    )


def test_roomless_session_contract_serialization_and_projection():
    """Verify roomless session serialization sets room_id=None, room=None with no synthetic fallback."""
    calendar = make_test_calendar()

    session = TeachingSession(
        teaching_session_id="roomless-session-01",
        institution_id=1,
        academic_year_id=2026,
        calendar_id="cal-vfstr-test",
        calendar_version="2026.1",
        policy_version="policy-v1",
        data_version="data-v1",
        activity_kind="TEACHING_ROOM_PENDING",
        activity_type="L",
        subject_id=101,
        component_id="CS201-L",
        participating_section_ids=(201,),
        faculty=(),  # Unstaffed / unassigned faculty
        venue_id=None,  # Roomless
        resource_ids=(),
        weekday_key="MON",
        occupied_period_ids=("p1-mon",),
        starts_at=datetime(2026, 1, 5, 8, 15, tzinfo=ZoneInfo("Asia/Kolkata")),
        ends_at=datetime(2026, 1, 5, 9, 5, tzinfo=ZoneInfo("Asia/Kolkata")),
        recurrence=SessionRecurrence(
            frequency="WEEKLY",
            weekday_keys=("MON",),
            starts_on=date(2026, 1, 1),
            ends_on=date(2026, 12, 31),
        ),
    )

    period_bindings = (
        LegacyPeriodBinding(
            period_id="p1-mon",
            time_slot_id=11,
            day="MON",
            period=1,
            starts_at=time(8, 15),
            ends_at=time(9, 5),
        ),
        LegacyPeriodBinding(
            period_id="p2-mon",
            time_slot_id=12,
            day="MON",
            period=2,
            starts_at=time(9, 5),
            ends_at=time(9, 55),
        ),
    )

    entity_bindings = LegacyEntityBindings(
        sections=(
            LegacySectionBinding(section_id=201, section_name="II AIML-A", year_level=2),
        ),
        subjects=(
            LegacySubjectBinding(subject_id=101, subject_code="CS201", subject_name="Data Structures"),
        ),
        venues=(),  # No venues required for roomless sessions
        faculty=(),  # No faculty required for unstaffed sessions
        entry_type_by_activity={"L": "L", "T": "T", "P": "P"},
    )

    snapshot = build_session_contract_snapshot(
        calendar=calendar,
        sessions=(session,),
        period_bindings=period_bindings,
        entity_bindings=entity_bindings,
    )

    # 1. Digest verification
    assert snapshot.content_sha256 != ""
    verify_snapshot_digest(snapshot)
    assert snapshot.content_sha256 == snapshot_digest(snapshot)

    # 2. Legacy rows projection
    assert len(snapshot.legacy_rows) == 1
    row = snapshot.legacy_rows[0]

    assert row.canonical_session_id == "roomless-session-01"
    assert row.section_id == 201
    assert row.section == "II AIML-A"
    assert row.subject_id == 101
    assert row.subject_code == "CS201"
    assert row.room_id is None
    assert row.room is None
    assert row.faculty_ids == ()
    assert row.faculty == ()

    # 3. as_legacy_dict projection
    legacy_dict = row.as_legacy_dict()
    assert legacy_dict["room_id"] is None
    assert legacy_dict["roomId"] is None
    assert legacy_dict["room"] is None
    assert legacy_dict["room_code"] is None
    assert legacy_dict["roomCode"] is None
    assert legacy_dict["faculty_ids"] == []
    assert legacy_dict["faculty"] == []
    assert legacy_dict["facultyNames"] == []
    assert legacy_dict["faculty_list"] == []


def test_roomless_session_rejects_venue_id():
    """Verify that a TEACHING_ROOM_PENDING session with venue_id != None is rejected by schema validator."""
    with pytest.raises(Exception, match="roomless teaching sessions require venue_id to be None"):
        TeachingSession(
            teaching_session_id="invalid-roomless-01",
            institution_id=1,
            academic_year_id=2026,
            calendar_id="cal-vfstr-test",
            calendar_version="2026.1",
            policy_version="policy-v1",
            data_version="data-v1",
            activity_kind="TEACHING_ROOM_PENDING",
            activity_type="L",
            subject_id=101,
            component_id="CS201-L",
            participating_section_ids=(201,),
            faculty=(),
            venue_id=42,  # Invalid: roomless session must not have venue_id
            resource_ids=(),
            weekday_key="MON",
            occupied_period_ids=("p1-mon",),
            starts_at=datetime(2026, 1, 5, 8, 15, tzinfo=ZoneInfo("Asia/Kolkata")),
            ends_at=datetime(2026, 1, 5, 9, 5, tzinfo=ZoneInfo("Asia/Kolkata")),
            recurrence=SessionRecurrence(
                frequency="WEEKLY",
                weekday_keys=("MON",),
                starts_on=date(2026, 1, 1),
                ends_on=date(2026, 12, 31),
            ),
        )


def test_roomless_multi_period_lab_session_projection():
    """Verify that a 2-period roomless lab projects onto both periods cleanly without room codes."""
    calendar = make_test_calendar()
    session = TeachingSession(
        teaching_session_id="roomless-lab-01",
        institution_id=1,
        academic_year_id=2026,
        calendar_id="cal-vfstr-test",
        calendar_version="2026.1",
        policy_version="policy-v1",
        data_version="data-v1",
        activity_kind="TEACHING_ROOM_PENDING",
        activity_type="P",
        subject_id=102,
        component_id="CS202-P",
        participating_section_ids=(201,),
        faculty=(),
        venue_id=None,
        resource_ids=(),
        weekday_key="MON",
        occupied_period_ids=("p1-mon", "p2-mon"),  # 2 periods
        starts_at=datetime(2026, 1, 5, 8, 15, tzinfo=ZoneInfo("Asia/Kolkata")),
        ends_at=datetime(2026, 1, 5, 9, 55, tzinfo=ZoneInfo("Asia/Kolkata")),
        recurrence=SessionRecurrence(
            frequency="WEEKLY",
            weekday_keys=("MON",),
            starts_on=date(2026, 1, 1),
            ends_on=date(2026, 12, 31),
        ),
    )

    period_bindings = (
        LegacyPeriodBinding(
            period_id="p1-mon", time_slot_id=11, day="MON", period=1,
            starts_at=time(8, 15), ends_at=time(9, 5),
        ),
        LegacyPeriodBinding(
            period_id="p2-mon", time_slot_id=12, day="MON", period=2,
            starts_at=time(9, 5), ends_at=time(9, 55),
        ),
    )
    entity_bindings = LegacyEntityBindings(
        sections=(LegacySectionBinding(section_id=201, section_name="II AIML-A", year_level=2),),
        subjects=(LegacySubjectBinding(subject_id=102, subject_code="CS202", subject_name="Data Structures Lab"),),
        venues=(),
        faculty=(),
        entry_type_by_activity={"P": "P"},
    )

    snapshot = build_session_contract_snapshot(
        calendar=calendar,
        sessions=(session,),
        period_bindings=period_bindings,
        entity_bindings=entity_bindings,
    )

    assert len(snapshot.legacy_rows) == 2
    row_p1 = snapshot.legacy_rows[0]
    row_p2 = snapshot.legacy_rows[1]

    assert row_p1.period == 1
    assert row_p1.room_id is None
    assert row_p1.room is None

    assert row_p2.period == 2
    assert row_p2.room_id is None
    assert row_p2.room is None

    # Check natural row links
    assert len(snapshot.row_links) == 2
    assert snapshot.row_links[0].period == 1
    assert snapshot.row_links[1].period == 2
