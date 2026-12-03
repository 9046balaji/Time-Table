from datetime import time
from types import SimpleNamespace

import pytest

from app.services.solver_calendar_inputs import (
    InvalidSolverCalendar,
    build_dynamic_multi_shift_timegrid_inputs,
)


def _row(row_id, shift, period, start, end, *, label=None):
    return SimpleNamespace(
        id=row_id,
        shift_id=shift,
        day="MON",
        period=period,
        start_time=time.fromisoformat(start),
        end_time=time.fromisoformat(end),
        is_blocked=period is None,
        slot_label=label or (f"P{period}" if period is not None else "BREAK"),
        block_reason="MEAL_INTERVAL:Lunch" if period is None else None,
    )


@pytest.mark.no_db
def test_multi_shift_calendar_keeps_overlapping_coordinates_and_breaks_separate():
    result = build_dynamic_multi_shift_timegrid_inputs(
        SimpleNamespace(working_days=["MON"]),
        [
            _row(1, "MORNING", 1, "08:00", "08:50"),
            _row(2, "MORNING", None, "08:50", "09:00", label="Morning meal"),
            _row(3, "MORNING", 2, "09:00", "09:50"),
            _row(4, "EVENING", 1, "14:00", "14:50"),
            _row(5, "EVENING", None, "14:50", "15:10", label="Evening meal"),
            _row(6, "EVENING", 2, "15:10", "16:00"),
        ],
        shift_codes=["morning", "EVENING"],
        working_days_by_shift={"MORNING": ["MON"], "EVENING": ["MON"]},
    )

    assert {(row["shift_id"], row["day"], row["period"]) for row in result.teaching_slots} == {
        ("MORNING", "MON", 1), ("MORNING", "MON", 2),
        ("EVENING", "MON", 1), ("EVENING", "MON", 2),
    }
    assert {(row["shift_id"], row["slot_name"]) for row in result.blocked_intervals} == {
        ("MORNING", "Morning meal"), ("EVENING", "Evening meal"),
    }
    assert len({row["id"] for row in result.teaching_slots + result.blocked_intervals}) == 6


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("shift_codes", "rows", "working_days_by_shift", "message"),
    [
        (["MORNING", "morning"], [_row(1, "MORNING", 1, "08:00", "08:50")], None, "unique"),
        (["MORNING", "EVENING"], [_row(1, "MORNING", 1, "08:00", "08:50")], None, "EVENING has no calendar"),
        (["MORNING", "EVENING"], [
            _row(1, "MORNING", 1, "08:00", "08:50"),
            _row(1, "EVENING", 1, "14:00", "14:50"),
        ], None, "reused"),
        (["MORNING"], [
            _row(1, "MORNING", 1, "08:00", "08:50"),
            _row(1, "MORNING", 2, "08:50", "09:40"),
        ], None, "reused"),
        (["MORNING"], [_row(1, "MORNING", 1, "08:00", "08:50")], {"EVENING": ["MON"]}, "exactly the selected shifts"),
    ],
)
def test_multi_shift_calendar_rejects_ambiguous_or_incomplete_inputs(
    shift_codes, rows, working_days_by_shift, message,
):
    with pytest.raises(InvalidSolverCalendar, match=message):
        build_dynamic_multi_shift_timegrid_inputs(
            SimpleNamespace(working_days=["MON"]),
            rows,
            shift_codes=shift_codes,
            working_days_by_shift=working_days_by_shift,
        )
