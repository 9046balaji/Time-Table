from datetime import time
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.api.v1.solve import SuggestCascadeRequest
from app.core.calendar_limits import MAX_CALENDAR_PERIODS
from app.schemas.multi_campus import BreakWindowInput, PeriodConfigSlotInput, TimeGridPresetRequest
from app.services.calendar_completeness_service import CalendarCompletenessService
from app.services.solver_calendar_inputs import build_dynamic_timegrid_inputs
from backend.solver.csat_solver import CPSATSolver


def test_configured_calendar_schemas_share_the_p16_bound():
    row = PeriodConfigSlotInput(
        day="MON",
        period=MAX_CALENDAR_PERIODS,
        slot_label=f"P{MAX_CALENDAR_PERIODS}",
        start_time=time(15, 0),
        end_time=time(15, 50),
    )
    preset = TimeGridPresetRequest(
        daily_periods=MAX_CALENDAR_PERIODS,
        expected_working_days=["MON"],
        expected_periods_by_day={"MON": [MAX_CALENDAR_PERIODS]},
    )
    final_break = BreakWindowInput(
        label="End of day",
        after_period=MAX_CALENDAR_PERIODS,
        duration_minutes=10,
    )
    request = SuggestCascadeRequest(
        entries=[],
        target_index=0,
        desired_day="MON",
        desired_period=MAX_CALENDAR_PERIODS,
        desired_room="R1",
        rooms=[],
    )

    assert row.period == preset.daily_periods == final_break.after_period == request.desired_period == MAX_CALENDAR_PERIODS
    assert preset.expected_periods_by_day == {"MON": [MAX_CALENDAR_PERIODS]}
    with pytest.raises(ValidationError):
        PeriodConfigSlotInput(
            day="MON",
            period=MAX_CALENDAR_PERIODS + 1,
            slot_label="P17",
            start_time=time(15, 0),
            end_time=time(15, 50),
        )
    with pytest.raises(ValidationError):
        SuggestCascadeRequest(
            entries=[], target_index=0, desired_day="MON",
            desired_period=MAX_CALENDAR_PERIODS + 1, desired_room="R1", rooms=[],
        )


def test_dynamic_solver_and_calendar_readiness_accept_p16():
    row = SimpleNamespace(
        id=160,
        shift_id="REGULAR",
        day="MON",
        period=MAX_CALENDAR_PERIODS,
        slot_label=f"P{MAX_CALENDAR_PERIODS}",
        start_time=time(15, 0),
        end_time=time(15, 50),
        coordinate_span=1,
        is_blocked=False,
        block_reason="TEACHING_PERIOD",
    )
    solver_calendar = build_dynamic_timegrid_inputs(
        SimpleNamespace(working_days=["MON"]),
        [row],
        shift_id="REGULAR",
        working_days=["MON"],
    )
    status, days, periods = CalendarCompletenessService._scope_expectations(SimpleNamespace(
        expected_working_days=["MON"],
        expected_periods_by_day={"MON": [MAX_CALENDAR_PERIODS]},
    ))

    assert solver_calendar.teaching_slots[0]["period"] == MAX_CALENDAR_PERIODS
    assert (status, days, periods) == ("VALID", ["MON"], {"MON": [MAX_CALENDAR_PERIODS]})


def test_pinned_cascade_candidate_horizon_includes_p16():
    entry = {
        "section": "I CS A",
        "subject": "CS101",
        "subject_code": "CS101",
        "type": "L",
        "day": "MON",
        "period": 3,
        "room": "601",
        "faculty": "Dr. Alpha",
        "student_count": 60,
    }
    rooms = [{"id": 1, "code": "601", "room_type": "classroom", "capacity": 65}]

    result = CPSATSolver().suggest_cascade_moves(
        current_entries=[entry],
        target_index=0,
        desired_day="MON",
        desired_period=MAX_CALENDAR_PERIODS,
        desired_room_code="601",
        available_rooms=rooms,
        max_suggestions=1,
        timeout_seconds=0.1,
    )

    assert result["suggestions"]
    assert result["suggestions"][0]["entries"][0]["period"] == MAX_CALENDAR_PERIODS
