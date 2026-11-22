from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.schemas.session_contract import (
    CalendarBreak,
    CalendarDefinition,
    CalendarPeriod,
    FacultyAssignment,
    SessionRecurrence,
    TeachingSession,
)
from app.services.canonical_session_schedule_validator import validate_canonical_session_schedule
from app.services.session_compatibility_bridge import (
    LegacyEntityBindings,
    LegacyFacultyBinding,
    LegacyPeriodBinding,
    LegacySectionBinding,
    LegacySubjectBinding,
    LegacyVenueBinding,
    SessionContractSnapshot,
    snapshot_digest,
)


def _calendar(*, with_break=True):
    monday = (
        CalendarPeriod(period_id="mon-p1", weekday_key="MON", order_index=1,
                       label="P1", starts_at="08:00", ends_at="09:00"),
        CalendarPeriod(period_id="mon-p2", weekday_key="MON", order_index=2,
                       label="P2", starts_at="09:00", ends_at="10:00"),
        CalendarPeriod(period_id="mon-p3", weekday_key="MON", order_index=3,
                       label="P3", starts_at="10:15" if with_break else "10:00", ends_at="11:00"),
    )
    tuesday = (
        CalendarPeriod(period_id="tue-p1", weekday_key="TUE", order_index=1,
                       label="P1", starts_at="08:00", ends_at="09:00"),
        CalendarPeriod(period_id="tue-p2", weekday_key="TUE", order_index=2,
                       label="P2", starts_at="09:00", ends_at="10:00"),
        CalendarPeriod(period_id="tue-p3", weekday_key="TUE", order_index=3,
                       label="P3", starts_at="10:15" if with_break else "10:00", ends_at="11:00"),
    )
    return CalendarDefinition(
        calendar_id="calendar-test", calendar_version="2026-A", institution_id=7,
        timezone="UTC", valid_from=date(2026, 1, 1), valid_to=date(2026, 12, 31),
        weekday_keys=("MON", "TUE"), weekday_iso_numbers={"MON": 1, "TUE": 2},
        periods=monday + tuesday,
        breaks=tuple(
            CalendarBreak(break_id=f"{day}-BREAK", weekday_key=day, label="Break",
                          starts_at="10:00", ends_at="10:15")
            for day in ("MON", "TUE")
        ) if with_break else (),
    )


def _bindings(calendar):
    day_by_weekday = {1: "MON", 2: "TUE"}
    period_bindings = tuple(
        LegacyPeriodBinding(
            period_id=period.period_id,
            time_slot_id=1000 + index,
            day=day_by_weekday[calendar.weekday_iso_numbers[period.weekday_key]],
            period=period.order_index,
            starts_at=period.starts_at,
            ends_at=period.ends_at,
        )
        for index, period in enumerate(calendar.periods, start=1)
    )
    entity_bindings = LegacyEntityBindings(
        sections=(LegacySectionBinding(section_id=101, section_name="II-CS-A"),
                  LegacySectionBinding(section_id=102, section_name="II-DS-A")),
        subjects=(LegacySubjectBinding(subject_id=12, subject_code="CS101", subject_name="Algorithms"),
                  LegacySubjectBinding(subject_id=13, subject_code="DS101", subject_name="Data Science")),
        venues=(LegacyVenueBinding(venue_id=81, room_code="R101"),
                LegacyVenueBinding(venue_id=82, room_code="R102")),
        faculty=(LegacyFacultyBinding(faculty_id=501, faculty_name="Faculty One"),
                 LegacyFacultyBinding(faculty_id=502, faculty_name="Faculty Two")),
        entry_type_by_activity={"L": "LECTURE", "P": "LAB"},
    )
    return period_bindings, entity_bindings


def _session(
    calendar,
    *,
    sid="S1",
    sections=(101,),
    subject_id=12,
    component_id="CS101-L",
    faculty_ids=(501,),
    venue_id=81,
    weekday="MON",
    period_ids=("mon-p1",),
    activity_type="L",
):
    periods_by_id = {period.period_id: period for period in calendar.periods}
    first = periods_by_id[period_ids[0]]
    last = periods_by_id[period_ids[-1]]
    iso_day = calendar.weekday_iso_numbers[weekday]
    starts_on = date(2026, 1, 1)
    occurrence = starts_on.replace(day=1)
    while occurrence.isoweekday() != iso_day:
        from datetime import timedelta
        occurrence += timedelta(days=1)
    zone = ZoneInfo(calendar.timezone)
    return TeachingSession(
        teaching_session_id=sid,
        institution_id=calendar.institution_id,
        academic_year_id=2026,
        calendar_id=calendar.calendar_id,
        calendar_version=calendar.calendar_version,
        policy_version="policy-test-v1",
        data_version="data-test-v1",
        activity_kind="TEACHING",
        activity_type=activity_type,
        subject_id=subject_id,
        component_id=component_id,
        participating_section_ids=sections,
        faculty=tuple(FacultyAssignment(faculty_id=fid, role="LEAD") for fid in faculty_ids),
        venue_id=venue_id,
        weekday_key=weekday,
        occupied_period_ids=period_ids,
        starts_at=datetime.combine(occurrence, first.starts_at, tzinfo=zone),
        ends_at=datetime.combine(occurrence, last.ends_at, tzinfo=zone),
        recurrence=SessionRecurrence(
            frequency="WEEKLY", weekday_keys=(weekday,),
            starts_on=date(2026, 1, 1), ends_on=date(2026, 12, 31),
        ),
    )


def _snapshot(calendar, *sessions):
    period_bindings, entity_bindings = _bindings(calendar)
    snapshot = SessionContractSnapshot(
        calendar=calendar,
        sessions=tuple(sessions),
        period_bindings=period_bindings,
        entity_bindings=entity_bindings,
    )
    return snapshot.model_copy(update={"content_sha256": snapshot_digest(snapshot)})


def _validate(snapshot, calendar=None, *, venue_kinds=None):
    return validate_canonical_session_schedule(
        snapshot,
        calendar=calendar or snapshot.calendar,
        venue_kind_by_id=venue_kinds if venue_kinds is not None else {81: "PHYSICAL", 82: "PHYSICAL"},
    )


def test_valid_canonical_session_passes_without_mutating_snapshot():
    calendar = _calendar()
    session = _session(calendar)
    snapshot = _snapshot(calendar, session)
    before = snapshot.model_dump(mode="json")

    report = _validate(snapshot)

    assert report.status == "PASS"
    assert report.sessions_evaluated == 1
    assert report.violations == ()
    assert snapshot.model_dump(mode="json") == before


@pytest.mark.parametrize(
    ("case", "left_kwargs", "right_kwargs", "expected_code"),
    [
        ("section", {}, {"sid": "S2", "faculty_ids": (502,), "venue_id": 82}, "SECTION_EXCLUSIVITY"),
        ("faculty", {}, {"sid": "S2", "sections": (102,), "venue_id": 82}, "FACULTY_EXCLUSIVITY"),
        ("venue", {}, {"sid": "S2", "sections": (102,), "faculty_ids": (502,)}, "PHYSICAL_VENUE_EXCLUSIVITY"),
    ],
)
def test_independent_validator_reports_each_resource_collision(case, left_kwargs, right_kwargs, expected_code):
    calendar = _calendar()
    report = _validate(
        _snapshot(calendar, _session(calendar, **left_kwargs), _session(calendar, **right_kwargs))
    )

    matching = [item for item in report.violations if item.code == expected_code]
    assert report.status == "FAIL", case
    assert len(matching) == 1
    assert matching[0].period_id == "mon-p1"
    assert set(matching[0].session_ids) == {"S1", "S2"}


def test_explicit_virtual_binding_exempts_only_physical_venue_collision():
    calendar = _calendar()
    snapshot = _snapshot(
        calendar,
        _session(calendar, sid="S1", sections=(101,), faculty_ids=(501,), venue_id=81),
        _session(calendar, sid="S2", sections=(102,), faculty_ids=(502,), venue_id=81),
    )

    report = _validate(snapshot, venue_kinds={81: "VIRTUAL", 82: "PHYSICAL"})

    assert report.status == "PASS"
    assert report.violations == ()


def test_calendar_identity_mismatch_fails_closed():
    calendar = _calendar()
    snapshot = _snapshot(calendar, _session(calendar))
    other_calendar = calendar.model_copy(update={"calendar_version": "different-version"})

    report = _validate(snapshot, calendar=other_calendar)

    assert report.status == "FAIL"
    assert report.violations[0].code == "CALENDAR_IDENTITY_MISMATCH"
    assert report.sessions_evaluated == 0


@pytest.mark.parametrize("invalid_kind", ["span", "break"])
def test_invalid_lab_span_and_break_crossing_are_reported(invalid_kind):
    calendar = _calendar(with_break=(invalid_kind == "break"))
    if invalid_kind == "span":
        base = _session(calendar, activity_type="L", period_ids=("mon-p1",))
        invalid = base.model_copy(update={
            "activity_type": "P",
            "occupied_period_ids": ("mon-p1", "mon-p2", "mon-p3"),
            "ends_at": datetime(2026, 1, 5, 11, 0, tzinfo=ZoneInfo("UTC")),
        })
    else:
        base = _session(calendar, activity_type="P", period_ids=("mon-p2",))
        invalid = base.model_copy(update={
            "occupied_period_ids": ("mon-p2", "mon-p3"),
            "ends_at": datetime(2026, 1, 5, 11, 0, tzinfo=ZoneInfo("UTC")),
        })
    snapshot = _snapshot(calendar, invalid)

    report = _validate(snapshot)

    assert report.status == "FAIL"
    assert report.violations[0].code == "SESSION_CALENDAR_INVALID"
    if invalid_kind == "span":
        assert "limited to two continuous periods" in report.violations[0].message
    else:
        assert "crosses protected break" in report.violations[0].message


def test_one_explicit_joint_session_is_counted_once_and_does_not_self_clash():
    calendar = _calendar()
    session = _session(calendar, sections=(101, 102))
    report = _validate(_snapshot(calendar, session))

    assert report.status == "PASS"
    assert report.sessions_evaluated == 1
    assert report.violations == ()


def test_missing_or_ambiguous_venue_kind_binding_fails_closed():
    calendar = _calendar()
    snapshot = _snapshot(calendar, _session(calendar))

    missing = _validate(snapshot, venue_kinds={})
    assert missing.status == "FAIL"
    assert any(item.code == "VENUE_KIND_BINDING_MISSING" for item in missing.violations)

    invalid = _validate(snapshot, venue_kinds={81: "MAYBE"})
    assert invalid.status == "FAIL"
    assert any(item.code == "VENUE_KIND_BINDING_INVALID" for item in invalid.violations)


def test_missing_used_period_binding_fails_closed():
    calendar = _calendar()
    session = _session(calendar)
    snapshot = _snapshot(calendar, session)
    incomplete = snapshot.model_copy(update={
        "period_bindings": tuple(binding for binding in snapshot.period_bindings
                                  if binding.period_id != "mon-p1"),
        "content_sha256": "",
    })
    incomplete = incomplete.model_copy(update={"content_sha256": snapshot_digest(incomplete)})

    report = _validate(incomplete)

    assert report.status == "FAIL"
    assert any(item.code == "PERIOD_BINDING_MISSING" for item in report.violations)
    assert any(item.code == "SESSION_PERIOD_BINDING_MISSING" for item in report.violations)
