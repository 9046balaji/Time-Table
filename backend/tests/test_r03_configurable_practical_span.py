"""R03 tests: configurable 2-, 3-, and 4-period institutional practical spans."""

from __future__ import annotations

from datetime import date, datetime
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


def _calendar(num_periods: int) -> CalendarDefinition:
    periods = tuple(
        CalendarPeriod(
            period_id=f"p{i}",
            weekday_key="WED",
            order_index=i * 10,
            label=f"P{i}",
            starts_at=f"{8 + i - 1:02d}:00",
            ends_at=f"{8 + i:02d}:00",
        )
        for i in range(1, num_periods + 1)
    )
    return CalendarDefinition(
        calendar_id=f"cal-{num_periods}p",
        calendar_version="1",
        institution_id=9,
        timezone="UTC",
        valid_from=date(2026, 1, 1),
        valid_to=date(2026, 12, 31),
        weekday_keys=("WED",),
        weekday_iso_numbers={"WED": 3},
        periods=periods,
    )


def _lab_session(calendar: CalendarDefinition, span: int) -> TeachingSession:
    return TeachingSession(
        teaching_session_id=f"lab-{span}p",
        institution_id=9,
        academic_year_id=2026,
        calendar_id=calendar.calendar_id,
        calendar_version="1",
        policy_version="p1",
        data_version="d1",
        activity_kind="TEACHING",
        activity_type="P",
        subject_id=12,
        component_id="SUB-12-P",
        participating_section_ids=(101,),
        faculty=(FacultyAssignment(faculty_id=501, role="LEAD"),),
        venue_id=81,
        weekday_key="WED",
        occupied_period_ids=tuple(f"p{i}" for i in range(1, span + 1)),
        starts_at=datetime(2026, 11, 18, 8, 0, tzinfo=ZoneInfo("UTC")),
        ends_at=datetime(2026, 11, 18, 8 + span, 0, tzinfo=ZoneInfo("UTC")),
        recurrence=SessionRecurrence(
            frequency="WEEKLY",
            weekday_keys=("WED",),
            starts_on=date(2026, 1, 1),
            ends_on=date(2026, 12, 31),
        ),
    )


@pytest.mark.parametrize("span", [2, 3, 4])
def test_institution_policy_allows_configured_practical_span(span: int):
    cal = _calendar(5)
    sess = _lab_session(cal, span)
    assert validate_session_against_calendar(cal, sess, max_practical_periods=span)
    if span > 2:
        with pytest.raises(ValueError, match="limited to two continuous periods"):
            validate_session_against_calendar(cal, sess)  # default policy stays 2
    with pytest.raises(ValueError, match=f"limited to {span} continuous periods" if span != 2 else "limited to two"):
        validate_session_against_calendar(cal, _lab_session(cal, span + 1), max_practical_periods=span)


@pytest.mark.parametrize("span", [2, 3, 4])
def test_lns_repair_respects_configured_max_practical_periods(span: int):
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver

    entry = {"id": f"lab-{span}", "type": "P", "span_periods": span}
    assert LearnedLNSRepairSolver._span(entry, max_practical_periods=span) == span
    if span > 2:
        assert LearnedLNSRepairSolver._span(entry) is None  # default policy remains 2
    assert LearnedLNSRepairSolver._span({"id": f"lab-{span + 1}", "type": "P", "span_periods": span + 1}, max_practical_periods=span) is None

    time_slots = [
        {"id": i, "day": "MON", "period": i, "slot_label": f"P{i}", "is_available": True}
        for i in range(1, span + 2)
    ]
    rooms = [{"code": "LAB-1", "room_type": "lab", "capacity": 40}]
    bad_entries = [{
        "id": "e1", "section_id": "S1", "subject_id": "CS101P", "type": "P",
        "span_periods": span, "day": "MON", "period": 1, "room": "LAB-1",
        "faculty_id": "F1", "enrollment": 30, "allowed_start_periods": [1, 2],
    }]
    demand = {("S1", "CS101P", "P"): span}
    # Default policy rejects span > 2
    if span > 2:
        res_default = LearnedLNSRepairSolver.solve_bounded_local_repair(
            bad_entries, {"e1"}, rooms, time_slots=time_slots, required_demand=demand,
        )
        assert res_default["status"] == "REJECTED"
        assert res_default["accepted"] is False
    # Configured policy accepts span up to max_practical_periods (without acceptance_context it returns NOT_EVALUATED, not span-REJECTED)
    res_cfg = LearnedLNSRepairSolver.solve_bounded_local_repair(
        bad_entries, {"e1"}, rooms, time_slots=time_slots, required_demand=demand,
        max_practical_periods=span,
    )
    assert res_cfg["status"] == "NOT_EVALUATED"
    assert res_cfg.get("candidate_status") in {"OPTIMAL", "FEASIBLE"}
