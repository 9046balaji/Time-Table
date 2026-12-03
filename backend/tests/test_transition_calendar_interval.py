from datetime import time
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.institutional_configure import TimeSlotCreate
from app.schemas.multi_campus import BreakWindowInput, PeriodConfigSlotInput
from app.services.multi_campus_timegrid_service import (
    _decode_interval_and_reason,
    _encode_block_reason,
)
from app.services.solver_calendar_inputs import _decode_interval_type


def _transition_row(**overrides):
    payload = {
        "day": "MON",
        "period": -1,
        "slot_label": "TRANSITION 1",
        "start_time": time(10, 30),
        "end_time": time(10, 50),
        "is_blocked": True,
        "block_reason": "between teaching windows",
        "interval_type": "TRANSITION",
    }
    payload.update(overrides)
    return PeriodConfigSlotInput(**payload)


def test_transition_is_a_blocked_non_coordinate_and_round_trips_its_type():
    row = _transition_row()

    stored_reason = _encode_block_reason(row.interval_type, row.block_reason)
    interval_type, reason = _decode_interval_and_reason(stored_reason, row.is_blocked)

    assert row.period < 0
    assert row.is_blocked is True
    assert (interval_type, reason) == ("TRANSITION", "between teaching windows")


@pytest.mark.no_db
def test_solver_calendar_preserves_transition_type_from_config_or_time_slot():
    assert _decode_interval_type(SimpleNamespace(
        block_reason="TRANSITION:between teaching windows",
        slot_label="Passing transition",
        is_blocked=True,
    )) == "TRANSITION"
    assert _decode_interval_type(SimpleNamespace(
        block_reason=None,
        slot_label="TRANSITION 1",
        is_blocked=True,
    )) == "TRANSITION"


@pytest.mark.parametrize(
    "overrides",
    [
        {"is_blocked": False},
        {"period": 2},
        {"slot_label": " "},
    ],
)
def test_transition_rejects_teaching_coordinates_unblocked_rows_or_missing_label(overrides):
    with pytest.raises(ValidationError, match="Transition intervals"):
        _transition_row(**overrides)


def test_legacy_untyped_blocked_interval_keeps_its_existing_default():
    assert _decode_interval_and_reason("TEA BREAK", True) == (
        "INSTITUTIONAL_BREAK",
        "TEA BREAK",
    )


def test_time_slot_schema_accepts_composite_teaching_span_but_not_blocked_span():
    teaching = TimeSlotCreate(
        day="MON",
        period=1,
        slot_label="P1-P2 LAB",
        start_time=time(8, 30),
        end_time=time(10, 30),
        coordinate_span=2,
    )
    assert teaching.coordinate_span == 2

    with pytest.raises(ValidationError, match="Coordinate spans apply only to teaching"):
        TimeSlotCreate(
            day="MON",
            period=None,
            slot_label="TRANSITION",
            start_time=time(10, 30),
            end_time=time(10, 50),
            coordinate_span=2,
            is_blocked=True,
        )


def test_break_window_accepts_transitions_but_not_teaching_interval_type():
    transition = BreakWindowInput(
        label="Transition 1",
        interval_type="TRANSITION",
        after_period=2,
        duration_minutes=20,
    )
    assert transition.interval_type == "TRANSITION"

    with pytest.raises(ValidationError):
        BreakWindowInput(
            label="Invalid teaching type",
            interval_type="TEACHING_PERIOD",
            after_period=2,
            duration_minutes=20,
        )
