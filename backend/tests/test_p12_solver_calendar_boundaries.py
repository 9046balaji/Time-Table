"""Direct legacy solver entry points must fail closed outside the supported calendar."""

import pytest

from app.services.solver_calendar_inputs import (
    InvalidSolverCalendar,
    validate_legacy_solver_time_slots,
)
from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver
from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
from backend.tasks.solver_tasks import _calendar_candidate_errors


def test_direct_solver_calendar_validator_rejects_sunday_and_period_nine():
    with pytest.raises(InvalidSolverCalendar, match="does not support weekday"):
        validate_legacy_solver_time_slots([
            {"id": 1, "day": "SUN", "period": 1, "is_blocked": False},
        ])


@pytest.mark.parametrize("period", [float("inf"), float("nan"), 1.5, "not-a-period"])
def test_direct_solver_calendar_validator_rejects_malformed_period_values(period):
    with pytest.raises(InvalidSolverCalendar):
        validate_legacy_solver_time_slots([
            {"id": 3, "day": "MON", "period": period, "is_blocked": False},
        ])
    with pytest.raises(InvalidSolverCalendar, match="supports teaching periods 1–8"):
        validate_legacy_solver_time_slots([
            {"id": 2, "day": "MON", "period": 9, "is_blocked": False},
        ])


def test_direct_hybrid_calendar_does_not_silently_ignore_unsupported_coordinates():
    # Dynamic multi-institution calendars support Sunday; out-of-range periods
    # and unknown weekdays must still fail closed.
    assert HybridCPSATSolver._available_calendar_slots([
        {"id": 1, "day": "SUN", "period": 1, "is_blocked": False},
    ]) is not None
    with pytest.raises(InvalidSolverCalendar, match="supports teaching periods 1–8"):
        HybridCPSATSolver._available_calendar_slots([
            {"id": 2, "day": "MON", "period": 9, "is_blocked": False},
        ])


def test_local_repair_rejects_period_nine_calendar_row():
    calendar, error = LearnedLNSRepairSolver._calendar([
        {"id": 1, "day": "MON", "period": 17, "is_blocked": False},
    ])
    assert calendar == {}
    assert error and "unsupported day/period coordinate" in error


def test_ga_candidate_is_not_validated_when_outside_supplied_calendar():
    errors = _calendar_candidate_errors(
        [{"section": "SYNTH-A", "day": "TUE", "period": 2}],
        [{"id": 1, "day": "MON", "period": 1, "is_blocked": False}],
    )
    assert errors
    assert "unavailable coordinates" in errors[0]


def test_ga_candidate_must_occupy_each_period_of_its_span():
    errors = _calendar_candidate_errors(
        [{"section": "SYNTH-A", "day": "MON", "period": 1, "span_periods": 2}],
        [{"id": 1, "day": "MON", "period": 1, "is_blocked": False}],
    )
    assert errors
    assert "('MON', 2)" in errors[0]
