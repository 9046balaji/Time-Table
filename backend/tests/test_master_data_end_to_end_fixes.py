from datetime import datetime, time
from types import SimpleNamespace
import inspect
import pytest

from app.api.v1.calendar import _entry_datetimes, build_ics_content
from backend.solver.csat_solver import CPSATSolver


pytestmark = pytest.mark.no_db


def test_calendar_uses_exact_period_times_and_full_lab_span():
    entry = SimpleNamespace(
        time_slot=SimpleNamespace(start_time=time(10, 10), period=3),
        span_periods=3,
    )

    start, end = _entry_datetimes(entry, datetime(2026, 10, 5))

    assert start == "20261005T101000"
    assert end == "20261005T124000"


def test_empty_calendar_does_not_fabricate_placeholder_event():
    content = build_ics_content("Empty schedule", [])

    assert "BEGIN:VEVENT" not in content
    assert "Schedule Placeholder" not in content


def test_solver_accepts_persisted_faculty_policy_maps():
    parameters = inspect.signature(CPSATSolver.solve).parameters

    assert "faculty_weekly_caps" in parameters
    assert "faculty_daily_caps" in parameters
    assert "faculty_cadres" in parameters
