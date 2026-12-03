from datetime import time
from types import SimpleNamespace

import pytest

from app.services.solver_calendar_inputs import InvalidSolverCalendar, build_dynamic_timegrid_inputs


@pytest.mark.parametrize(
    ("period", "is_blocked", "slot_label", "message"),
    [
        (None, False, "Lunch", "must be marked blocked"),
        (None, True, None, "require a label"),
        (0, False, "Lunch", "must be marked blocked"),
        (0, True, "  ", "require a label"),
        (-1, False, "Invalid", "reserved for explicitly blocked intervals"),
        (-1, True, "  ", "require a label"),
    ],
)
@pytest.mark.no_db
def test_dynamic_calendar_rejects_malformed_non_teaching_intervals(
    period, is_blocked, slot_label, message
):
    institution = SimpleNamespace(working_days=["MON"], daily_periods=1)
    rows = [
        SimpleNamespace(
            id=1,
            shift_id="REGULAR",
            day="MON",
            period=1,
            slot_label="P1",
            start_time=time(8, 0),
            end_time=time(8, 50),
            is_blocked=False,
            block_reason=None,
        ),
        SimpleNamespace(
            id=2,
            shift_id="REGULAR",
            day="MON",
            period=period,
            slot_label=slot_label,
            start_time=time(9, 0),
            end_time=time(9, 15),
            is_blocked=is_blocked,
            block_reason=None,
        ),
    ]

    with pytest.raises(InvalidSolverCalendar, match=message):
        build_dynamic_timegrid_inputs(institution, rows)


@pytest.mark.no_db
def test_dynamic_calendar_accepts_negative_storage_period_for_labeled_blocked_interval():
    institution = SimpleNamespace(working_days=["MON"], daily_periods=1)
    rows = [
        SimpleNamespace(
            id=1,
            shift_id="REGULAR",
            day="MON",
            period=1,
            slot_label="P1",
            start_time=time(8, 0),
            end_time=time(8, 50),
            is_blocked=False,
            block_reason=None,
        ),
        SimpleNamespace(
            id=2,
            shift_id="REGULAR",
            day="MON",
            period=-1,
            slot_label="Tea break",
            start_time=time(8, 50),
            end_time=time(9, 5),
            is_blocked=True,
            block_reason="INSTITUTIONAL_BREAK:Tea break",
        ),
    ]

    result = build_dynamic_timegrid_inputs(institution, rows)

    assert len(result.teaching_slots) == 1
    assert len(result.blocked_intervals) == 1
    assert result.blocked_intervals[0]["period"] is None
    assert result.blocked_intervals[0]["slot_name"] == "Tea break"
