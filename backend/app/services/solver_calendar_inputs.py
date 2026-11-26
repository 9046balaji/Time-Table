"""Translate a tenant's persisted calendar into legacy CP-SAT slot inputs."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import time
from types import SimpleNamespace
from typing import Any


SOLVER_DAY_ORDER = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
_DAY_ALIASES = {
    "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
    "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT",
}


class InvalidSolverCalendar(ValueError):
    """The institution calendar or persisted period rows are inconsistent."""


def validate_legacy_solver_time_slots(rows: Any) -> set[tuple[str, int]]:
    """Validate coordinates passed directly to the legacy six-day/eight-period solvers.

    This accepts partial grids for small synthetic tests, but rejects coordinates
    that the solver's static day/period rules cannot represent. Blocked rows are
    validated for uniqueness and omitted from the returned available set.
    """
    if not isinstance(rows, list) or not rows:
        raise InvalidSolverCalendar("An explicit non-empty solver time-slot list is required")
    seen: set[tuple[str, int]] = set()
    available: set[tuple[str, int]] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise InvalidSolverCalendar(f"Solver time-slot row {index} must be a mapping")
        raw_day = str(row.get("day") or "").strip().upper()
        day = _DAY_ALIASES.get(raw_day, raw_day)
        if day not in SOLVER_DAY_ORDER:
            raise InvalidSolverCalendar(f"Legacy solver does not support weekday {raw_day!r}")
        raw_period = row.get("period")
        if raw_period in (None, 0):
            if row.get("is_blocked") is not True:
                raise InvalidSolverCalendar(f"Solver time-slot row {index} has no teaching period")
            continue
        if isinstance(raw_period, bool):
            raise InvalidSolverCalendar(f"Solver time-slot row {index} has an invalid period")
        try:
            period = int(raw_period)
        except (TypeError, ValueError) as exc:
            raise InvalidSolverCalendar(f"Solver time-slot row {index} has an invalid period") from exc
        if str(raw_period).strip() not in {str(period), f"{period}.0"} or not 1 <= period <= 8:
            raise InvalidSolverCalendar(
                f"Legacy solver supports teaching periods 1–8; got {raw_period!r} on {day}"
            )
        coordinate = (day, period)
        if coordinate in seen:
            raise InvalidSolverCalendar(f"Duplicate solver time-slot coordinate {day} P{period}")
        seen.add(coordinate)
        if row.get("is_blocked") is not True:
            available.add(coordinate)
    if not available:
        raise InvalidSolverCalendar("Solver calendar has no available teaching coordinates")
    return available


@dataclass(frozen=True)
class SolverCalendarInputs:
    """Numbered teaching slots plus separately preserved blocked intervals."""

    teaching_slots: list[dict[str, Any]]
    blocked_intervals: list[dict[str, Any]]


def normalize_working_days(value: Any) -> tuple[str, ...]:
    days = value
    if isinstance(days, str):
        try:
            days = json.loads(days)
        except (TypeError, ValueError) as exc:
            raise InvalidSolverCalendar("Institution working_days must be a JSON array") from exc
    if not isinstance(days, Sequence) or isinstance(days, (bytes, bytearray)):
        raise InvalidSolverCalendar("Institution working_days must be an ordered list of weekdays")
    normalized = tuple(_DAY_ALIASES.get(str(day).strip().upper(), str(day).strip().upper()) for day in days)
    if not normalized or len(set(normalized)) != len(normalized):
        raise InvalidSolverCalendar("Institution working_days must be non-empty and contain no duplicates")
    unsupported = sorted(set(normalized) - set(SOLVER_DAY_ORDER))
    if unsupported:
        raise InvalidSolverCalendar(f"Legacy CP-SAT does not support weekdays: {unsupported}")
    return tuple(day for day in SOLVER_DAY_ORDER if day in normalized)


def build_solver_calendar_inputs(institution: Any, rows: Sequence[Any]) -> SolverCalendarInputs:
    """Build exact tenant slot inputs and reject missing/duplicate/out-of-calendar rows."""
    days = normalize_working_days(getattr(institution, "working_days", None))
    periods_per_day = getattr(institution, "daily_periods", None)
    if isinstance(periods_per_day, bool):
        raise InvalidSolverCalendar("Institution daily_periods must be a positive integer")
    try:
        periods = int(periods_per_day)
    except (TypeError, ValueError) as exc:
        raise InvalidSolverCalendar("Institution daily_periods must be a positive integer") from exc
    if periods < 1 or periods > 8 or str(periods_per_day).strip() not in {str(periods), f"{periods}.0"}:
        raise InvalidSolverCalendar("The legacy CP-SAT slot model supports 1–8 periods per teaching day")

    expected = {(day, period) for day in days for period in range(1, periods + 1)}
    by_coordinate: dict[tuple[str, int], Any] = {}
    break_rows: list[Any] = []
    for row in rows:
        day = _DAY_ALIASES.get(str(getattr(row, "day", "")).strip().upper(), str(getattr(row, "day", "")).strip().upper())
        raw_period = getattr(row, "period", None)
        if isinstance(raw_period, bool):
            raise InvalidSolverCalendar("Time slot periods must be integers")
        if raw_period in (None, 0):
            label = str(getattr(row, "slot_label", "") or "").strip()
            starts_at = getattr(row, "start_time", None)
            ends_at = getattr(row, "end_time", None)
            if day not in days or not bool(getattr(row, "is_blocked", False)) or not label:
                raise InvalidSolverCalendar(
                    "Non-teaching calendar rows require a configured weekday, blocked status, and a label"
                )
            if not isinstance(starts_at, time) or not isinstance(ends_at, time) or starts_at >= ends_at:
                raise InvalidSolverCalendar(f"Blocked calendar row {label!r} needs valid increasing time bounds")
            break_rows.append(row)
            continue
        try:
            period = int(raw_period)
        except (TypeError, ValueError) as exc:
            raise InvalidSolverCalendar("Time slot periods must be integers") from exc
        if str(raw_period).strip() not in {str(period), f"{period}.0"}:
            raise InvalidSolverCalendar("Time slot periods must be exact integers")
        coordinate = (day, period)
        if coordinate not in expected:
            raise InvalidSolverCalendar(f"Time slot {coordinate!r} is outside the institution calendar")
        if coordinate in by_coordinate:
            raise InvalidSolverCalendar(f"Institution calendar has duplicate time slot {coordinate!r}")
        by_coordinate[coordinate] = row

    missing = sorted(expected - set(by_coordinate), key=lambda item: (SOLVER_DAY_ORDER.index(item[0]), item[1]))
    if missing:
        raise InvalidSolverCalendar(f"Institution calendar is missing persisted time slots: {missing[:8]}")

    for teaching_row in by_coordinate.values():
        teaching_start = getattr(teaching_row, "start_time", None)
        teaching_end = getattr(teaching_row, "end_time", None)
        if not isinstance(teaching_start, time) or not isinstance(teaching_end, time) or teaching_start >= teaching_end:
            raise InvalidSolverCalendar("Teaching period rows need valid increasing time bounds")

    # A break/lunch row may be represented with a NULL period. Retain it as
    # blocked diagnostic input, and ensure its exact clock interval does not
    # overlap any teaching period. Blocked numbered periods remain in the
    # normal grid above and are never filtered out by this special case.
    for break_row in break_rows:
        day = _DAY_ALIASES.get(str(getattr(break_row, "day", "")).strip().upper(), str(getattr(break_row, "day", "")).strip().upper())
        break_start = getattr(break_row, "start_time")
        break_end = getattr(break_row, "end_time")
        for (slot_day, _period), teaching_row in by_coordinate.items():
            if slot_day != day:
                continue
            teaching_start = getattr(teaching_row, "start_time")
            teaching_end = getattr(teaching_row, "end_time")
            if max(break_start, teaching_start) < min(break_end, teaching_end):
                raise InvalidSolverCalendar(
                    f"Blocked calendar interval {getattr(break_row, 'slot_label', '')!r} overlaps teaching periods on {day}"
                )

    solver_rows = [
        {
            "id": by_coordinate[(day, period)].id,
            "day": day,
            "period": period,
            "slot_name": getattr(by_coordinate[(day, period)], "slot_label", None) or f"P{period}",
            "is_blocked": bool(getattr(by_coordinate[(day, period)], "is_blocked", False)),
        }
        for day in days
        for period in range(1, periods + 1)
    ]
    blocked_intervals = [
        {
            "id": row.id,
            "day": _DAY_ALIASES.get(str(row.day).strip().upper(), str(row.day).strip().upper()),
            "period": None,
            "slot_name": str(row.slot_label).strip(),
            "is_blocked": True,
        }
        for row in break_rows
    ]
    return SolverCalendarInputs(teaching_slots=solver_rows, blocked_intervals=blocked_intervals)


def build_solver_time_slots(institution: Any, rows: Sequence[Any]) -> list[dict[str, Any]]:
    """Compatibility helper returning only numbered solver-domain slots."""
    return build_solver_calendar_inputs(institution, rows).teaching_slots


def build_synthetic_solver_time_slots(
    working_days: Sequence[str] = SOLVER_DAY_ORDER,
    daily_periods: int = 8,
) -> list[dict[str, Any]]:
    """Build an explicit synthetic grid through the same validation path.

    This helper is only for isolated SQLite fallback and benchmark fixtures;
    it must not stand in for a persisted tenant calendar.
    """
    if not isinstance(working_days, Sequence) or isinstance(working_days, (str, bytes, bytearray)):
        raise InvalidSolverCalendar("Synthetic working_days must be an ordered weekday list")
    if type(daily_periods) is not int or not 1 <= daily_periods <= 8:
        raise InvalidSolverCalendar("The synthetic legacy calendar supports 1–8 periods per day")
    institution = SimpleNamespace(working_days=list(working_days), daily_periods=daily_periods)
    rows = []
    for day in working_days:
        for period in range(1, daily_periods + 1):
            start_minutes = 8 * 60 + 15 + (period - 1) * 60
            start_hour, start_minute = divmod(start_minutes, 60)
            end_hour, end_minute = divmod(start_minutes + 50, 60)
            rows.append(SimpleNamespace(
                id=f"SYNTHETIC_{day.upper()}_{period}",
                day=day.upper(),
                period=period,
                slot_label=f"P{period}",
                start_time=time(start_hour, start_minute),
                end_time=time(end_hour, end_minute),
                is_blocked=False,
            ))
    return build_solver_calendar_inputs(institution, rows).teaching_slots


async def load_tenant_solver_calendar(session: Any, institution_id: int) -> list[dict[str, Any]]:
    """Load and validate only the persisted calendar for an explicit tenant."""
    from sqlalchemy import select
    from app.models.institution import Institution
    from app.models.time_slot import TimeSlot

    if type(institution_id) is not int or institution_id < 1:
        raise InvalidSolverCalendar("A positive authenticated institution ID is required")
    institution = (await session.execute(select(Institution).where(
        Institution.id == institution_id,
        Institution.is_active.is_(True),
    ))).scalar_one_or_none()
    if institution is None:
        raise InvalidSolverCalendar("The authenticated institution calendar is unavailable")
    rows = (await session.execute(select(TimeSlot).where(
        TimeSlot.institution_id == institution_id,
    ).order_by(TimeSlot.day, TimeSlot.period, TimeSlot.start_time))).scalars().all()
    if not rows:
        raise InvalidSolverCalendar("The authenticated institution has no persisted teaching calendar")
    return build_solver_calendar_inputs(institution, rows).teaching_slots
