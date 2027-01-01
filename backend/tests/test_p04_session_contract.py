from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.schemas.session_contract import (
    CalendarBreak,
    CalendarDefinition,
    CalendarPeriod,
    FacultyAssignment,
    SessionRecurrence,
    TeachingSession,
    legacy_slot_to_period_projection,
    session_to_legacy_slot_projections,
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
    restore_sessions_from_legacy_read,
    snapshot_digest,
    snapshot_for_ics,
    verify_snapshot_digest,
)


def make_calendar(*, with_gap_break: bool = False, timezone_name: str = "Asia/Kolkata") -> CalendarDefinition:
    if with_gap_break:
        periods = (
            CalendarPeriod(period_id="lab-a", weekday_key="CAMPUS_DAY", order_index=2, label="Block A", starts_at="08:00", ends_at="09:00"),
            CalendarPeriod(period_id="lab-b", weekday_key="CAMPUS_DAY", order_index=8, label="Block B", starts_at="10:00", ends_at="11:00"),
        )
        breaks = (CalendarBreak(break_id="meal", weekday_key="CAMPUS_DAY", label="Meal", starts_at="09:00", ends_at="10:00"),)
    else:
        periods = (
            CalendarPeriod(period_id="day-2-block-10", weekday_key="WED", order_index=10, label="A", starts_at="08:00", ends_at="09:00"),
            CalendarPeriod(period_id="day-2-block-30", weekday_key="WED", order_index=30, label="B", starts_at="09:00", ends_at="10:00"),
            CalendarPeriod(period_id="day-2-block-90", weekday_key="WED", order_index=90, label="C", starts_at="10:30", ends_at="11:30"),
        )
        breaks = (CalendarBreak(break_id="mid-morning", weekday_key="WED", label="Break", starts_at="10:00", ends_at="10:30"),)
    weekday = "CAMPUS_DAY" if with_gap_break else "WED"
    iso = 3
    return CalendarDefinition(
        calendar_id="synthetic-irregular",
        calendar_version="2026-A",
        institution_id=7,
        timezone=timezone_name,
        valid_from=date(2026, 1, 1),
        valid_to=date(2026, 12, 31),
        weekday_keys=(weekday,),
        weekday_iso_numbers={weekday: iso},
        periods=periods,
        breaks=breaks,
    )


def make_session(
    *,
    periods=("day-2-block-10", "day-2-block-30"),
    activity_type="L",
    start=datetime(2026, 11, 18, 8, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
    end=datetime(2026, 11, 18, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
    weekday="WED",
    start_on=date(2026, 1, 1),
    end_on=date(2026, 12, 31),
):
    return TeachingSession(
        teaching_session_id="teach-42",
        institution_id=7,
        academic_year_id=2026,
        calendar_id="synthetic-irregular",
        calendar_version="2026-A",
        policy_version="policy-3",
        data_version="data-9",
        activity_kind="TEACHING",
        activity_type=activity_type,
        subject_id=12,
        component_id="SUB-12-L",
        participating_section_ids=(101, 102),
        faculty=(FacultyAssignment(faculty_id=501, role="LEAD"), FacultyAssignment(faculty_id=502, role="CO_INSTRUCTOR")),
        venue_id=81,
        resource_ids=("projector-1",),
        weekday_key=weekday,
        occupied_period_ids=periods,
        starts_at=start,
        ends_at=end,
        recurrence=SessionRecurrence(frequency="WEEKLY", weekday_keys=(weekday,), starts_on=start_on, ends_on=end_on),
    )


def test_irregular_noncontiguous_calendar_and_joint_coteaching_round_trip_contract():
    calendar = make_calendar()
    session = make_session()
    assert validate_session_against_calendar(calendar, session) == session
    assert calendar.periods_for("WED")[1].order_index == 30
    assert session.participating_section_ids == (101, 102)
    assert [assignment.role for assignment in session.faculty] == ["LEAD", "CO_INSTRUCTOR"]


def test_calendar_rejects_unknown_timezone_and_incomplete_weekday_mapping():
    with pytest.raises(ValidationError, match="unknown IANA timezone"):
        make_calendar(timezone_name="Mars/Olympus_Mons")
    with pytest.raises(ValidationError, match="weekday_iso_numbers"):
        CalendarDefinition(
            calendar_id="bad", calendar_version="1", institution_id=7,
            timezone="UTC", valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            weekday_keys=("DAY-X",), weekday_iso_numbers={},
            periods=(CalendarPeriod(period_id="p", weekday_key="DAY-X", order_index=1, label="P", starts_at="08:00", ends_at="09:00"),),
        )


def test_calendar_rejects_overlap_and_break_inside_teaching_period():
    with pytest.raises(ValidationError, match="period intervals overlap"):
        CalendarDefinition(
            calendar_id="bad", calendar_version="1", institution_id=7, timezone="UTC",
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            weekday_keys=("D",), weekday_iso_numbers={"D": 1},
            periods=(
                CalendarPeriod(period_id="a", weekday_key="D", order_index=1, label="A", starts_at="08:00", ends_at="09:30"),
                CalendarPeriod(period_id="b", weekday_key="D", order_index=2, label="B", starts_at="09:00", ends_at="10:00"),
            ),
        )
    with pytest.raises(ValidationError, match="break .* overlaps a teaching period"):
        CalendarDefinition(
            calendar_id="bad", calendar_version="1", institution_id=7, timezone="UTC",
            valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
            weekday_keys=("D",), weekday_iso_numbers={"D": 1},
            periods=(CalendarPeriod(period_id="a", weekday_key="D", order_index=1, label="A", starts_at="08:00", ends_at="10:00"),),
            breaks=(CalendarBreak(break_id="br", weekday_key="D", label="Break", starts_at="09:00", ends_at="09:15"),),
        )


def test_session_rejects_unknown_calendar_period_wrong_order_and_day():
    calendar = make_calendar()
    with pytest.raises(ValueError, match="unknown occupied period_id"):
        validate_session_against_calendar(calendar, make_session(periods=("lost",)))
    with pytest.raises(ValueError, match="must follow calendar order"):
        validate_session_against_calendar(calendar, make_session(periods=("day-2-block-30", "day-2-block-10")))
    with pytest.raises(ValueError, match="consecutive calendar periods"):
        validate_session_against_calendar(calendar, make_session(periods=("day-2-block-10", "day-2-block-90"), end=datetime(2026, 11, 18, 11, 30, tzinfo=ZoneInfo("Asia/Kolkata"))))
    with pytest.raises(ValueError, match="does not match the calendar weekday_key"):
        validate_session_against_calendar(calendar, make_session(start=datetime(2026, 11, 19, 8, 0, tzinfo=ZoneInfo("Asia/Kolkata")), end=datetime(2026, 11, 19, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))))


def test_session_cannot_bridge_period_gap_that_is_a_break():
    calendar = make_calendar(with_gap_break=True)
    session = make_session(
        periods=("lab-a", "lab-b"), weekday="CAMPUS_DAY",
        start=datetime(2026, 11, 18, 8, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        end=datetime(2026, 11, 18, 11, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
    )
    with pytest.raises(ValueError, match="crosses protected break"):
        validate_session_against_calendar(calendar, session)


def test_practical_span_over_two_periods_is_rejected_but_two_is_allowed():
    calendar = CalendarDefinition(
        calendar_id="three-period-day", calendar_version="1", institution_id=7,
        timezone="Asia/Kolkata", valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
        weekday_keys=("WED",), weekday_iso_numbers={"WED": 3},
        periods=(
            CalendarPeriod(period_id="p1", weekday_key="WED", order_index=10, label="P1", starts_at="08:00", ends_at="09:00"),
            CalendarPeriod(period_id="p2", weekday_key="WED", order_index=30, label="P2", starts_at="09:00", ends_at="10:00"),
            CalendarPeriod(period_id="p3", weekday_key="WED", order_index=90, label="P3", starts_at="10:00", ends_at="11:00"),
        ),
    )
    session = TeachingSession(
        teaching_session_id="lab-3", institution_id=7, academic_year_id=2026,
        calendar_id="three-period-day", calendar_version="1", policy_version="p", data_version="d",
        activity_kind="TEACHING", activity_type="P", subject_id=12, component_id="SUB-12-P",
        participating_section_ids=(101,), faculty=(FacultyAssignment(faculty_id=501, role="LEAD"),), venue_id=81,
        weekday_key="WED", occupied_period_ids=("p1", "p2", "p3"),
        starts_at=datetime(2026, 11, 18, 8, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        ends_at=datetime(2026, 11, 18, 11, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        recurrence=SessionRecurrence(frequency="WEEKLY", weekday_keys=("WED",), starts_on=date(2026, 1, 1), ends_on=date(2026, 12, 31)),
    )
    with pytest.raises(ValueError, match="limited to two continuous periods"):
        validate_session_against_calendar(calendar, session)
    session.model_copy(update={"occupied_period_ids": ("p1", "p2"), "ends_at": datetime(2026, 11, 18, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))})
    two_period_session = TeachingSession.model_validate({**session.model_dump(), "occupied_period_ids": ("p1", "p2"), "ends_at": datetime(2026, 11, 18, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))})
    assert validate_session_against_calendar(calendar, two_period_session)


def test_protected_activity_requires_authority_and_does_not_count_as_curriculum():
    activity = TeachingSession(
        teaching_session_id="protected-1", institution_id=7, academic_year_id=2026,
        calendar_id="synthetic-irregular", calendar_version="2026-A", policy_version="p1", data_version="d1",
        activity_kind="PROTECTED_NON_TEACHING", activity_type="COUNSELLING",
        participating_section_ids=(101,), weekday_key="WED", occupied_period_ids=("day-2-block-90",),
        starts_at=datetime(2026, 11, 18, 10, 30, tzinfo=ZoneInfo("Asia/Kolkata")),
        ends_at=datetime(2026, 11, 18, 11, 30, tzinfo=ZoneInfo("Asia/Kolkata")),
        recurrence=SessionRecurrence(frequency="WEEKLY", weekday_keys=("WED",), starts_on=date(2026, 1, 1), ends_on=date(2026, 12, 31)),
        protected_authority="Synthetic policy fixture", protected_reason="Protected advisory block",
    )
    assert validate_session_against_calendar(make_calendar(), activity) == activity
    with pytest.raises(ValidationError, match="requires authority and reason"):
        TeachingSession.model_validate({**activity.model_dump(), "protected_authority": None})


def test_legacy_slot_projection_is_explicit_and_fails_closed_when_unmapped():
    projection = legacy_slot_to_period_projection(
        legacy_time_slot_id=55,
        teaching_session_id="teach-42",
        ordinal=0,
        canonical_period_by_legacy_id={55: "day-2-block-10"},
    )
    assert projection.period_id == "day-2-block-10"
    with pytest.raises(ValueError, match="has no canonical period mapping"):
        legacy_slot_to_period_projection(
            legacy_time_slot_id=56,
            teaching_session_id="teach-42",
            ordinal=1,
            canonical_period_by_legacy_id={},
        )
    session = make_session()
    projections = session_to_legacy_slot_projections(
        session,
        legacy_time_slot_by_period_id={"day-2-block-10": 55, "day-2-block-30": 56},
    )
    assert [(item.period_id, item.legacy_time_slot_id, item.ordinal) for item in projections] == [
        ("day-2-block-10", 55, 0), ("day-2-block-30", 56, 1)
    ]
    assert {item.teaching_session_id for item in projections} == {session.teaching_session_id}
    with pytest.raises(ValueError, match="no legacy slot mapping"):
        session_to_legacy_slot_projections(session, legacy_time_slot_by_period_id={"day-2-block-10": 55})
    with pytest.raises(ValueError, match="same legacy time_slot_id"):
        session_to_legacy_slot_projections(session, legacy_time_slot_by_period_id={"day-2-block-10": 55, "day-2-block-30": 55})


def test_session_rejects_occurrence_outside_recurrence_and_crossing_local_date():
    calendar = make_calendar()
    outside = make_session(start_on=date(2026, 11, 19))
    with pytest.raises(ValueError, match="outside its recurrence date range"):
        validate_session_against_calendar(calendar, outside)
    crosses_date = make_session(end=datetime(2026, 11, 19, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    with pytest.raises(ValueError, match="cannot cross a local calendar date"):
        validate_session_against_calendar(calendar, crosses_date)


def test_dst_fall_back_occurrence_uses_concrete_aware_instants():
    calendar = CalendarDefinition(
        calendar_id="new-york", calendar_version="fall-2026", institution_id=7,
        timezone="America/New_York", valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
        weekday_keys=("SUN",), weekday_iso_numbers={"SUN": 7},
        periods=(CalendarPeriod(period_id="p1", weekday_key="SUN", order_index=10, label="Repeated-hour block", starts_at="01:00", ends_at="01:30"),),
    )
    # First 01:00 occurs in EDT; 01:30 in EST. Distinct aware instants disambiguate
    # the repeated wall-clock hour on the fall-back date.
    session = TeachingSession(
        teaching_session_id="dst-session", institution_id=7, academic_year_id=2026,
        calendar_id="new-york", calendar_version="fall-2026", policy_version="p", data_version="d",
        activity_kind="TEACHING", activity_type="L", subject_id=1, component_id="C1",
        participating_section_ids=(1,), faculty=(FacultyAssignment(faculty_id=2, role="LEAD"),), venue_id=3,
        weekday_key="SUN", occupied_period_ids=("p1",),
        starts_at=datetime(2026, 11, 1, 1, 0, tzinfo=ZoneInfo("America/New_York"), fold=0),
        ends_at=datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/New_York"), fold=1),
        recurrence=SessionRecurrence(frequency="WEEKLY", weekday_keys=("SUN",), starts_on=date(2026, 1, 1), ends_on=date(2026, 12, 31)),
    )
    assert validate_session_against_calendar(calendar, session) == session


def test_session_rejects_nonincreasing_utc_instants_across_dst_fold():
    with pytest.raises(ValidationError, match="instant must be earlier"):
        make_session(
            periods=("day-2-block-10",),
            start=datetime(2026, 11, 18, 8, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
            end=datetime(2026, 11, 18, 8, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        )


def make_bridge_fixture():
    calendar = make_calendar()
    teaching = make_session()
    protected = TeachingSession(
        teaching_session_id="protected-counselling", institution_id=7, academic_year_id=2026,
        calendar_id="synthetic-irregular", calendar_version="2026-A", policy_version="policy-3", data_version="data-9",
        activity_kind="PROTECTED_NON_TEACHING", activity_type="COUNSELLING",
        participating_section_ids=(101, 102), weekday_key="WED", occupied_period_ids=("day-2-block-90",),
        starts_at=datetime(2026, 11, 18, 10, 30, tzinfo=ZoneInfo("Asia/Kolkata")),
        ends_at=datetime(2026, 11, 18, 11, 30, tzinfo=ZoneInfo("Asia/Kolkata")),
        recurrence=SessionRecurrence(frequency="WEEKLY", weekday_keys=("WED",), starts_on=date(2026, 1, 1), ends_on=date(2026, 12, 31)),
        protected_authority="Synthetic proposed policy reference", protected_reason="Non-authoritative bridge fixture",
    )
    bindings = (
        LegacyPeriodBinding(period_id="day-2-block-10", time_slot_id=701, day="WED", period=1, starts_at="08:00", ends_at="09:00"),
        LegacyPeriodBinding(period_id="day-2-block-30", time_slot_id=702, day="WED", period=2, starts_at="09:00", ends_at="10:00"),
        LegacyPeriodBinding(period_id="day-2-block-90", time_slot_id=703, day="WED", period=3, starts_at="10:30", ends_at="11:30"),
    )
    entities = LegacyEntityBindings(
        sections=(LegacySectionBinding(section_id=101, section_name="II CSBS", year_level=2), LegacySectionBinding(section_id=102, section_name="II DS-A", year_level=2)),
        subjects=(LegacySubjectBinding(subject_id=12, subject_code="22ST203", subject_name="Probability and Statistics"),),
        venues=(LegacyVenueBinding(venue_id=81, room_code="607"),),
        faculty=(LegacyFacultyBinding(faculty_id=501, faculty_name="Dr Lead"), LegacyFacultyBinding(faculty_id=502, faculty_name="Dr Co")),
        entry_type_by_activity={"L": "L"},
    )
    snapshot = build_session_contract_snapshot(
        calendar=calendar,
        sessions=(teaching, protected),
        period_bindings=bindings,
        entity_bindings=entities,
    )
    return calendar, teaching, protected, bindings, entities, snapshot


def test_bridge_expands_joint_coteaching_span_and_protected_annotation_without_dropping_rows():
    from backend.solver.conflict_checker import ConflictChecker

    _, teaching, protected, _, _, snapshot = make_bridge_fixture()
    verify_snapshot_digest(snapshot)
    assert len(snapshot.legacy_rows) == 4  # two sections x two occupied periods
    assert len(snapshot.sessions) == 2  # protected item remains in the canonical sidecar
    assert all(row.canonical_session_id == teaching.teaching_session_id for row in snapshot.legacy_rows)
    assert all(row.is_global_sync and row.span_periods == 1 for row in snapshot.legacy_rows)
    checked_entries = [
        row.as_legacy_dict() | {"student_count": 30, "room_capacity": 80}
        for row in snapshot.legacy_rows
    ]
    checked = ConflictChecker().detect(checked_entries, context={
        "verified_solver_combined_groups": [{
            "policy_exact_binding": True,
            "section_ids": [101, 102],
            "subject_ids_by_section": {"101": 12, "102": 12},
            "subject_code": "22ST203",
            "component_type": "L",
            "shared_faculty_id": 501,
            "capacity_needed": 60,
            "room_id": "607",
        }],
    })
    assert checked.total_hard_violations == 0

    simulated_read = [row.as_legacy_dict() | {"id": 9000 + index} for index, row in enumerate(snapshot.legacy_rows)]
    restored = restore_sessions_from_legacy_read(snapshot, simulated_read)
    assert {session.teaching_session_id for session in restored} == {teaching.teaching_session_id, protected.teaching_session_id}
    restored_protected = next(session for session in restored if session.activity_kind == "PROTECTED_NON_TEACHING")
    assert restored_protected.protected_authority == protected.protected_authority
    assert restored_protected.component_id is None and restored_protected.subject_id is None


def test_bridge_readback_rejects_missing_duplicate_or_changed_legacy_rows():
    _, _, _, _, _, snapshot = make_bridge_fixture()
    rows = [row.as_legacy_dict() | {"id": 8000 + index} for index, row in enumerate(snapshot.legacy_rows)]
    with pytest.raises(ValueError, match="omitted projected rows"):
        restore_sessions_from_legacy_read(snapshot, rows[:-1])
    with pytest.raises(ValueError, match="duplicated row"):
        restore_sessions_from_legacy_read(snapshot, rows + [rows[0]])
    changed = [dict(row) for row in rows]
    changed[0]["room_id"] = 999
    with pytest.raises(ValueError, match="changed room_id"):
        restore_sessions_from_legacy_read(snapshot, changed)


def test_bridge_projection_rejects_calendar_slot_identity_time_tenant_and_policy_overlap():
    calendar, teaching, protected, bindings, entities, _ = make_bridge_fixture()
    bad_binding = list(bindings)
    bad_binding[0] = bad_binding[0].model_copy(update={"starts_at": "08:01"})
    with pytest.raises(ValueError, match="bounds.*differ"):
        build_session_contract_snapshot(calendar=calendar, sessions=(teaching,), period_bindings=bad_binding, entity_bindings=entities)
    with pytest.raises(ValueError, match="overlaps protected activity"):
        overlapping = protected.model_copy(update={"occupied_period_ids": ("day-2-block-30",), "starts_at": datetime(2026, 11, 18, 9, 0, tzinfo=ZoneInfo("Asia/Kolkata")), "ends_at": datetime(2026, 11, 18, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))})
        build_session_contract_snapshot(calendar=calendar, sessions=(teaching, overlapping), period_bindings=bindings, entity_bindings=entities)
    with pytest.raises(ValueError, match="bindings must cover the calendar exactly"):
        build_session_contract_snapshot(calendar=calendar, sessions=(teaching,), period_bindings=bindings[:-1], entity_bindings=entities)


def test_canonical_calendar_export_uses_exact_times_and_stable_session_uid():
    _, _, _, _, _, snapshot = make_bridge_fixture()
    events = snapshot_for_ics(snapshot)
    event = next(item for item in events if item["activity_kind"] == "TEACHING")
    assert event["starts_at_local"] == "08:00:00"
    assert event["ends_at_local"] == "10:00:00"
    assert event["uid"].startswith("teach-42@")


def test_canonical_ical_uses_first_weekday_in_recurrence_range_and_rejects_multiday_pattern():
    from app.services.calendar_sync_service import CalendarSyncService

    _, teaching, _, _, _, snapshot = make_bridge_fixture()
    ical = CalendarSyncService._build_session_contract_ical("Synthetic", snapshot.model_dump(mode="json"))
    assert "DTSTART;TZID=Asia/Kolkata:20260107T080000" in ical
    assert "DTEND;TZID=Asia/Kolkata:20260107T100000" in ical
    assert "UNTIL=20261231T182959Z" in ical
    late_start = teaching.model_copy(update={
        "recurrence": SessionRecurrence(frequency="WEEKLY", weekday_keys=("WED",),
                                         starts_on=date(2026, 11, 1), ends_on=date(2026, 11, 30)),
    })
    late_snapshot = snapshot.model_copy(update={"sessions": (late_start,), "content_sha256": ""})
    late_snapshot = late_snapshot.model_copy(update={"content_sha256": snapshot_digest(late_snapshot)})
    late_ical = CalendarSyncService._build_session_contract_ical("Synthetic", late_snapshot.model_dump(mode="json"))
    assert "DTSTART;TZID=Asia/Kolkata:20261104T080000" in late_ical
    once = teaching.model_copy(update={
        "recurrence": SessionRecurrence(frequency="ONCE", weekday_keys=("WED",),
                                         starts_on=date(2026, 11, 25), ends_on=date(2026, 11, 25)),
    })
    with pytest.raises(ValueError, match="once occurrence date must equal"):
        validate_session_against_calendar(make_calendar(), once)
    with pytest.raises(ValidationError, match="exactly its session weekday_key"):
        TeachingSession.model_validate({
            **teaching.model_dump(),
            "recurrence": {"frequency": "WEEKLY", "weekday_keys": ("WED", "THU"),
                           "starts_on": date(2026, 1, 1), "ends_on": date(2026, 12, 31)},
        })


def test_canonical_ical_folds_long_utf8_content_lines_at_rfc_octet_limit():
    from app.services.calendar_sync_service import CalendarSyncService

    _, _, _, _, _, snapshot = make_bridge_fixture()
    cal_name = "課程表" * 35
    ical = CalendarSyncService._build_session_contract_ical(
        cal_name, snapshot.model_dump(mode="json"),
    )

    physical_lines = ical.split("\r\n")[:-1]
    assert physical_lines
    assert all(len(line.encode("utf-8")) <= 75 for line in physical_lines)
    reconstructed = []
    for line in physical_lines:
        if line.startswith(" "):
            reconstructed[-1] += line[1:]
        else:
            reconstructed.append(line)
    assert f"X-WR-CALNAME:{cal_name}" in reconstructed


@pytest.mark.asyncio
async def test_canonical_cohort_export_uses_explicit_year_level_for_nonroman_labels(monkeypatch):
    _, _, _, _, _, snapshot = make_bridge_fixture()
    section_bindings = (
        LegacySectionBinding(section_id=101, section_name="College B", year_level=2),
        LegacySectionBinding(section_id=102, section_name="College C", year_level=2),
    )
    entities = snapshot.entity_bindings.model_copy(update={"sections": section_bindings})
    updated = snapshot.model_copy(update={"entity_bindings": entities, "content_sha256": ""})
    updated = updated.model_copy(update={"content_sha256": snapshot_digest(updated)})
    from app.services.timetable_service import TimetableService
    from app.services.calendar_sync_service import CalendarSyncService

    async def canonical_read(*args, **kwargs):
        return {"entries": [], "session_contract_status": "VERIFIED", "session_contract_snapshot": updated.model_dump(mode="json")}

    monkeypatch.setattr(TimetableService, "get_version_timetable", canonical_read)
    cohort_ical = await CalendarSyncService.generate_cohort_ical(object(), "YEAR_2", version_id=9)
    assert "College B" in cohort_ical and "College C" in cohort_ical
    assert "BEGIN:VEVENT" in cohort_ical

    from app.services.export_service import ExportService
    other_branch_section = LegacySectionBinding(section_id=103, section_name="Other Branch", year_level=2)
    separated_sessions = (
        updated.sessions[0],
        updated.sessions[1].model_copy(update={"participating_section_ids": (103,)}),
    )
    branch_snapshot = updated.model_copy(update={
        "sessions": separated_sessions,
        "entity_bindings": entities.model_copy(update={"sections": (*section_bindings, other_branch_section)}),
        "content_sha256": "",
    })
    branch_snapshot = branch_snapshot.model_copy(update={"content_sha256": snapshot_digest(branch_snapshot)})
    async def canonical_read_by_branch(*args, **kwargs):
        return {"entries": [], "session_contract_status": "VERIFIED", "session_contract_snapshot": branch_snapshot.model_dump(mode="json")}

    async def resolve_branch_group(*args, **kwargs):
        return {"section_ids": [101], "label": "CS · 2026-27 · Year 2 · REGULAR", "year_level": 2}

    allowed_sessions = []
    def capture_branch_ical(_name, _snapshot, allowed, _sequences):
        allowed_sessions.append(set(allowed))
        return "captured"

    async def empty_sequences(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(TimetableService, "get_version_timetable", canonical_read_by_branch)
    monkeypatch.setattr(ExportService, "_resolve_cohort_export_group", resolve_branch_group)
    monkeypatch.setattr(CalendarSyncService, "_published_series_sequences", staticmethod(empty_sequences))
    monkeypatch.setattr(CalendarSyncService, "_build_session_contract_ical", staticmethod(capture_branch_ical))
    branch_ical = await CalendarSyncService.generate_cohort_ical(object(), "b10-y9-l2-code-UkVHVUxBUg", version_id=9)
    assert branch_ical == "captured"
    assert allowed_sessions == [{separated_sessions[0].teaching_session_id}]

    missing_year = updated.model_copy(update={
        "entity_bindings": entities.model_copy(update={"sections": (
            LegacySectionBinding(section_id=101, section_name="College B"),
            LegacySectionBinding(section_id=102, section_name="College C", year_level=2),
        )}), "content_sha256": "",
    })
    missing_year = missing_year.model_copy(update={"content_sha256": snapshot_digest(missing_year)})

    async def canonical_read_without_year(*args, **kwargs):
        return {"entries": [], "session_contract_status": "VERIFIED", "session_contract_snapshot": missing_year.model_dump(mode="json")}

    monkeypatch.setattr(TimetableService, "get_version_timetable", canonical_read_without_year)
    with pytest.raises(ValueError, match="lack explicit year_level"):
        await CalendarSyncService.generate_cohort_ical(object(), "YEAR_2", version_id=9)


@pytest.mark.asyncio
async def test_timetable_ical_export_fails_closed_without_verified_canonical_snapshot(monkeypatch):
    from app.services.timetable_service import TimetableService
    from app.services.calendar_sync_service import CalendarSyncService, CanonicalCalendarUnavailable

    async def legacy_read(*args, **kwargs):
        return {
            "entries": [{"section": "II CS-A", "day": "MON", "period": 1}],
            "session_contract_status": "UNAVAILABLE_LEGACY",
            "session_contract_snapshot": None,
        }

    monkeypatch.setattr(TimetableService, "get_version_timetable", legacy_read)
    with pytest.raises(CanonicalCalendarUnavailable, match="verified canonical session snapshot"):
        await CalendarSyncService.generate_master_ical(object(), version_id=9)


def test_canonical_calendar_uses_snapshot_timezone_times_and_stable_uid_only():
    from app.services.calendar_sync_service import CalendarSyncService

    calendar = CalendarDefinition(
        calendar_id="new-york-test", calendar_version="term-2026",
        institution_id=7, timezone="America/New_York",
        valid_from=date(2026, 11, 1), valid_to=date(2026, 12, 1),
        weekday_keys=("SUN",), weekday_iso_numbers={"SUN": 7},
        periods=(CalendarPeriod(
            period_id="sun-morning", weekday_key="SUN", order_index=10,
            label="Sunday block", starts_at="09:15", ends_at="10:15",
        ),),
    )
    session = TeachingSession(
        teaching_session_id="stable-teach-uid-7", institution_id=7,
        academic_year_id=2026, calendar_id="new-york-test",
        calendar_version="term-2026", policy_version="policy-test",
        data_version="data-test", activity_kind="TEACHING", activity_type="L",
        subject_id=1, component_id="MATH-L", participating_section_ids=(10,),
        faculty=(FacultyAssignment(faculty_id=20, role="LEAD"),), venue_id=30,
        weekday_key="SUN", occupied_period_ids=("sun-morning",),
        starts_at=datetime(2026, 11, 1, 9, 15, tzinfo=ZoneInfo("America/New_York")),
        ends_at=datetime(2026, 11, 1, 10, 15, tzinfo=ZoneInfo("America/New_York")),
        recurrence=SessionRecurrence(
            frequency="WEEKLY", weekday_keys=("SUN",),
            starts_on=date(2026, 11, 1), ends_on=date(2026, 12, 1),
        ),
    )
    bindings = (LegacyPeriodBinding(
        period_id="sun-morning", time_slot_id=1, day="SUN", period=1,
        starts_at="09:15", ends_at="10:15",
    ),)
    entities = LegacyEntityBindings(
        sections=(LegacySectionBinding(section_id=10, section_name="Synthetic Section", year_level=1),),
        subjects=(LegacySubjectBinding(subject_id=1, subject_code="MATH", subject_name="Mathematics"),),
        venues=(LegacyVenueBinding(venue_id=30, room_code="ROOM-1"),),
        faculty=(LegacyFacultyBinding(faculty_id=20, faculty_name="Dr. Test"),),
        entry_type_by_activity={"L": "L"},
    )
    snapshot = build_session_contract_snapshot(
        calendar=calendar, sessions=(session,), period_bindings=bindings,
        entity_bindings=entities,
    )

    first = CalendarSyncService._build_session_contract_ical("Synthetic", snapshot.model_dump(mode="json"))
    second = CalendarSyncService._build_session_contract_ical("Synthetic", snapshot.model_dump(mode="json"))

    assert "X-WR-TIMEZONE:America/New_York" in first
    assert f"UID:stable-teach-uid-7@{calendar.calendar_id}.timetable.local" in first
    assert "DTSTART;TZID=America/New_York:20261101T091500" in first
    assert "DTEND;TZID=America/New_York:20261101T101500" in first
    assert "RRULE:FREQ=WEEKLY;BYDAY=SU;UNTIL=20261202T045959Z" in first
    non_dtstamp = "\n".join(
        line for line in first.splitlines() if not line.startswith("DTSTAMP:")
    )
    assert "20261005" not in non_dtstamp and "20270101" not in non_dtstamp
    assert "EXDATE" not in first  # no holiday authority exists in this contract
    assert [line for line in first.splitlines() if line.startswith("UID:")] == [
        line for line in second.splitlines() if line.startswith("UID:")
    ]


@pytest.mark.asyncio
async def test_authenticated_faculty_export_service_uses_verified_canonical_calendar(monkeypatch):
    _, teaching, _, _, _, snapshot = make_bridge_fixture()
    from app.services.timetable_service import TimetableService
    from app.services.export_service import ExportService

    async def canonical_read(*args, **kwargs):
        return {"session_contract_status": "VERIFIED", "session_contract_snapshot": snapshot.model_dump(mode="json")}

    monkeypatch.setattr(TimetableService, "get_version_timetable", canonical_read)
    ical = await ExportService.generate_ical_export(object(), faculty_id=501, version_id=77)
    assert "BEGIN:VEVENT" in ical
    assert f"UID:{teaching.teaching_session_id}@" in ical
    assert "DTSTART;TZID=Asia/Kolkata:20260107T080000" in ical
    assert "DTEND;TZID=Asia/Kolkata:20260107T100000" in ical
    assert "RRULE:FREQ=WEEKLY;BYDAY=WE;UNTIL=" in ical
    assert "081500" not in ical
    other_faculty = await ExportService.generate_ical_export(object(), faculty_id=999, version_id=77)
    assert "BEGIN:VEVENT" not in other_faculty
